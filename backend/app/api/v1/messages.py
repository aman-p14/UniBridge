"""Direct messaging (``/conversations*``) between connected members.

Reading (inbox, a conversation, its messages, marking read) needs a verified email; restricted
members can still read their own correspondence (and report from it). Opening a conversation
and sending need ``VerifiedUser`` (verified and not restricted). Every conversation route
answers 404 to anyone who isn't a participant. Rules: ``app.services.messaging``.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.dependencies import CurrentUser, DbSession, VerifiedUser
from app.core.exceptions import ForbiddenError
from app.models.user import User
from app.schemas.common import CursorPage
from app.schemas.messages import (
    ConversationDetail,
    ConversationOpen,
    ConversationSummary,
    MessageCreate,
    MessageOut,
    ReadRequest,
    ReadState,
    UnreadMessages,
)
from app.services import messaging as messaging_service

router = APIRouter(tags=["messages"])

Limit = Annotated[int, Query(ge=1, le=100, description="Page size")]
Seq = Annotated[int | None, Query(ge=0, le=2**62)]


def _require_verified_email(user: User) -> User:
    if not user.is_email_verified:
        raise ForbiddenError(
            "Please verify your email address to do this.", code="email_not_verified"
        )
    return user


@router.get(
    "/conversations",
    response_model=CursorPage[ConversationSummary],
    summary="List my conversations",
)
async def list_conversations(
    db: DbSession,
    user: CurrentUser,
    q: Annotated[str | None, Query(max_length=100, description="Other member's name")] = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Limit = 20,
) -> CursorPage[ConversationSummary]:
    """Conversations with at least one message, most recent first (cursor-paged)."""
    _require_verified_email(user)
    return await messaging_service.list_conversations(
        db, user, q=(q or "").strip() or None, cursor=cursor, limit=limit
    )


# Declared before ``/conversations/{conversation_id}`` (a literal segment, not an id).
@router.get(
    "/conversations/unread-count", response_model=UnreadMessages, summary="Unread message counts"
)
async def unread_count(db: DbSession, user: CurrentUser) -> UnreadMessages:
    _require_verified_email(user)
    return await messaging_service.unread_totals(db, user)


@router.post(
    "/conversations",
    response_model=ConversationDetail,
    summary="Open a conversation with a connection",
)
async def open_conversation(
    data: ConversationOpen, db: DbSession, user: VerifiedUser
) -> ConversationDetail:
    """Returns the pair's conversation, creating it if needed (never a second one). Members you
    can't reach → 404 (same as a private profile); not connected → 409 ``not_connected``."""
    conversation = await messaging_service.open_conversation(db, user, data.user_id)
    await db.commit()
    return conversation


@router.get(
    "/conversations/{conversation_id:uuid}",
    response_model=ConversationDetail,
    summary="Get a conversation",
)
async def get_conversation(
    conversation_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> ConversationDetail:
    _require_verified_email(user)
    return await messaging_service.get_conversation(db, user, conversation_id)


@router.get(
    "/conversations/{conversation_id:uuid}/messages",
    response_model=CursorPage[MessageOut],
    summary="List messages",
)
async def list_messages(
    conversation_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    before_seq: Seq = None,
    after_seq: Seq = None,
    limit: Limit = 30,
) -> CursorPage[MessageOut]:
    """Oldest first within the page. No cursor: the latest messages. ``before_seq``: older
    history. ``after_seq``: messages since (polling and catching up after reconnecting)."""
    _require_verified_email(user)
    return await messaging_service.list_messages(
        db, user, conversation_id, before_seq=before_seq, after_seq=after_seq, limit=limit
    )


@router.post(
    "/conversations/{conversation_id:uuid}/messages",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
    summary="Send a message",
    responses={200: {"model": MessageOut, "description": "Retry of a message already stored"}},
)
async def send_message(
    conversation_id: uuid.UUID,
    data: MessageCreate,
    response: Response,
    db: DbSession,
    user: VerifiedUser,
) -> MessageOut:
    """201 once stored. Resending the same ``client_message_id`` returns the stored message
    with 200 (no duplicate, no second notification). Refusals: 409 ``not_connected`` or
    ``unavailable``; rate-limited (20 a minute, 120 an hour)."""
    message, created = await messaging_service.send_message(db, user, conversation_id, data)
    await db.commit()
    if not created:
        response.status_code = status.HTTP_200_OK
    return message


@router.post(
    "/conversations/{conversation_id:uuid}/read",
    response_model=ReadState,
    summary="Mark a conversation read",
)
async def mark_read(
    conversation_id: uuid.UUID, data: ReadRequest, db: DbSession, user: CurrentUser
) -> ReadState:
    """Moves your own read position up to ``up_to_seq`` (monotonic, capped at the last
    message) and clears the conversation's notification once nothing is unread."""
    _require_verified_email(user)
    state = await messaging_service.mark_read(db, user, conversation_id, data.up_to_seq)
    await db.commit()
    return state
