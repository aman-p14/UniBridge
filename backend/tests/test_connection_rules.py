"""Shared connection-request eligibility rules (used by search cards, profiles, requests)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ConnectionReason, ConnectionRequestStatus, MembershipRelationship
from app.models.networking import ConnectionRequest
from app.models.safety import UserBlock
from app.services.connection_rules import CannotRequestReason, evaluate_request, evaluate_requests
from tests.factories import (
    create_discoverable_user,
    create_membership,
    create_university,
    create_user,
)


async def test_basic_outcomes(db: AsyncSession) -> None:
    sender = await create_user(db)
    open_user = await create_discoverable_user(db)
    blocked_user = await create_discoverable_user(db)
    closed_user = await create_discoverable_user(
        db, preferences={"accepts_connection_requests": False}
    )
    private_user = await create_user(db, preferences={"profile_visibility": "connections"})
    db.add(UserBlock(blocker_id=blocked_user.id, blocked_id=sender.id))
    await db.flush()

    results = await evaluate_requests(
        db, sender, [sender.id, open_user.id, blocked_user.id, closed_user.id, private_user.id]
    )
    assert results[sender.id].reason is CannotRequestReason.SELF
    assert results[open_user.id].can_request is True
    assert results[blocked_user.id].reason is CannotRequestReason.UNAVAILABLE
    assert results[closed_user.id].reason is CannotRequestReason.NOT_ACCEPTING
    assert results[private_user.id].reason is CannotRequestReason.UNAVAILABLE


async def test_pending_both_directions_and_cooldown(db: AsyncSession) -> None:
    sender = await create_user(db)
    target = await create_discoverable_user(db)
    asker = await create_discoverable_user(db)
    decliner = await create_discoverable_user(db)
    db.add_all(
        [
            ConnectionRequest(
                sender_id=sender.id,
                recipient_id=target.id,
                reason=ConnectionReason.NETWORKING,
                message="hi",
            ),
            ConnectionRequest(
                sender_id=asker.id,
                recipient_id=sender.id,
                reason=ConnectionReason.NETWORKING,
                message="hi",
            ),
            ConnectionRequest(
                sender_id=sender.id,
                recipient_id=decliner.id,
                reason=ConnectionReason.NETWORKING,
                message="hi",
                status=ConnectionRequestStatus.DECLINED,
                responded_at=datetime.now(UTC),
            ),
        ]
    )
    await db.flush()
    results = await evaluate_requests(db, sender, [target.id, asker.id, decliner.id])
    assert results[target.id].reason is CannotRequestReason.REQUEST_PENDING
    assert results[asker.id].reason is CannotRequestReason.REVERSE_REQUEST_PENDING
    assert results[asker.id].incoming_request_id is not None
    assert results[decliner.id].reason is CannotRequestReason.COOLDOWN


async def test_prospective_questions_preference(db: AsyncSession) -> None:
    university = await create_university(db)
    student = await create_discoverable_user(
        db, preferences={"accepts_prospective_questions": False}
    )
    await create_membership(db, student, university, verified=True)
    prospective = await create_user(db)
    await create_membership(
        db, prospective, university, relationship=MembershipRelationship.PROSPECTIVE
    )
    classmate = await create_user(db)
    await create_membership(db, classmate, university, verified=True)

    as_prospective = await evaluate_request(db, prospective, student.id)
    assert as_prospective.can_request is True
    assert as_prospective.can_ask_question is False
    as_classmate = await evaluate_request(db, classmate, student.id)
    assert as_classmate.can_ask_question is True


async def test_unverified_sender_must_verify(db: AsyncSession) -> None:
    sender = await create_user(db, verified=False)
    target = await create_discoverable_user(db)
    result = await evaluate_request(db, sender, target.id)
    assert result.reason is CannotRequestReason.VERIFY_EMAIL


async def test_state_ids_and_removal_cooldown(db: AsyncSession) -> None:
    from datetime import timedelta

    from app.models.networking import Connection
    from app.services.visibility import ordered_pair

    viewer = await create_user(db)
    target = await create_discoverable_user(db)
    friend = await create_discoverable_user(db)
    remover = await create_discoverable_user(db)
    old_remover = await create_discoverable_user(db)
    removed_by_viewer = await create_discoverable_user(db)
    pending = ConnectionRequest(
        sender_id=viewer.id, recipient_id=target.id, reason=ConnectionReason.NETWORKING, message=""
    )
    low, high = ordered_pair(viewer.id, friend.id)
    connection = Connection(user_a_id=low, user_b_id=high)
    now = datetime.now(UTC)

    def removed(other_id: uuid.UUID, by: uuid.UUID, days_ago: int) -> ConnectionRequest:
        return ConnectionRequest(
            sender_id=other_id,
            recipient_id=viewer.id,
            reason=ConnectionReason.NETWORKING,
            message="",
            status=ConnectionRequestStatus.REMOVED,
            removed_at=now - timedelta(days=days_ago),
            removed_by_id=by,
        )

    db.add_all(
        [
            pending,
            connection,
            removed(remover.id, remover.id, 1),  # they removed you: wait
            removed(old_remover.id, old_remover.id, 31),  # long ago: fine
            removed(removed_by_viewer.id, viewer.id, 1),  # you removed them: you may ask
        ]
    )
    await db.flush()

    results = await evaluate_requests(
        db, viewer, [target.id, friend.id, remover.id, old_remover.id, removed_by_viewer.id]
    )
    assert results[target.id].outgoing_request_id == pending.id
    assert results[friend.id].reason is CannotRequestReason.ALREADY_CONNECTED
    assert results[friend.id].connection_id == connection.id
    assert results[remover.id].reason is CannotRequestReason.COOLDOWN
    assert results[old_remover.id].can_request is True
    assert results[removed_by_viewer.id].can_request is True
