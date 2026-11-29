"""Names of the districts and systems behind shared-domain verifications (D4c-3).

A shared domain proves control of a district- or system-wide mailbox, not enrollment at a
particular campus. Badges name the group only from authoritative data (the IPEDS import or an
administrator), never demo fixtures or member suggestions, and only for trusted claims.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import DataSource, VerificationScope
from app.models.directory import InstitutionGroup
from app.models.membership import MembershipVerification, UniversityMembership

AUTHORITATIVE_GROUP_SOURCES = (DataSource.OFFICIAL, DataSource.ADMIN)


async def authoritative_group_names(
    db: AsyncSession, group_ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID, str]:
    ids = sorted({gid for gid in group_ids if gid is not None})
    if not ids:
        return {}
    rows = await db.execute(
        select(InstitutionGroup.id, InstitutionGroup.name).where(
            InstitutionGroup.id.in_(ids),
            InstitutionGroup.data_source.in_(AUTHORITATIVE_GROUP_SOURCES),
        )
    )
    return {gid: name for gid, name in rows.all()}


async def shared_group_names(
    db: AsyncSession, memberships: Sequence[UniversityMembership]
) -> dict[uuid.UUID, str]:
    """membership id -> group name, for memberships whose current claim is shared."""
    current = {
        m.current_verification_id: m.id
        for m in memberships
        if m.verification_scope is VerificationScope.SHARED and m.current_verification_id
    }
    if not current:
        return {}
    rows = (
        await db.execute(
            select(MembershipVerification.id, MembershipVerification.group_id).where(
                MembershipVerification.id.in_(list(current))
            )
        )
    ).all()
    names = await authoritative_group_names(db, (gid for _, gid in rows))
    return {current[rid]: names[gid] for rid, gid in rows if gid in names}
