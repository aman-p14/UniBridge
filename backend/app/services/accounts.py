"""Account creation and lookup shared by registration, seeding and tests."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import exists, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import UserRole
from app.core.exceptions import ConflictError
from app.core.security import hash_password, keyed_digest
from app.models.profile import StudentProfile
from app.models.safety import SanctionedIdentifier
from app.models.user import User, UserPreferences
from app.services.identity import canonical_email


def normalize_email(email: str) -> str:
    return email.strip().lower()


def sanctioned_email_hmac(email: str) -> str:
    return keyed_digest(canonical_email(normalize_email(email)), purpose="sanctioned-email")


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    return (
        await db.execute(select(User).where(User.email == normalize_email(email)))
    ).scalar_one_or_none()


async def email_in_use(db: AsyncSession, email: str) -> bool:
    """True if the address, or another address for the same mailbox, is registered."""
    normalized = normalize_email(email)
    stmt = select(
        exists().where(
            or_(User.email == normalized, User.email_canonical == canonical_email(normalized))
        )
    )
    return bool((await db.execute(stmt)).scalar())


async def is_sanctioned_identifier(db: AsyncSession, kind: str, identifier_hmac: str) -> bool:
    now = datetime.now(UTC)
    stmt = select(
        exists().where(
            SanctionedIdentifier.kind == kind,
            SanctionedIdentifier.identifier_hmac == identifier_hmac,
            or_(SanctionedIdentifier.expires_at.is_(None), SanctionedIdentifier.expires_at > now),
        )
    )
    return bool((await db.execute(stmt)).scalar())


async def create_user_account(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    display_name: str,
    role: UserRole = UserRole.USER,
    email_verified: bool = False,
    is_demo: bool = False,
) -> User:
    """Create the user with an empty profile and default (privacy-preserving) preferences.

    Raises ``ConflictError(code="email_taken")`` if the mailbox is already registered. Callers
    exposed to the public (registration) must not reveal this: see the auth service.
    """
    normalized = normalize_email(email)
    if await email_in_use(db, normalized):
        raise ConflictError("An account with this email already exists.", code="email_taken")
    now = datetime.now(UTC)
    user = User(
        email=normalized,
        email_canonical=canonical_email(normalized),
        password_hash=await hash_password(password),
        role=UserRole.USER,  # staff roles: below (the database refuses anything else)
        email_verified_at=now if email_verified else None,
        age_confirmed_at=now,
        terms_accepted_at=now,
        is_demo=is_demo,
    )
    try:
        async with db.begin_nested():  # a concurrent duplicate fails here, not with a 500
            db.add(user)
            await db.flush()
    except IntegrityError as exc:
        raise ConflictError(
            "An account with this email already exists.", code="email_taken"
        ) from exc
    db.add(StudentProfile(user_id=user.id, display_name=display_name.strip()))
    db.add(UserPreferences(user_id=user.id))
    await db.flush()
    if role is not UserRole.USER:
        # Demo data and test fixtures only: refused by the database when deployed. Real staff
        # grants come from the staff-grant CLI (migration identity) or an administrator.
        await db.execute(
            text("SELECT unibridge_seed_staff_role(:user, :role)"),
            {"user": user.id, "role": role.value},
        )
        await db.refresh(user)
    return user
