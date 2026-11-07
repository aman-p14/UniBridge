"""Who may send a connection request to whom: the single implementation behind
``StudentCard.can_request``, ``PublicProfile.viewer_context.can_request``,
``GET /connections/status/{user_id}`` and request creation.

Evaluated in bulk with set-based queries (one round trip per rule, not per candidate).
Reasons that would reveal a block or a hidden profile collapse into ``unavailable``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import get_settings
from app.core.enums import (
    EXPERIENCED_RELATIONSHIPS,
    ConnectionRequestStatus,
    ContentStatus,
    UserStatus,
)
from app.models.membership import UniversityMembership
from app.models.networking import Connection, ConnectionRequest
from app.models.profile import StudentProfile
from app.models.user import User, UserPreferences
from app.services.blocks import blocked_either_way_ids
from app.services.visibility import trusted_verification_clause, visible_to_viewer_clause


class CannotRequestReason(StrEnum):
    SELF = "self"
    UNAVAILABLE = "unavailable"  # missing, inactive, hidden, not visible or blocked
    ALREADY_CONNECTED = "already_connected"
    REQUEST_PENDING = "request_pending"
    REVERSE_REQUEST_PENDING = "reverse_request_pending"  # they already asked you: accept it
    NOT_ACCEPTING = "not_accepting_requests"
    COOLDOWN = "cooldown"
    TOO_MANY_PENDING = "too_many_pending"
    TRY_LATER = "try_later"  # recipient reached today's incoming limit
    VERIFY_EMAIL = "verify_email"
    RESTRICTED = "restricted"


@dataclass(frozen=True)
class RequestEligibility:
    can_request: bool
    reason: CannotRequestReason | None = None
    # False when the recipient doesn't accept questions from senders who are "prospective
    # relative to them": the request must then not use reason=ask_question nor a question.
    can_ask_question: bool = True
    incoming_request_id: uuid.UUID | None = None  # set with REVERSE_REQUEST_PENDING
    outgoing_request_id: uuid.UUID | None = None  # set with REQUEST_PENDING
    connection_id: uuid.UUID | None = None  # set with ALREADY_CONNECTED


def _deny(reason: CannotRequestReason, **kwargs: object) -> RequestEligibility:
    return RequestEligibility(can_request=False, reason=reason, can_ask_question=False, **kwargs)  # type: ignore[arg-type]


async def _recipients_not_prospective_for(
    db: AsyncSession, sender_id: uuid.UUID, recipient_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """Recipients for whom the sender is NOT prospective: the sender holds a trusted-verified
    enrolled/alumni membership at a university where the recipient has a public
    enrolled/alumni membership."""
    recipient_m = aliased(UniversityMembership)
    sender_m = aliased(UniversityMembership)
    rows = await db.execute(
        select(recipient_m.user_id)
        .join(sender_m, sender_m.university_id == recipient_m.university_id)
        .where(
            recipient_m.user_id.in_(recipient_ids),
            recipient_m.is_public.is_(True),
            recipient_m.relationship_type.in_(EXPERIENCED_RELATIONSHIPS),
            sender_m.user_id == sender_id,
            sender_m.relationship_type.in_(EXPERIENCED_RELATIONSHIPS),
            trusted_verification_clause(sender_m),
        )
        .distinct()
    )
    return set(rows.scalars())


async def evaluate_requests(
    db: AsyncSession,
    sender: User,
    recipient_ids: Iterable[uuid.UUID],
    *,
    now: datetime | None = None,
) -> dict[uuid.UUID, RequestEligibility]:
    now = now or datetime.now(UTC)
    settings = get_settings()
    ids = list(dict.fromkeys(recipient_ids))
    if not ids:
        return {}

    if not sender.is_email_verified:
        return {rid: _deny(CannotRequestReason.VERIFY_EMAIL) for rid in ids}
    if sender.effective_status(now) is not UserStatus.ACTIVE:
        return {rid: _deny(CannotRequestReason.RESTRICTED) for rid in ids}

    # Recipient basics.
    basics = {
        row[0]: row
        for row in (
            await db.execute(
                select(
                    User.id,
                    User.status,
                    User.status_until,
                    User.email_verified_at,
                    StudentProfile.status,
                    UserPreferences.accepts_connection_requests,
                    UserPreferences.accepts_prospective_questions,
                )
                .join(StudentProfile, StudentProfile.user_id == User.id)
                .join(UserPreferences, UserPreferences.user_id == User.id)
                .where(User.id.in_(ids))
            )
        ).all()
    }
    visible = set(
        (
            await db.execute(
                select(User.id)
                .join(UserPreferences, UserPreferences.user_id == User.id)
                .join(StudentProfile, StudentProfile.user_id == User.id)
                .where(User.id.in_(ids), visible_to_viewer_clause(sender.id))
            )
        ).scalars()
    )
    blocked = await blocked_either_way_ids(db, sender.id)
    connected: dict[uuid.UUID, uuid.UUID] = {
        other_id: connection_id
        for other_id, connection_id in (
            await db.execute(
                select(
                    func.coalesce(
                        func.nullif(Connection.user_a_id, sender.id), Connection.user_b_id
                    ),
                    Connection.id,
                ).where(
                    or_(
                        and_(Connection.user_a_id == sender.id, Connection.user_b_id.in_(ids)),
                        and_(Connection.user_b_id == sender.id, Connection.user_a_id.in_(ids)),
                    )
                )
            )
        ).all()
    }
    pending_rows = (
        await db.execute(
            select(
                ConnectionRequest.id, ConnectionRequest.sender_id, ConnectionRequest.recipient_id
            ).where(
                ConnectionRequest.status == ConnectionRequestStatus.PENDING,
                or_(
                    and_(
                        ConnectionRequest.sender_id == sender.id,
                        ConnectionRequest.recipient_id.in_(ids),
                    ),
                    and_(
                        ConnectionRequest.recipient_id == sender.id,
                        ConnectionRequest.sender_id.in_(ids),
                    ),
                ),
            )
        )
    ).all()
    outgoing_pending = {r.recipient_id: r.id for r in pending_rows if r.sender_id == sender.id}
    incoming_pending = {r.sender_id: r.id for r in pending_rows if r.recipient_id == sender.id}
    cooling = set(
        (
            await db.execute(
                select(ConnectionRequest.recipient_id).where(
                    ConnectionRequest.sender_id == sender.id,
                    ConnectionRequest.recipient_id.in_(ids),
                    or_(
                        and_(
                            ConnectionRequest.status == ConnectionRequestStatus.DECLINED,
                            ConnectionRequest.responded_at
                            > now - timedelta(days=settings.declined_request_cooldown_days),
                        ),
                        and_(
                            ConnectionRequest.status == ConnectionRequestStatus.CANCELED,
                            ConnectionRequest.updated_at
                            > now - timedelta(days=settings.canceled_request_cooldown_days),
                        ),
                    ),
                )
            )
        ).scalars()
    )
    # The other member removed your connection recently (whoever sent the original request).
    cooling |= set(
        (
            await db.execute(
                select(ConnectionRequest.removed_by_id).where(
                    ConnectionRequest.status == ConnectionRequestStatus.REMOVED,
                    ConnectionRequest.removed_by_id.in_(ids),
                    or_(
                        ConnectionRequest.sender_id == sender.id,
                        ConnectionRequest.recipient_id == sender.id,
                    ),
                    ConnectionRequest.removed_at
                    > now - timedelta(days=settings.removed_connection_cooldown_days),
                )
            )
        ).scalars()
    )
    sender_pending_count = int(
        (
            await db.execute(
                select(func.count()).where(
                    ConnectionRequest.sender_id == sender.id,
                    ConnectionRequest.status == ConnectionRequestStatus.PENDING,
                )
            )
        ).scalar_one()
    )
    incoming_today = {
        rid: int(count)
        for rid, count in (
            await db.execute(
                select(ConnectionRequest.recipient_id, func.count())
                .where(
                    ConnectionRequest.recipient_id.in_(ids),
                    ConnectionRequest.created_at > now - timedelta(days=1),
                )
                .group_by(ConnectionRequest.recipient_id)
            )
        ).all()
    }
    not_prospective = await _recipients_not_prospective_for(db, sender.id, ids)

    results: dict[uuid.UUID, RequestEligibility] = {}
    for rid in ids:
        if rid == sender.id:
            results[rid] = _deny(CannotRequestReason.SELF)
            continue
        row = basics.get(rid)
        if row is None or rid in blocked:
            results[rid] = _deny(CannotRequestReason.UNAVAILABLE)
            continue
        _, status, status_until, email_verified_at, profile_status, accepts, accepts_prospective = (
            row
        )
        active = status is UserStatus.ACTIVE or (status_until is not None and status_until <= now)
        if (
            not active
            or email_verified_at is None
            or profile_status is not ContentStatus.VISIBLE
            or (rid not in visible and rid not in incoming_pending)
        ):
            results[rid] = _deny(CannotRequestReason.UNAVAILABLE)
        elif rid in connected:
            results[rid] = _deny(
                CannotRequestReason.ALREADY_CONNECTED, connection_id=connected[rid]
            )
        elif rid in incoming_pending:
            results[rid] = _deny(
                CannotRequestReason.REVERSE_REQUEST_PENDING,
                incoming_request_id=incoming_pending[rid],
            )
        elif rid in outgoing_pending:
            results[rid] = _deny(
                CannotRequestReason.REQUEST_PENDING, outgoing_request_id=outgoing_pending[rid]
            )
        elif not accepts:
            results[rid] = _deny(CannotRequestReason.NOT_ACCEPTING)
        elif rid in cooling:
            results[rid] = _deny(CannotRequestReason.COOLDOWN)
        elif sender_pending_count >= settings.max_pending_outgoing_requests:
            results[rid] = _deny(CannotRequestReason.TOO_MANY_PENDING)
        elif incoming_today.get(rid, 0) >= settings.max_incoming_requests_per_day:
            results[rid] = _deny(CannotRequestReason.TRY_LATER)
        else:
            results[rid] = RequestEligibility(
                can_request=True,
                can_ask_question=rid in not_prospective or bool(accepts_prospective),
            )
    return results


async def evaluate_request(
    db: AsyncSession, sender: User, recipient_id: uuid.UUID, *, now: datetime | None = None
) -> RequestEligibility:
    return (await evaluate_requests(db, sender, [recipient_id], now=now))[recipient_id]
