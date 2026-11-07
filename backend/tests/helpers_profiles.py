"""Arrange helpers for profile, onboarding, matching and discovery tests (flush, no commit)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ConnectionReason, MembershipRelationship
from app.models.networking import (
    Connection,
    ConnectionRequest,
    Conversation,
    ConversationParticipant,
)
from app.models.safety import UserBlock
from app.models.university import Major, University
from app.models.user import User
from app.services.visibility import ordered_pair
from tests.factories import create_discoverable_user, create_membership, create_user

API = "/api/v1"


async def make_member(
    db: AsyncSession,
    university: University | None = None,
    *,
    major: Major | None = None,
    relationship: MembershipRelationship = MembershipRelationship.ENROLLED,
    verified: bool = True,
    is_public: bool = True,
    is_primary: bool = True,
    is_transfer: bool = False,
    discoverable: bool = True,
    preferences: dict[str, Any] | None = None,
    profile: dict[str, Any] | None = None,
    **user_kwargs: Any,
) -> User:
    """A (discoverable by default) member with an optional membership at ``university``."""
    factory = create_discoverable_user if discoverable else create_user
    user = await factory(db, preferences=preferences, profile=profile, **user_kwargs)
    if university is not None:
        await create_membership(
            db,
            user,
            university,
            relationship=relationship,
            major=major,
            verified=verified,
            is_public=is_public,
            is_primary=is_primary,
            is_transfer=is_transfer,
        )
    return user


async def block(db: AsyncSession, blocker: User, blocked: User) -> None:
    db.add(UserBlock(blocker_id=blocker.id, blocked_id=blocked.id))
    await db.flush()


async def connect(db: AsyncSession, a: User, b: User) -> Connection:
    low, high = ordered_pair(a.id, b.id)
    connection = Connection(user_a_id=low, user_b_id=high)
    db.add(connection)
    await db.flush()
    return connection


async def send_request(db: AsyncSession, sender: User, recipient: User) -> ConnectionRequest:
    request = ConnectionRequest(
        sender_id=sender.id,
        recipient_id=recipient.id,
        reason=ConnectionReason.NETWORKING,
        message="Hi there",
    )
    db.add(request)
    await db.flush()
    return request


async def open_conversation(db: AsyncSession, a: User, b: User) -> Conversation:
    low, high = ordered_pair(a.id, b.id)
    conversation = Conversation(direct_key=f"{low}:{high}")
    db.add(conversation)
    await db.flush()
    db.add_all(
        [
            ConversationParticipant(conversation_id=conversation.id, user_id=a.id),
            ConversationParticipant(conversation_id=conversation.id, user_id=b.id),
        ]
    )
    await db.flush()
    return conversation


def card_ids(body: dict[str, Any]) -> list[str]:
    return [item["user"]["id"] for item in body["items"]]
