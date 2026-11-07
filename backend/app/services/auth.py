"""Authentication and account security: registration, email verification, sign-in, password
reset/change, email change, re-authentication and session management.

* Never commits: routes commit once (verify-email commits the spent link first, on purpose).
* Public endpoints never reveal whether an address is registered: same responses, the same
  expensive work (one Argon2 operation) on every path, and the outcome only goes to the inbox.
* Single-use tokens are stored as SHA-256 hashes and consumed with one guarded UPDATE.
* Mail to an address that isn't proven yet uses a generic greeting, so nobody can put text
  of their choosing (a display name) into a stranger's inbox.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AccountSuspendedError
from app.core import security
from app.core.config import get_settings
from app.core.db_errors import conflict_from_integrity_error
from app.core.enums import AuthTokenPurpose, NotificationType, UserStatus
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    InvalidCredentialsError,
    InvalidTokenError,
    NotFoundError,
)
from app.core.passwords import PasswordPolicyError, check_new_password
from app.models.profile import StudentProfile
from app.models.user import AuthToken, User, UserPreferences, UserSession
from app.schemas.auth import Me, SessionOut
from app.services import accounts, notifications
from app.services import email as mail
from app.services.audit import record_audit
from app.services.identity import canonical_email
from app.services.membership_reads import list_user_memberships_out
from app.services.sessions import revoke_all_sessions

SANCTIONED_EMAIL_KIND = "email_canonical"
MAX_LISTED_SESSIONS = 100


class EmailTakenError(ConflictError):
    code = "email_taken"
    message = "An account with this email already exists."


def utcnow() -> datetime:
    return datetime.now(UTC)


# --- Single-use tokens ----------------------------------------------------------------------


@dataclass(frozen=True)
class ConsumedToken:
    user_id: uuid.UUID
    new_email: str | None


async def issue_token(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    purpose: AuthTokenPurpose,
    ttl: timedelta,
    new_email: str | None = None,
) -> str:
    """Store the hash of a fresh token and return the raw value (it goes into an email)."""
    raw = security.generate_token()
    db.add(
        AuthToken(
            user_id=user_id,
            purpose=purpose,
            token_hash=security.hash_token(raw),
            new_email=new_email,
            expires_at=utcnow() + ttl,
        )
    )
    await db.flush()
    return raw


async def consume_token(
    db: AsyncSession, raw: str, purpose: AuthTokenPurpose
) -> ConsumedToken | None:
    """Atomically spend a token: one guarded UPDATE, so a link works exactly once."""
    now = utcnow()
    stmt = (
        update(AuthToken)
        .where(
            AuthToken.token_hash == security.hash_token(raw),
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
            AuthToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(AuthToken.user_id, AuthToken.new_email)
        .execution_options(synchronize_session=False)
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        return None
    return ConsumedToken(user_id=row.user_id, new_email=row.new_email)


async def invalidate_tokens(
    db: AsyncSession, user_id: uuid.UUID, purposes: Iterable[AuthTokenPurpose] | None = None
) -> None:
    """Mark the user's unused tokens (optionally only some purposes) as spent."""
    stmt = (
        update(AuthToken)
        .where(AuthToken.user_id == user_id, AuthToken.used_at.is_(None))
        .values(used_at=utcnow())
        .execution_options(synchronize_session=False)
    )
    if purposes is not None:
        stmt = stmt.where(AuthToken.purpose.in_(list(purposes)))
    await db.execute(stmt)


# --- Helpers ----------------------------------------------------------------------------------


async def _greeting_name(db: AsyncSession, user: User) -> str:
    """Display name for mail to the account's own *verified* address, else a generic greeting."""
    if not user.is_email_verified:
        return ""
    name = await db.scalar(
        select(StudentProfile.display_name).where(StudentProfile.user_id == user.id)
    )
    return name or ""


async def _email_unavailable(
    db: AsyncSession, normalized: str, *, exclude_user_id: uuid.UUID | None = None
) -> bool:
    """True if another account uses this mailbox, or it belongs to a sanctioned deleted one."""
    clause = exists().where(
        or_(User.email == normalized, User.email_canonical == canonical_email(normalized))
    )
    if exclude_user_id is not None:
        clause = clause.where(User.id != exclude_user_id)
    if await db.scalar(select(clause)):
        return True
    return await accounts.is_sanctioned_identifier(
        db, SANCTIONED_EMAIL_KIND, accounts.sanctioned_email_hmac(normalized)
    )


async def verify_user_password(
    user: User, password: str, *, message: str | None = None, rehash: bool = True
) -> None:
    """Raise ``InvalidCredentialsError`` unless ``password`` is the user's current password."""
    ok, new_hash = await security.verify_password(user.password_hash, password)
    if not ok:
        raise InvalidCredentialsError(message or "That password is incorrect.")
    if rehash and new_hash is not None:
        user.password_hash = new_hash


def ensure_can_sign_in(user: User) -> None:
    if user.effective_status(utcnow()) is UserStatus.SUSPENDED:
        raise AccountSuspendedError(user.status_until)


async def send_security_alert(
    db: AsyncSession, user: User, *, event: str, description: str
) -> None:
    """In-app notification + (mandatory) email; ``data`` carries only a fixed event code."""
    await notifications.notify(
        db,
        user_id=user.id,
        type_=NotificationType.SECURITY_ALERT,
        data={"event": event},
        email=mail.security_alert_email(await _greeting_name(db, user), description),
    )


async def build_me(db: AsyncSession, user: User) -> Me:
    row = (
        await db.execute(
            select(StudentProfile.display_name, UserPreferences.active_membership_id)
            .select_from(User)
            .outerjoin(StudentProfile, StudentProfile.user_id == User.id)
            .outerjoin(UserPreferences, UserPreferences.user_id == User.id)
            .where(User.id == user.id)
        )
    ).one()
    return Me(
        id=user.id,
        email=user.email,
        role=user.role,
        status=user.effective_status(utcnow()),
        email_verified=user.is_email_verified,
        onboarding_completed=user.onboarding_completed_at is not None,
        display_name=row.display_name or "",
        is_demo=user.is_demo,
        created_at=user.created_at,
        active_membership_id=row.active_membership_id,
        memberships=await list_user_memberships_out(db, user.id),
    )


# --- Registration & email verification ------------------------------------------------------


async def _send_verification(db: AsyncSession, user: User) -> None:
    ttl = timedelta(hours=get_settings().email_verification_ttl_hours)
    raw = await issue_token(
        db, user_id=user.id, purpose=AuthTokenPurpose.EMAIL_VERIFICATION, ttl=ttl
    )
    await mail.enqueue_email(
        db,
        to_email=user.email,
        content=mail.verify_account_email("", raw),
        category="auth.verify_email",
        user_id=user.id,
    )


async def _send_already_registered(db: AsyncSession, normalized: str) -> None:
    """Tell the inbox an account exists. At most one per address per hour (no mail bombing).
    Linked to the existing account (if any) so the row is erased with it."""
    owner_id = await db.scalar(
        select(User.id).where(
            or_(User.email == normalized, User.email_canonical == canonical_email(normalized))
        )
    )
    bucket = int(utcnow().timestamp()) // 3600
    digest = security.keyed_digest(normalized, purpose="already-registered")
    await mail.enqueue_email(
        db,
        to_email=normalized,
        content=mail.already_registered_email(""),
        category="auth.already_registered",
        user_id=owner_id,
        dedupe_key=f"auth.already_registered:{digest}:{bucket}",
    )


async def register(db: AsyncSession, *, email: str, password: str, display_name: str) -> None:
    """Create the account and send a verification link, or (registered or sanctioned mailbox)
    send an "already registered" email. The caller always answers 202 with the same body."""
    normalized = accounts.normalize_email(email)
    if not await _email_unavailable(db, normalized):
        try:
            user = await accounts.create_user_account(
                db, email=normalized, password=password, display_name=display_name
            )
        except ConflictError:
            pass  # a concurrent registration for the same mailbox won: treat as existing
        else:
            await _send_verification(db, user)
            return
    else:
        await security.hash_password(password)  # same Argon2 cost as the creation path
    await _send_already_registered(db, normalized)


async def verify_email_token(db: AsyncSession, raw: str) -> User:
    """Spend an email-verification link and mark the address verified."""
    consumed = await consume_token(db, raw, AuthTokenPurpose.EMAIL_VERIFICATION)
    if consumed is None:
        raise InvalidTokenError()
    user = await db.get(User, consumed.user_id)
    if user is None:  # pragma: no cover - tokens are deleted with their user
        raise InvalidTokenError()
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()
        await db.flush()
    return user


async def resend_verification(db: AsyncSession, user: User) -> bool:
    """Send a fresh link (earlier ones stop working). False if already verified."""
    if user.is_email_verified:
        return False
    await invalidate_tokens(db, user.id, [AuthTokenPurpose.EMAIL_VERIFICATION])
    await _send_verification(db, user)
    return True


# --- Sign-in ------------------------------------------------------------------------------------


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    """Check credentials. Unknown emails cost one dummy Argon2 check (no timing oracle); the
    account status is only revealed after the password matched."""
    user = await accounts.get_user_by_email(db, email)
    if user is None:
        await security.burn_password_check(password)
        raise InvalidCredentialsError()
    ok, new_hash = await security.verify_password(user.password_hash, password)
    if not ok:
        raise InvalidCredentialsError()
    ensure_can_sign_in(user)
    if new_hash is not None:
        user.password_hash = new_hash  # hashing parameters changed: upgrade transparently
    now = utcnow()
    if user.status is not UserStatus.ACTIVE and user.effective_status(now) is UserStatus.ACTIVE:
        user.status = UserStatus.ACTIVE  # a timed restriction/suspension has elapsed
        user.status_until = None
    return user


async def revoke_session_token(db: AsyncSession, token: str | None) -> None:
    """Revoke the session behind a cookie value (signing in again replaces it)."""
    if not token:
        return
    await db.execute(
        update(UserSession)
        .where(
            UserSession.token_hash == security.hash_token(token),
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
        .execution_options(synchronize_session=False)
    )


async def reauthenticate(user: User, session: UserSession, password: str) -> None:
    await verify_user_password(user, password)
    session.reauthenticated_at = utcnow()


async def list_sessions(
    db: AsyncSession, user_id: uuid.UUID, current_session_id: uuid.UUID
) -> list[SessionOut]:
    """The user's live sessions (not revoked, expired or idle), most recently used first."""
    now = utcnow()
    idle_cutoff = now - timedelta(days=get_settings().session_idle_days)
    sessions = (
        await db.execute(
            select(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                UserSession.last_seen_at > idle_cutoff,
            )
            .order_by(UserSession.last_seen_at.desc(), UserSession.id.desc())
            .limit(MAX_LISTED_SESSIONS)
        )
    ).scalars()
    return [
        SessionOut(
            id=s.id,
            user_agent=s.user_agent,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            current=s.id == current_session_id,
        )
        for s in sessions
    ]


async def revoke_own_session(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    revoked = (
        await db.execute(
            update(UserSession)
            .where(
                UserSession.id == session_id,
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=utcnow())
            .returning(UserSession.id)
            .execution_options(synchronize_session=False)
        )
    ).first()
    if revoked is None:
        raise NotFoundError("Session not found.")


# --- Passwords ------------------------------------------------------------------------------


async def request_password_reset(db: AsyncSession, email: str) -> None:
    """Email a reset link if the account exists; silently do nothing otherwise."""
    user = await accounts.get_user_by_email(db, email)
    if user is None:
        return
    ttl = timedelta(minutes=get_settings().password_reset_ttl_minutes)
    raw = await issue_token(db, user_id=user.id, purpose=AuthTokenPurpose.PASSWORD_RESET, ttl=ttl)
    await mail.enqueue_email(
        db,
        to_email=user.email,
        content=mail.password_reset_email(await _greeting_name(db, user), raw),
        category="auth.password_reset",
        user_id=user.id,
    )


async def reset_password(db: AsyncSession, raw: str, new_password: str) -> None:
    """All-or-nothing: if the new password is rejected, the link stays usable."""
    consumed = await consume_token(db, raw, AuthTokenPurpose.PASSWORD_RESET)
    if consumed is None:
        raise InvalidTokenError()
    user = await db.get(User, consumed.user_id)
    if user is None:  # pragma: no cover - tokens are deleted with their user
        raise InvalidTokenError()
    check_new_password(new_password, email=user.email, field="password")
    user.password_hash = await security.hash_password(new_password)
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()  # following the emailed link proves the inbox
    await invalidate_tokens(db, user.id, [AuthTokenPurpose.PASSWORD_RESET])
    await revoke_all_sessions(db, user.id)
    await send_security_alert(
        db, user, event="password_reset", description="Your UniBridge password was reset."
    )
    await record_audit(
        db, actor_id=user.id, action="auth.password_reset", target_type="user", target_id=user.id
    )


async def change_password(
    db: AsyncSession,
    user: User,
    *,
    current_session_id: uuid.UUID,
    current_password: str,
    new_password: str,
) -> None:
    await verify_user_password(
        user, current_password, message="Your current password is incorrect.", rehash=False
    )
    check_new_password(new_password, email=user.email, field="new_password")
    if new_password == current_password:
        raise PasswordPolicyError(
            "new_password", "Choose a password different from your current one."
        )
    user.password_hash = await security.hash_password(new_password)
    await revoke_all_sessions(db, user.id, except_session_id=current_session_id)
    await invalidate_tokens(db, user.id, [AuthTokenPurpose.PASSWORD_RESET])
    await send_security_alert(
        db, user, event="password_changed", description="Your UniBridge password was changed."
    )
    await record_audit(
        db,
        actor_id=user.id,
        action="auth.password_changed",
        target_type="user",
        target_id=user.id,
    )


# --- Email change -----------------------------------------------------------------------------


async def request_email_change(
    db: AsyncSession, user: User, *, password: str, new_email: str
) -> None:
    """Send a confirmation link to the new address and a notice to the current one. If the
    new address is unavailable, do nothing (the response is the same either way)."""
    await verify_user_password(user, password)
    normalized = accounts.normalize_email(new_email)
    if normalized == user.email:
        raise BadRequestError("That's already your email address.")
    if await _email_unavailable(db, normalized, exclude_user_id=user.id):
        return
    await invalidate_tokens(db, user.id, [AuthTokenPurpose.EMAIL_CHANGE])
    ttl = timedelta(hours=get_settings().email_change_ttl_hours)
    raw = await issue_token(
        db, user_id=user.id, purpose=AuthTokenPurpose.EMAIL_CHANGE, ttl=ttl, new_email=normalized
    )
    await mail.enqueue_email(
        db,
        to_email=normalized,
        content=mail.email_change_confirm_email("", raw),
        category="auth.email_change_confirm",
        user_id=user.id,
    )
    await mail.enqueue_email(
        db,
        to_email=user.email,
        content=mail.email_change_notice_email(
            await _greeting_name(db, user), mail.mask_email(normalized)
        ),
        category="auth.email_change_notice",
        user_id=user.id,
    )


async def confirm_email_change(db: AsyncSession, raw: str) -> None:
    consumed = await consume_token(db, raw, AuthTokenPurpose.EMAIL_CHANGE)
    if consumed is None or consumed.new_email is None:
        raise InvalidTokenError()
    user = await db.get(User, consumed.user_id)
    if user is None:  # pragma: no cover - tokens are deleted with their user
        raise InvalidTokenError()
    new_email = consumed.new_email
    if await _email_unavailable(db, new_email, exclude_user_id=user.id):
        raise EmailTakenError()
    old_email = user.email
    old_greeting = await _greeting_name(db, user)  # was the previous address proven?
    try:
        async with db.begin_nested():  # a concurrent registration of the address fails here
            user.email = new_email
            user.email_canonical = canonical_email(new_email)
            if user.email_verified_at is None:
                user.email_verified_at = utcnow()  # the link reached the new inbox
            await db.flush()
    except IntegrityError as exc:
        raise conflict_from_integrity_error(exc) from exc
    # Links mailed to the previous address (reset, verification, other changes) are void.
    await invalidate_tokens(db, user.id)
    description = f"Your UniBridge sign-in email was changed to {mail.mask_email(new_email)}."
    await send_security_alert(db, user, event="email_changed", description=description)
    await mail.enqueue_email(
        db,
        to_email=old_email,
        content=mail.security_alert_email(old_greeting, description),
        category=f"notification.{NotificationType.SECURITY_ALERT.value}",
        user_id=user.id,
    )
    await record_audit(
        db, actor_id=user.id, action="auth.email_changed", target_type="user", target_id=user.id
    )
