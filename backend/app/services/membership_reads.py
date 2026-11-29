"""Read-side helpers for memberships, shared across modules (auth, profiles, onboarding)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import (
    VerificationDetail,
    VerificationRecordState,
    VerificationScope,
    VerificationState,
    VerificationStateReason,
    VerificationStatus,
)
from app.models.membership import MembershipVerification, UniversityMembership
from app.schemas.membership import MembershipOut
from app.schemas.refs import MajorRef, UniversityRef
from app.services import trust
from app.services.user_summaries import RELATIONSHIP_PRIORITY
from app.services.verification_groups import authoritative_group_names


def membership_load_options() -> list:
    return [
        selectinload(UniversityMembership.university),
        selectinload(UniversityMembership.major),
        selectinload(UniversityMembership.minor),
        selectinload(UniversityMembership.transferred_from),
    ]


@dataclass(frozen=True)
class VerificationExplanation:
    detail: VerificationDetail
    reason: VerificationStateReason | None = None
    scope: str | None = None  # "institution" | "shared"
    group_name: str | None = None
    extended_until: datetime | None = None


UNVERIFIED = VerificationExplanation(VerificationDetail.UNVERIFIED)


async def verification_explanations(
    db: AsyncSession, memberships: Sequence[UniversityMembership], now: datetime | None = None
) -> dict[uuid.UUID, VerificationExplanation]:
    """The owner's explanation of each claim (D4c). Reads the current verification record (and,
    after staff cleared one, the cleared record) in one query; never another member's data."""
    now = now or datetime.now(UTC)
    if not memberships:
        return {}
    ids = [m.id for m in memberships]
    records = (
        await db.scalars(
            select(MembershipVerification)
            .where(MembershipVerification.membership_id.in_(ids))
            .order_by(
                MembershipVerification.membership_id,
                MembershipVerification.created_at.desc(),
            )
        )
    ).all()
    by_id = {r.id: r for r in records}
    latest: dict[uuid.UUID, MembershipVerification] = {}
    for record in records:
        latest.setdefault(record.membership_id, record)  # newest first per membership
    shared_groups = {
        r.group_id for r in by_id.values() if r.scope is VerificationScope.SHARED and r.group_id
    }
    names = await authoritative_group_names(db, shared_groups)

    result: dict[uuid.UUID, VerificationExplanation] = {}
    for m in memberships:
        current = by_id.get(m.current_verification_id) if m.current_verification_id else None
        reason = current.state_reason if current else None
        scope: str | None = None
        group_name: str | None = None
        if m.verification_scope in (VerificationScope.INSTITUTION, VerificationScope.SHARED):
            scope = m.verification_scope.value
        if m.verification_scope is VerificationScope.SHARED and current and current.group_id:
            group_name = names.get(current.group_id)
        match m.verification_state:
            case VerificationState.TRUSTED:
                if m.verification_status(now) is VerificationStatus.VERIFIED:
                    result[m.id] = VerificationExplanation(
                        VerificationDetail.VERIFIED, reason, scope, group_name
                    )
                elif trust.is_alumni_extended(m, now):
                    result[m.id] = VerificationExplanation(
                        VerificationDetail.EXTENDED,
                        reason,
                        scope,
                        group_name,
                        trust.extension_ends_at(m.verification_expires_at),
                    )
                else:
                    result[m.id] = VerificationExplanation(VerificationDetail.EXPIRED, reason)
            case VerificationState.PENDING_DOMAIN_REVIEW:
                detail = (
                    VerificationDetail.NEEDS_REVERIFICATION
                    if reason is VerificationStateReason.NEEDS_FRESH_VERIFICATION
                    else VerificationDetail.PENDING_REVIEW
                )
                result[m.id] = VerificationExplanation(detail, reason)
            case VerificationState.SUSPENDED:
                result[m.id] = VerificationExplanation(VerificationDetail.SUSPENDED, reason)
            case _:
                last = latest.get(m.id)
                if last is not None and last.state is VerificationRecordState.CLEARED:
                    result[m.id] = VerificationExplanation(
                        VerificationDetail.NEEDS_REVERIFICATION, last.state_reason
                    )
                else:
                    result[m.id] = UNVERIFIED
    return result


def to_membership_out(
    membership: UniversityMembership,
    now: datetime | None = None,
    explanation: VerificationExplanation | None = None,
) -> MembershipOut:
    """Serialize a membership loaded with ``membership_load_options()``. Pass the
    ``verification_explanations`` entry; without it the detail falls back to the status alone."""
    now = now or datetime.now(UTC)
    if explanation is None:
        status = membership.verification_status(now)
        explanation = (
            VerificationExplanation(VerificationDetail(status.value))
            if status is not VerificationStatus.UNVERIFIED
            else UNVERIFIED
        )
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
        verification_detail=explanation.detail,
        verification_detail_reason=explanation.reason,
        verification_scope=explanation.scope,  # type: ignore[arg-type]
        shared_group_name=explanation.group_name,
        verification_extended_until=explanation.extended_until,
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
    memberships = await list_user_memberships(db, user_id)
    explained = await verification_explanations(db, memberships, now)
    return [to_membership_out(m, now, explained.get(m.id)) for m in memberships]
