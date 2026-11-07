"""Discovery eligibility predicates shared by search, recommendations, university and course
student lists, and public contributor counts, so every surface agrees on who is listed.

Queries using these clauses must join ``User``, ``UserPreferences`` and ``StudentProfile``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.core.enums import EXPERIENCED_RELATIONSHIPS, ContentStatus
from app.models.membership import UniversityMembership
from app.models.profile import StudentProfile
from app.models.user import User, UserPreferences
from app.services.identity import effectively_active_clause
from app.services.visibility import trusted_verification_clause


def discoverable_member_clause(now: datetime) -> ColumnElement[bool]:
    """Viewer-independent eligibility: active, email-verified, visible profile, opted in."""
    return and_(
        effectively_active_clause(now),
        User.email_verified_at.is_not(None),
        StudentProfile.status == ContentStatus.VISIBLE,
        UserPreferences.discoverable.is_(True),
    )


def verified_contributor_membership(
    membership: type[UniversityMembership],
) -> ColumnElement[bool]:
    """A public, trusted-verified enrolled/alumni membership (the "verified student" definition)."""
    return and_(
        membership.is_public.is_(True),
        membership.relationship_type.in_(EXPERIENCED_RELATIONSHIPS),
        trusted_verification_clause(membership),
    )


def verified_contributor_count_stmt(
    now: datetime, university_ids: Iterable[uuid.UUID] | None = None
) -> Select[tuple[uuid.UUID, int]]:
    """``(university_id, count)`` of members a prospective student could actually contact:
    non-demo, discoverable, accepting requests, with a verified public enrolled/alumni
    membership there. Same predicate the students endpoints use (minus viewer-specific
    visibility/blocks)."""
    m = aliased(UniversityMembership)
    stmt = (
        select(m.university_id, func.count(func.distinct(User.id)))
        .select_from(m)
        .join(User, User.id == m.user_id)
        .join(UserPreferences, UserPreferences.user_id == User.id)
        .join(StudentProfile, StudentProfile.user_id == User.id)
        .where(
            discoverable_member_clause(now),
            User.is_demo.is_(False),
            UserPreferences.accepts_connection_requests.is_(True),
            verified_contributor_membership(m),
        )
        .group_by(m.university_id)
    )
    if university_ids is not None:
        stmt = stmt.where(m.university_id.in_(list(university_ids)))
    return stmt


async def verified_contributor_counts(
    db: AsyncSession, now: datetime, university_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, int]:
    ids = list(university_ids)
    if not ids:
        return {}
    rows = await db.execute(verified_contributor_count_stmt(now, ids))
    return {university_id: int(count) for university_id, count in rows.all()}


def suppress_small_count(count: int | None, threshold: int = 5) -> int | None:
    """Aggregate counts about people are hidden below ``threshold`` (privacy)."""
    if count is None or count < threshold:
        return None
    return count
