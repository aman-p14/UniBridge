"""Creating in-app notifications and (preference-aware) notification emails.

Other modules call ``notify(...)`` / ``notify_new_message(...)`` inside their own transaction;
nothing here commits. Notifications between users who have blocked each other are suppressed.
``data`` holds IDs and counts only; names/titles are looked up when notifications are read.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Integer, func, select, text, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import NotificationType, UserStatus
from app.models.notification import Notification
from app.models.user import User, UserPreferences
from app.services.blocks import is_blocked_between
from app.services.email import EmailContent, enqueue_email

# Notification types whose email can be turned off, mapped to the preference column.
EMAIL_PREFERENCE_FIELDS: dict[NotificationType, str] = {
    NotificationType.CONNECTION_REQUEST_RECEIVED: "email_connection_requests",
    NotificationType.CONNECTION_REQUEST_ACCEPTED: "email_connection_accepted",
    NotificationType.NEW_MESSAGE: "email_messages",
    NotificationType.QUESTION_ANSWERED: "email_answers",
}
# Always emailed regardless of preferences: account security, and moderation notices (a
# suspended member can't sign in to read them in-app).
MANDATORY_EMAIL_TYPES = frozenset(
    {NotificationType.SECURITY_ALERT, NotificationType.MODERATION_NOTICE}
)


async def _email_if_allowed(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    type_: NotificationType,
    content: EmailContent,
    dedupe_key: str | None,
) -> bool:
    row = (
        await db.execute(
            select(User, UserPreferences)
            .join(UserPreferences, UserPreferences.user_id == User.id)
            .where(User.id == user_id)
        )
    ).first()
    if row is None:
        return False
    user, prefs = row
    if type_ not in MANDATORY_EMAIL_TYPES:
        # No social email to suspended members. Mandatory types still go out: a suspension
        # notice is sent *after* the account is suspended, and it's the member's only way to
        # learn the end date and how to ask for a review.
        if user.effective_status(datetime.now(UTC)) is UserStatus.SUSPENDED:
            return False
        field = EMAIL_PREFERENCE_FIELDS.get(type_)
        if field is None or not getattr(prefs, field):
            return False
    return await enqueue_email(
        db,
        to_email=user.email,
        content=content,
        category=f"notification.{type_.value}",
        user_id=user.id,
        dedupe_key=dedupe_key,
    )


async def notify(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    type_: NotificationType,
    actor_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    data: dict[str, Any] | None = None,
    email: EmailContent | None = None,
    email_dedupe_key: str | None = None,
) -> Notification | None:
    """Create an in-app notification (and optionally email it, honoring preferences).

    ``data`` must contain only IDs/counts (never names, titles or message text).
    """
    if actor_id is not None and (
        actor_id == user_id or await is_blocked_between(db, user_id, actor_id)
    ):
        return None
    notification = Notification(
        user_id=user_id,
        type=type_,
        actor_id=actor_id,
        entity_type=entity_type,
        entity_id=entity_id,
        data=data or {},
    )
    db.add(notification)
    if email is not None:
        await _email_if_allowed(
            db, user_id=user_id, type_=type_, content=email, dedupe_key=email_dedupe_key
        )
    return notification


# Coalescing targets: one *unread* notification of these types per (user, entity), enforced by
# partial unique indexes with exactly these predicates (models/notification.py).
_COALESCED: dict[NotificationType, str] = {
    NotificationType.NEW_MESSAGE: "type = 'new_message' AND read_at IS NULL",
    NotificationType.QUESTION_ANSWERED: "type = 'question_answered' AND read_at IS NULL",
}


async def _notify_coalesced(
    db: AsyncSession,
    *,
    type_: NotificationType,
    recipient_id: uuid.UUID,
    actor_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    data: dict[str, Any],
    email: EmailContent | None,
    cooldown_hours: int,
) -> None:
    """One unread notification per entity whose ``count`` grows (DB-enforced upsert, so
    concurrent events can't create a second one), and at most one email per entity per
    cooldown window. Nothing crosses a block."""
    if await is_blocked_between(db, recipient_id, actor_id):
        return
    stmt = insert(Notification).values(
        user_id=recipient_id,
        type=type_,
        actor_id=actor_id,
        entity_type=entity_type,
        entity_id=entity_id,
        data={"count": 1, **data},
    )
    previous_count = func.coalesce(Notification.data["count"].astext.cast(Integer), 1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[Notification.user_id, Notification.entity_id],
        index_where=text(_COALESCED[type_]),
        set_={
            "data": func.jsonb_build_object("count", previous_count + 1).op("||")(
                func.cast(stmt.excluded.data, JSONB).op("-")("count")
            ),
            "actor_id": stmt.excluded.actor_id,
            "updated_at": func.now(),
        },
    )
    await db.execute(stmt)
    if email is not None:
        bucket = int(datetime.now(UTC).timestamp()) // (cooldown_hours * 3600)
        await _email_if_allowed(
            db,
            user_id=recipient_id,
            type_=type_,
            content=email,
            dedupe_key=f"{type_.value}:{recipient_id}:{entity_id}:{bucket}",
        )


async def notify_new_message(
    db: AsyncSession,
    *,
    recipient_id: uuid.UUID,
    sender_id: uuid.UUID,
    conversation_id: uuid.UUID,
    email: EmailContent | None = None,
) -> None:
    """Coalesce message notifications: one unread ``new_message`` notification per conversation
    (DB-enforced upsert), and at most one email per conversation per cooldown window."""
    await _notify_coalesced(
        db,
        type_=NotificationType.NEW_MESSAGE,
        recipient_id=recipient_id,
        actor_id=sender_id,
        entity_type="conversation",
        entity_id=conversation_id,
        data={},
        email=email,
        cooldown_hours=get_settings().message_email_cooldown_hours,
    )


async def notify_question_answered(
    db: AsyncSession,
    *,
    asker_id: uuid.UUID,
    answerer_id: uuid.UUID,
    question_id: uuid.UUID,
    answer_id: uuid.UUID,
    email: EmailContent | None = None,
) -> None:
    """One unread "your question was answered" notification per question (``count`` answers,
    the latest answer and answerer), and at most one email per question per cooldown window
    (honoring the ``email_answers`` preference)."""
    await _notify_coalesced(
        db,
        type_=NotificationType.QUESTION_ANSWERED,
        recipient_id=asker_id,
        actor_id=answerer_id,
        entity_type="question",
        entity_id=question_id,
        data={"answer_id": str(answer_id)},
        email=email,
        cooldown_hours=get_settings().answer_email_cooldown_hours,
    )


async def mark_conversation_notifications_read(
    db: AsyncSession, *, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    """Reading a conversation clears its new_message notification (no double-counted badges)."""
    await db.execute(
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.type == NotificationType.NEW_MESSAGE,
            Notification.entity_id == conversation_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=func.now())
    )
