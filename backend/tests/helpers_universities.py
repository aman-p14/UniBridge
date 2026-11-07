"""Helpers for university, catalog, membership and institutional-verification tests."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import MembershipRelationship
from app.core.security import decrypt_text
from app.models.membership import UniversityMembership
from app.models.notification import EmailOutbox
from app.models.university import University, UniversityEmailDomain
from app.models.user import User
from tests.factories import create_discoverable_user, create_membership, create_university

API = "/api/v1"

ClientFactory = Callable[..., Awaitable[httpx.AsyncClient]]

_TOKEN_RE = re.compile(r"#token=([A-Za-z0-9_-]+)")
_CODE_RE = re.compile(r"verification code: (\d{6})")


async def create_utd(
    db: AsyncSession, *, allow_subdomains: bool = False, **kwargs: Any
) -> University:
    """UT Dallas with the single accepted domain ``utdallas.edu``."""
    university = await create_university(
        db,
        name=kwargs.pop("name", "The University of Texas at Dallas"),
        slug=kwargs.pop("slug", "ut-dallas"),
        short_name=kwargs.pop("short_name", "UTD"),
        domains=(),
        **kwargs,
    )
    db.add(
        UniversityEmailDomain(
            university_id=university.id, domain="utdallas.edu", allow_subdomains=allow_subdomains
        )
    )
    await db.flush()
    return university


async def create_verified_contributor(
    db: AsyncSession,
    university: University,
    *,
    relationship: MembershipRelationship = MembershipRelationship.ENROLLED,
    **user_kwargs: Any,
) -> User:
    """A member counted as a verified contributor (discoverable, verified public membership)."""
    user = await create_discoverable_user(db, **user_kwargs)
    await create_membership(db, user, university, relationship=relationship, verified=True)
    return user


async def verification_emails(db: AsyncSession, address: str) -> list[tuple[str, str]]:
    """``(token, code)`` of every verification email queued for ``address``."""
    rows = (
        (
            await db.execute(
                select(EmailOutbox).where(
                    EmailOutbox.to_email == address,
                    EmailOutbox.category == "membership_verification",
                )
            )
        )
        .scalars()
        .all()
    )
    found: list[tuple[str, str]] = []
    for row in rows:
        body = decrypt_text(row.body_text) or ""
        token = _TOKEN_RE.search(body)
        code = _CODE_RE.search(body)
        assert token and code, "verification email is missing its link or code"
        found.append((token.group(1), code.group(1)))
    return found


async def only_verification_email(db: AsyncSession, address: str) -> tuple[str, str]:
    emails = await verification_emails(db, address)
    assert len(emails) == 1, f"expected one verification email, found {len(emails)}"
    return emails[0]


async def reload_membership(db: AsyncSession, membership_id: Any) -> UniversityMembership | None:
    """Fresh copy of a membership changed by requests (other loaded objects stay usable)."""
    return await db.scalar(
        select(UniversityMembership)
        .where(UniversityMembership.id == membership_id)
        .execution_options(populate_existing=True)
    )


def wrong_code(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"
