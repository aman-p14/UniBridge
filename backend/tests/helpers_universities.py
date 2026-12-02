"""Helpers for university, catalog, membership and institutional-verification tests."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import EmailStatus, MembershipRelationship
from app.models.membership import UniversityMembership
from app.models.notification import EmailOutbox
from app.models.university import University
from app.models.user import User
from app.services.email import VERIFICATION_CODE_SLOT, VERIFICATION_TOKEN_SLOT, read_field
from tests.factories import (
    add_domain,
    arranged_by_owner,
    create_discoverable_user,
    create_membership,
    create_university,
)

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
    await add_domain(db, university, "utdallas.edu", allow_subdomains=allow_subdomains)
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
    """``(token, code)`` of every verification email queued for ``address``.

    Stage D1: the queued email holds placeholders, never the code; the database derives both from
    the request's owner-only secret. Tests read them as the owner (the worker gets them from
    ``unibridge_verification_release`` as the mailer role, covered by its own tests)."""
    rows = (
        (
            await db.execute(
                select(EmailOutbox).where(EmailOutbox.category == "membership_verification")
            )
        )
        .scalars()
        .all()
    )
    found: list[tuple[str, str]] = []
    for row in rows:
        if read_field(row, "to_email") != address:  # encrypted at rest (D4e)
            continue
        body = read_field(row, "body_text") or ""
        if row.status is not EmailStatus.SENT:
            assert VERIFICATION_CODE_SLOT in body and VERIFICATION_TOKEN_SLOT in body, (
                "a queued verification email must not carry its code"
            )
        assert row.verification_request_id is not None
        found.append(await issued_proof(db, row.verification_request_id))
    return found


async def issued_proof(db: AsyncSession, request_id: Any) -> tuple[str, str]:
    """``(token, code)`` of one request, read as the schema owner (test setup only)."""
    async with arranged_by_owner(db):
        proof = (
            await db.execute(
                text(
                    "SELECT unibridge_verification_token(secret) AS token, "
                    "unibridge_verification_code(secret) AS code "
                    "FROM verification_proofs WHERE request_id = :r"
                ),
                {"r": request_id},
            )
        ).one()
    return proof.token, proof.code


async def attempts_used(db: AsyncSession, verification_id: Any) -> int | None:
    """Code attempts counted so far (stage D1: an owner-only sequence; None once removed)."""
    name = "attempts_" + str(verification_id).replace("-", "")
    async with arranged_by_owner(db):
        if (
            await db.scalar(text("SELECT to_regclass(:n)"), {"n": f"unibridge_private.{name}"})
            is None
        ):
            return None
        row = (
            await db.execute(text(f"SELECT last_value, is_called FROM unibridge_private.{name}"))  # noqa: S608
        ).one()
    return int(row.last_value) if row.is_called else 0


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
