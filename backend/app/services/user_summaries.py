"""Build privacy-safe member representations in bulk (one query per kind, no N+1).

* ``build_user_summaries``: for authenticated surfaces (connections, requests, conversations,
  notifications, search results). Pass ``viewer_id`` so users who blocked / were blocked by the
  viewer, and suspended or moderator-hidden accounts, render as an anonymous placeholder.
* ``build_public_authors``: for public Q&A. Anonymous viewers never receive user IDs; signed-in
  viewers get an ID only when they may view that profile.

Only *public* affiliations are ever included.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ContentStatus, MembershipRelationship, UserStatus, VerificationScope
from app.models.membership import UniversityMembership
from app.models.profile import StudentProfile
from app.models.university import Major, University
from app.models.user import User, UserPreferences
from app.schemas.common import AffiliationBadge, PublicAuthor, UserSummary
from app.services.blocks import blocked_either_way_ids
from app.services.trust import is_active
from app.services.verification_groups import shared_group_names

MASKED_NAME = "UniBridge member"

RELATIONSHIP_PRIORITY: dict[MembershipRelationship, int] = {
    MembershipRelationship.ENROLLED: 0,
    MembershipRelationship.ALUMNI: 1,
    MembershipRelationship.ADMITTED: 2,
    MembershipRelationship.APPLIED: 3,
    MembershipRelationship.PROSPECTIVE: 4,
}


def build_affiliation_badge(
    membership: UniversityMembership,
    university: University,
    major: Major | None,
    now: datetime | None = None,
    group_names: dict[uuid.UUID, str] | None = None,
) -> AffiliationBadge:
    """``group_names``: from ``verification_groups.shared_group_names`` (membership id -> name)."""
    now = now or datetime.now(UTC)
    trusted = membership.has_trusted_verification(now)
    current = is_active(membership, now)
    scope: str | None = None
    if trusted and membership.verification_scope in (
        VerificationScope.INSTITUTION,
        VerificationScope.SHARED,
    ):
        scope = membership.verification_scope.value
    shared = scope == VerificationScope.SHARED.value
    return AffiliationBadge(
        university_id=university.id,
        university_name=university.name,
        university_short_name=university.short_name,
        university_slug=university.slug,
        relationship=membership.relationship_type,
        major_name=major.name if major else None,
        graduation_year=membership.graduation_year,
        is_transfer=membership.is_transfer,
        verified=trusted,
        verification_current=membership.is_verified(now),
        verified_domain=membership.verified_domain if trusted else None,
        verified_at=membership.verified_at if trusted else None,
        verification_scope=scope,  # type: ignore[arg-type]
        shared_group_name=(group_names or {}).get(membership.id) if shared else None,
        verification_basis=("current" if current else "historical") if trusted else None,
    )


async def public_affiliations(
    db: AsyncSession, user_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[AffiliationBadge]]:
    """All public affiliations per user, best first (primary, then enrolled > alumni > ...)."""
    ids = list({uid for uid in user_ids if uid is not None})
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(UniversityMembership, University, Major)
            .join(University, University.id == UniversityMembership.university_id)
            .outerjoin(Major, Major.id == UniversityMembership.major_id)
            .where(UniversityMembership.user_id.in_(ids), UniversityMembership.is_public.is_(True))
        )
    ).all()
    now = datetime.now(UTC)
    group_names = await shared_group_names(db, [membership for membership, _, _ in rows])
    grouped: dict[uuid.UUID, list[tuple[tuple[int, int, int], AffiliationBadge]]] = {}
    for membership, university, major in rows:
        badge = build_affiliation_badge(membership, university, major, now, group_names)
        sort_key = (
            0 if membership.is_primary else 1,
            RELATIONSHIP_PRIORITY[membership.relationship_type],
            0 if badge.verified else 1,
        )
        grouped.setdefault(membership.user_id, []).append((sort_key, badge))
    return {
        uid: [badge for _, badge in sorted(items, key=lambda item: item[0])]
        for uid, items in grouped.items()
    }


def choose_affiliation(
    badges: list[AffiliationBadge], university_id: uuid.UUID | None
) -> AffiliationBadge | None:
    if university_id is not None:
        return next((b for b in badges if b.university_id == university_id), None)
    return badges[0] if badges else None


async def _base_rows(db: AsyncSession, ids: list[uuid.UUID]) -> list:
    return list(
        (
            await db.execute(
                select(
                    User.id,
                    User.is_demo,
                    User.status,
                    User.status_until,
                    StudentProfile.display_name,
                    StudentProfile.headline,
                    StudentProfile.status,
                )
                .join(StudentProfile, StudentProfile.user_id == User.id)
                .where(User.id.in_(ids))
            )
        ).all()
    )


def _is_moderated(
    user_status: UserStatus, status_until: datetime | None, profile_status: ContentStatus
) -> bool:
    now = datetime.now(UTC)
    suspended = user_status is UserStatus.SUSPENDED and (status_until is None or status_until > now)
    return suspended or profile_status is not ContentStatus.VISIBLE


async def build_user_summaries(
    db: AsyncSession,
    user_ids: Iterable[uuid.UUID | None],
    *,
    viewer_id: uuid.UUID | None = None,
    university_id: uuid.UUID | None = None,
    include_affiliation: bool = True,
) -> dict[uuid.UUID, UserSummary]:
    """Map user id → UserSummary. Deleted users are simply absent from the result.

    ``university_id`` prefers (and restricts the badge to) a public affiliation with that
    university, e.g. "Enrolled at UT Dallas" next to a UT Dallas question.
    """
    ids = list({uid for uid in user_ids if uid is not None})
    if not ids:
        return {}
    rows = await _base_rows(db, ids)
    hidden_for_viewer = await blocked_either_way_ids(db, viewer_id) if viewer_id else set()
    affiliations = await public_affiliations(db, ids) if include_affiliation else {}
    summaries: dict[uuid.UUID, UserSummary] = {}
    for user_id, is_demo, user_status, status_until, name, headline, profile_status in rows:
        if user_id in hidden_for_viewer or _is_moderated(user_status, status_until, profile_status):
            summaries[user_id] = UserSummary(id=user_id, display_name=MASKED_NAME, masked=True)
            continue
        summaries[user_id] = UserSummary(
            id=user_id,
            display_name=name,
            headline=headline,
            is_demo=is_demo,
            affiliation=choose_affiliation(affiliations.get(user_id, []), university_id),
        )
    return summaries


async def build_public_authors(
    db: AsyncSession,
    author_ids: Iterable[uuid.UUID | None],
    *,
    viewer_id: uuid.UUID | None,
    university_id: uuid.UUID | None,
) -> dict[uuid.UUID, PublicAuthor]:
    """Authors of public Q&A content.

    ``academic_context`` is the author's public affiliation with ``university_id`` (or their best
    public affiliation when the post has no university). The caller MUST drop it when the post
    was not shared with consent (``share_academic_context = false``).
    """
    from app.services.visibility import visible_to_viewer_clause

    ids = list({uid for uid in author_ids if uid is not None})
    if not ids:
        return {}
    rows = await _base_rows(db, ids)
    viewable: set[uuid.UUID] = set()
    hidden_for_viewer: set[uuid.UUID] = set()
    if viewer_id is not None:
        viewable = set(
            (
                await db.execute(
                    select(User.id)
                    .join(UserPreferences, UserPreferences.user_id == User.id)
                    .join(StudentProfile, StudentProfile.user_id == User.id)
                    .where(User.id.in_(ids), visible_to_viewer_clause(viewer_id))
                )
            ).scalars()
        )
        if viewer_id in ids:
            viewable.add(viewer_id)
        hidden_for_viewer = await blocked_either_way_ids(db, viewer_id)
    affiliations = await public_affiliations(db, ids)
    authors: dict[uuid.UUID, PublicAuthor] = {}
    for user_id, is_demo, user_status, status_until, name, headline, profile_status in rows:
        if user_id in hidden_for_viewer or _is_moderated(user_status, status_until, profile_status):
            authors[user_id] = PublicAuthor(display_name=MASKED_NAME, masked=True)
            continue
        can_view = user_id in viewable
        authors[user_id] = PublicAuthor(
            id=user_id if can_view else None,
            display_name=name,
            headline=headline if can_view else None,
            is_demo=is_demo,
            profile_visible=can_view,
            academic_context=choose_affiliation(affiliations.get(user_id, []), university_id),
        )
    return authors
