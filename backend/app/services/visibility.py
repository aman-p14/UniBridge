"""Profile visibility and relationship lookups: the single source of truth for privacy rules.

Rules (docs/architecture.md, D12):
* You can always see yourself.
* Blocks (either direction) hide users from each other completely.
* Suspended accounts and moderator-hidden profiles are hidden from members (staff use admin
  endpoints).
* The recipient of a pending request can always see the sender (to evaluate the request).
* Connections can always see each other.
* Otherwise ``profile_visibility`` decides:
  - ``members``: any signed-in member;
  - ``university``: the viewer holds *verified* enrolled/alumni evidence at a university where
    the owner has a membership (self-declared or prospective memberships don't count);
  - ``connections``: no one else.
Discovery (search/recommendations) additionally requires ``discoverable = true``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.core.enums import (
    EXPERIENCED_RELATIONSHIPS,
    ConnectionRequestStatus,
    ContentStatus,
    MembershipRelationship,
    ProfileVisibility,
    UserStatus,
)
from app.models.membership import UniversityMembership
from app.models.networking import Connection, ConnectionRequest
from app.models.profile import StudentProfile
from app.models.user import User, UserPreferences
from app.services.blocks import is_blocked_between, not_blocked_clause


def ordered_pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    return (a, b) if a < b else (b, a)


async def get_connection(db: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> Connection | None:
    low, high = ordered_pair(a, b)
    return (
        await db.execute(
            select(Connection).where(Connection.user_a_id == low, Connection.user_b_id == high)
        )
    ).scalar_one_or_none()


async def are_connected(db: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> bool:
    return await get_connection(db, a, b) is not None


async def get_pending_request(
    db: AsyncSession, sender_id: uuid.UUID, recipient_id: uuid.UUID
) -> ConnectionRequest | None:
    return (
        await db.execute(
            select(ConnectionRequest).where(
                ConnectionRequest.sender_id == sender_id,
                ConnectionRequest.recipient_id == recipient_id,
                ConnectionRequest.status == ConnectionRequestStatus.PENDING,
            )
        )
    ).scalar_one_or_none()


def _community_clause(
    viewer_id: uuid.UUID, owner: ColumnElement[uuid.UUID] | uuid.UUID
) -> ColumnElement[bool]:
    """Viewer holds *trusted* (verified) enrolled/alumni evidence at a university where
    ``owner`` (column or id) has any membership. Self-declared memberships don't count."""
    viewer_m = aliased(UniversityMembership)
    owner_m = aliased(UniversityMembership)
    return exists().where(
        viewer_m.user_id == viewer_id,
        trusted_verification_clause(viewer_m),
        viewer_m.relationship_type.in_(EXPERIENCED_RELATIONSHIPS),
        owner_m.user_id == owner,
        owner_m.university_id == viewer_m.university_id,
    )


def trusted_verification_clause(membership: type[UniversityMembership]) -> ColumnElement[bool]:
    """SQL mirror of ``UniversityMembership.has_trusted_verification``: currently verified, or
    alumni with a past verification."""
    return and_(
        membership.verified_at.is_not(None),
        or_(
            membership.verification_expires_at.is_(None),
            membership.verification_expires_at > func.now(),
            membership.relationship_type == MembershipRelationship.ALUMNI,
        ),
    )


async def in_university_community(
    db: AsyncSession, viewer_id: uuid.UUID, owner_id: uuid.UUID
) -> bool:
    return bool((await db.execute(select(_community_clause(viewer_id, owner_id)))).scalar())


async def is_hidden_from_members(db: AsyncSession, owner_id: uuid.UUID) -> bool:
    """True if the account is suspended or the profile was hidden by a moderator."""
    row = (
        await db.execute(
            select(User, StudentProfile.status)
            .join(StudentProfile, StudentProfile.user_id == User.id)
            .where(User.id == owner_id)
        )
    ).first()
    if row is None:
        return True
    user, profile_status = row
    suspended = user.effective_status(datetime.now(UTC)) is UserStatus.SUSPENDED
    return suspended or profile_status is not ContentStatus.VISIBLE


async def can_view_profile(db: AsyncSession, viewer_id: uuid.UUID, owner_id: uuid.UUID) -> bool:
    if viewer_id == owner_id:
        return True
    visibility = (
        await db.execute(
            select(UserPreferences.profile_visibility).where(UserPreferences.user_id == owner_id)
        )
    ).scalar_one_or_none()
    if visibility is None or await is_hidden_from_members(db, owner_id):
        return False
    if await is_blocked_between(db, viewer_id, owner_id):
        return False
    if await get_pending_request(db, sender_id=owner_id, recipient_id=viewer_id) is not None:
        return True
    if await are_connected(db, viewer_id, owner_id):
        return True
    if visibility is ProfileVisibility.MEMBERS:
        return True
    if visibility is ProfileVisibility.UNIVERSITY:
        return await in_university_community(db, viewer_id, owner_id)
    return False


def available_member_clause(viewer_id: uuid.UUID) -> ColumnElement[bool]:
    """SQL predicate over ``User`` joined with ``StudentProfile``: the member isn't blocked
    either way with the viewer, suspended, or hidden by moderators. Such members drop out of
    the viewer's connection lists and conversation counts (as everywhere else)."""
    return and_(
        or_(
            User.status != UserStatus.SUSPENDED,
            and_(User.status_until.is_not(None), User.status_until <= func.now()),
        ),
        StudentProfile.status == ContentStatus.VISIBLE,
        not_blocked_clause(viewer_id, User.id),
    )


def visible_to_viewer_clause(viewer_id: uuid.UUID) -> ColumnElement[bool]:
    """SQL predicate for list/search queries over ``User`` joined with ``UserPreferences`` and
    ``StudentProfile``. Encodes the same rules as ``can_view_profile`` (minus the
    pending-request exception, which only matters for direct profile views)."""
    connected = exists().where(
        or_(
            and_(Connection.user_a_id == viewer_id, Connection.user_b_id == User.id),
            and_(Connection.user_b_id == viewer_id, Connection.user_a_id == User.id),
        )
    )
    return and_(
        User.id != viewer_id,
        or_(
            User.status != UserStatus.SUSPENDED,
            and_(User.status_until.is_not(None), User.status_until <= func.now()),
        ),
        StudentProfile.status == ContentStatus.VISIBLE,
        not_blocked_clause(viewer_id, User.id),
        or_(
            UserPreferences.profile_visibility == ProfileVisibility.MEMBERS,
            and_(
                UserPreferences.profile_visibility == ProfileVisibility.UNIVERSITY,
                _community_clause(viewer_id, User.id),
            ),
            connected,
        ),
    )
