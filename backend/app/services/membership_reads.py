"""Read-side helpers for memberships, shared across modules (auth, profiles, onboarding)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.membership import UniversityMembership
from app.schemas.membership import MembershipOut
from app.schemas.refs import MajorRef, UniversityRef
from app.services.user_summaries import RELATIONSHIP_PRIORITY


def membership_load_options() -> list:
    return [
        selectinload(UniversityMembership.university),
        selectinload(UniversityMembership.major),
        selectinload(UniversityMembership.minor),
        selectinload(UniversityMembership.transferred_from),
    ]


def to_membership_out(
    membership: UniversityMembership, now: datetime | None = None
) -> MembershipOut:
    """Serialize a membership loaded with ``membership_load_options()``."""
    now = now or datetime.now(UTC)
    return MembershipOut(
        id=membership.id,
        university=UniversityRef.model_validate(membership.university),
        relationship=membership.relationship_type,
        is_primary=membership.is_primary,
        major=MajorRef.model_validate(membership.major) if membership.major else None,
        minor=MajorRef.model_validate(membership.minor) if membership.minor else None,
        start_year=membership.start_year,
        graduation_year=membership.graduation_year,
        is_transfer=membership.is_transfer,
        transferred_from=(
            UniversityRef.model_validate(membership.transferred_from)
            if membership.transferred_from
            else None
        ),
        is_public=membership.is_public,
        verification_status=membership.verification_status(now),
        verified_at=membership.verified_at,
        verified_domain=membership.verified_domain,
        verification_expires_at=membership.verification_expires_at,
        created_at=membership.created_at,
        updated_at=membership.updated_at,
    )


async def list_user_memberships(db: AsyncSession, user_id: uuid.UUID) -> list[UniversityMembership]:
    """A user's memberships, primary first, then by relationship priority."""
    rows = (
        (
            await db.execute(
                select(UniversityMembership)
                .where(UniversityMembership.user_id == user_id)
                .options(*membership_load_options())
            )
        )
        .scalars()
        .all()
    )
    return sorted(
        rows,
        key=lambda m: (
            0 if m.is_primary else 1,
            RELATIONSHIP_PRIORITY[m.relationship_type],
            m.created_at,
        ),
    )


async def list_user_memberships_out(db: AsyncSession, user_id: uuid.UUID) -> list[MembershipOut]:
    now = datetime.now(UTC)
    return [to_membership_out(m, now) for m in await list_user_memberships(db, user_id)]
