"""Institutional email verification for memberships (link token + 6-digit code).

* The address is validated strictly and must match one of the membership's university domains
  (exact, or a true subdomain only where that domain allows it). It is never stored: requests
  keep the domain and a keyed HMAC of the canonical address.
* A new request supersedes earlier pending ones for the same membership. The code is always
  sent, even when another account already verified the address; that conflict surfaces only
  at confirmation, as a generic ``institutional_email_in_use`` error.
* Code attempts are consumed with a guarded UPDATE that the route commits *before* comparing,
  so wrong guesses count even though the request then fails.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db_errors import CONSTRAINT_ERRORS, conflict_from_integrity_error
from app.core.enums import NotificationType, VerificationMethod
from app.core.exceptions import (
    AppError,
    BadRequestError,
    ConflictError,
    InvalidTokenError,
    NotFoundError,
)
from app.core.security import (
    constant_time_equals,
    generate_numeric_code,
    generate_token,
    hash_token,
    keyed_digest,
)
from app.db.types import uuid7
from app.models.membership import UniversityMembership, VerificationRequest
from app.models.profile import StudentProfile
from app.models.university import University, UniversityEmailDomain
from app.models.user import User
from app.schemas.membership import MembershipOut
from app.schemas.memberships import VerificationStarted
from app.services.accounts import is_sanctioned_identifier
from app.services.audit import record_audit
from app.services.email import enqueue_email, mask_email, membership_verification_email
from app.services.identity import InstitutionalEmail, domain_matches
from app.services.memberships import get_membership_out, get_owned_membership
from app.services.notifications import notify

SANCTIONED_KIND = "institutional_email"
_IN_USE_CONSTRAINT = "uq_university_memberships_university_id_verified_email_hash"


class VerificationNotFoundError(NotFoundError):
    message = "This verification doesn't exist. Request a new code to try again."


class TooManyAttemptsError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "too_many_attempts"
    message = "Too many incorrect codes. Request a new code to try again."


@dataclass(frozen=True)
class PendingVerification:
    id: uuid.UUID
    membership_id: uuid.UUID
    email_domain: str
    email_hash: str
    code_hash: str
    attempts: int


def _code_digest(code: str, verification_id: uuid.UUID) -> str:
    return keyed_digest(code, purpose=f"membership-verification-code:{verification_id}")


def _domain_not_accepted(university_name: str) -> BadRequestError:
    return BadRequestError(
        f"Use your {university_name} email address. This email domain isn't accepted "
        f"for {university_name}.",
        code="domain_not_accepted",
    )


def _email_in_use() -> ConflictError:
    code, message = CONSTRAINT_ERRORS[_IN_USE_CONSTRAINT]
    return ConflictError(message, code=code)


async def _domain_accepted(db: AsyncSession, university_id: uuid.UUID, host: str) -> bool:
    rows = await db.execute(
        select(UniversityEmailDomain.domain, UniversityEmailDomain.allow_subdomains).where(
            UniversityEmailDomain.university_id == university_id
        )
    )
    return any(
        domain_matches(host, domain, allow_subdomains=allow_subdomains)
        for domain, allow_subdomains in rows.all()
    )


async def start_verification(
    db: AsyncSession, user: User, membership_id: uuid.UUID, address: InstitutionalEmail
) -> VerificationStarted:
    """Create a verification request for the caller's membership and email the code + link."""
    # Locking the membership serializes concurrent requests, so the later one supersedes.
    membership = await get_owned_membership(db, user.id, membership_id, for_update=True)
    university = await db.get(University, membership.university_id)
    assert university is not None  # FK (ON DELETE RESTRICT)
    if not await _domain_accepted(db, university.id, address.domain):
        raise _domain_not_accepted(university.name)

    now = datetime.now(UTC)
    settings = get_settings()
    await db.execute(
        update(VerificationRequest)
        .where(
            VerificationRequest.membership_id == membership.id,
            VerificationRequest.user_id == user.id,
            VerificationRequest.verified_at.is_(None),
            VerificationRequest.superseded_at.is_(None),
        )
        .values(superseded_at=now)
        .execution_options(synchronize_session=False)
    )
    verification_id = uuid7()
    token = generate_token()
    code = generate_numeric_code(6)
    expires_at = now + timedelta(minutes=settings.membership_verification_ttl_minutes)
    db.add(
        VerificationRequest(
            id=verification_id,
            user_id=user.id,
            membership_id=membership.id,
            email_domain=address.domain,
            email_hash=address.identity_hash,
            token_hash=hash_token(token),
            code_hash=_code_digest(code, verification_id),
            expires_at=expires_at,
        )
    )
    await db.flush()

    display_name = await db.scalar(
        select(StudentProfile.display_name).where(StudentProfile.user_id == user.id)
    )
    await enqueue_email(
        db,
        to_email=address.address,
        content=membership_verification_email(
            display_name or "there", university.name, token, code
        ),
        category="membership_verification",
        user_id=user.id,
    )
    return VerificationStarted(
        verification_id=verification_id,
        masked_email=mask_email(address.address),
        expires_at=expires_at,
    )


async def claim_by_token(db: AsyncSession, user_id: uuid.UUID, token: str) -> PendingVerification:
    """Find and lock a pending request by its link token (it must be the caller's)."""
    request = await db.scalar(
        select(VerificationRequest)
        .where(VerificationRequest.token_hash == hash_token(token))
        .with_for_update()
    )
    if request is None:
        raise InvalidTokenError()
    if request.user_id != user_id:
        raise VerificationNotFoundError()
    if (
        request.verified_at is not None
        or request.superseded_at is not None
        or request.expires_at <= datetime.now(UTC)
    ):
        raise InvalidTokenError()
    return _pending(request)


async def consume_code_attempt(
    db: AsyncSession, user_id: uuid.UUID, verification_id: uuid.UUID
) -> PendingVerification:
    """Atomically spend one code attempt. The caller must commit before comparing the code."""
    max_attempts = get_settings().membership_verification_max_attempts
    request = await db.scalar(
        update(VerificationRequest)
        .where(
            VerificationRequest.id == verification_id,
            VerificationRequest.user_id == user_id,
            VerificationRequest.verified_at.is_(None),
            VerificationRequest.superseded_at.is_(None),
            VerificationRequest.expires_at > func.now(),
            VerificationRequest.attempts < max_attempts,
        )
        .values(attempts=VerificationRequest.attempts + 1)
        .returning(VerificationRequest)
        .execution_options(populate_existing=True)
    )
    if request is not None:
        return _pending(request)

    # Nothing consumed: explain why without revealing other users' requests.
    current = await db.scalar(
        select(VerificationRequest).where(
            VerificationRequest.id == verification_id, VerificationRequest.user_id == user_id
        )
    )
    if current is None:
        raise VerificationNotFoundError()
    still_pending = (
        current.verified_at is None
        and current.superseded_at is None
        and current.expires_at > datetime.now(UTC)
    )
    if still_pending and current.attempts >= max_attempts:
        raise TooManyAttemptsError()
    raise InvalidTokenError()


def check_code(pending: PendingVerification, code: str) -> None:
    if not constant_time_equals(_code_digest(code, pending.id), pending.code_hash):
        remaining = max(0, get_settings().membership_verification_max_attempts - pending.attempts)
        raise BadRequestError(
            "That code isn't right. Check the latest verification email and try again.",
            code="invalid_code",
            details={"attempts_remaining": remaining},
        )


async def complete_verification(
    db: AsyncSession, user: User, pending: PendingVerification
) -> MembershipOut:
    """Record verification evidence on the membership and mark the request verified."""
    membership = await db.scalar(
        select(UniversityMembership)
        .where(
            UniversityMembership.id == pending.membership_id,
            UniversityMembership.user_id == user.id,
        )
        .with_for_update()
    )
    if membership is None:
        raise InvalidTokenError()
    university = await db.get(University, membership.university_id)
    assert university is not None
    if not await _domain_accepted(db, university.id, pending.email_domain):
        raise _domain_not_accepted(university.name)
    if await is_sanctioned_identifier(db, SANCTIONED_KIND, pending.email_hash):
        raise _email_in_use()

    now = datetime.now(UTC)
    # The guarded transition on the request is the gate: a concurrent confirm of the same
    # request waits on its row lock, then matches 0 rows. Any later failure (e.g. the 409
    # below) rolls this back with the rest of the transaction, so the request stays pending.
    marked = await db.scalar(
        update(VerificationRequest)
        .where(
            VerificationRequest.id == pending.id,
            VerificationRequest.user_id == user.id,
            VerificationRequest.verified_at.is_(None),
            VerificationRequest.superseded_at.is_(None),
            VerificationRequest.expires_at > func.now(),
        )
        .values(verified_at=now)
        .returning(VerificationRequest.id)
        .execution_options(synchronize_session=False)
    )
    if marked is None:  # superseded, used or expired concurrently
        raise InvalidTokenError()

    valid_days = get_settings().membership_verification_valid_days
    try:
        async with db.begin_nested():
            await db.execute(
                update(UniversityMembership)
                .where(
                    UniversityMembership.id == membership.id,
                    UniversityMembership.user_id == user.id,
                )
                .values(
                    verified_at=now,
                    verification_expires_at=now + timedelta(days=valid_days),
                    verification_method=VerificationMethod.INSTITUTIONAL_EMAIL,
                    verified_domain=pending.email_domain,
                    verified_email_hash=pending.email_hash,
                )
                .execution_options(synchronize_session=False)
            )
    except IntegrityError as exc:  # the address already verifies another account here
        raise conflict_from_integrity_error(exc) from exc

    await notify(
        db,
        user_id=user.id,
        type_=NotificationType.VERIFICATION_COMPLETED,
        entity_type="membership",
        entity_id=membership.id,
        data={"membership_id": str(membership.id), "university_id": str(university.id)},
    )
    await record_audit(
        db,
        actor_id=user.id,
        action="membership.verified",
        target_type="membership",
        target_id=membership.id,
        details={"university_id": str(university.id), "domain": pending.email_domain},
    )
    return await get_membership_out(db, user.id, membership.id)


def _pending(request: VerificationRequest) -> PendingVerification:
    return PendingVerification(
        id=request.id,
        membership_id=request.membership_id,
        email_domain=request.email_domain,
        email_hash=request.email_hash,
        code_hash=request.code_hash,
        attempts=request.attempts,
    )
