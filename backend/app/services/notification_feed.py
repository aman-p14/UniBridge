"""Reading the notification center: cursor-paged feed, unread count and read receipts.

Creating notifications lives in ``app.services.notifications``. Here ``title``/``body``/``link``
are rendered at read time (``data`` holds IDs and fixed codes only), and actors come back as
``UserSummary`` so blocked, hidden or suspended members are masked for the viewer.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import NotificationType
from app.core.exceptions import NotFoundError
from app.models.notification import Notification
from app.models.university import University
from app.schemas.common import CursorPage, UserSummary
from app.schemas.notifications import NotificationOut
from app.services.user_summaries import MASKED_NAME, build_user_summaries
from app.utilities.pagination import decode_cursor, encode_cursor

SECURITY_TITLES: dict[str, str] = {
    "password_reset": "Your password was reset",
    "password_changed": "Your password was changed",
    "email_changed": "Your sign-in email was changed",
}
SECURITY_BODY = "If this wasn't you, reset your password right away and review your sessions."
MODERATION_BODY = "Questions or want a review? Contact support from the help page."
# Generic, fixed wording per action kind (``data.kind``): never who reported or the report text.
MODERATION_NOTICES: dict[str, tuple[str, str]] = {
    "warn": ("A moderator sent you a reminder about the community guidelines", MODERATION_BODY),
    "restrict": (
        "Your account is restricted for now",
        "You can't post, send requests or browse members until it ends. " + MODERATION_BODY,
    ),
    "suspend": ("Your account was suspended", MODERATION_BODY),
    "disable": ("Your account was disabled", MODERATION_BODY),
    "reinstate": ("Your account is fully active again", "Thanks for your patience."),
    "content_hide": (
        "A moderator hid one of your posts",
        "Others can't see it while it's hidden. " + MODERATION_BODY,
    ),
    "content_remove": ("A moderator removed one of your posts", MODERATION_BODY),
    "content_restore": (
        "One of your posts is visible again",
        "A moderator reviewed and restored it.",
    ),
}


# D4c: school-email verification notices. Fixed wording; the domain is the member's own and the
# school name is looked up at read time. Never who asked, who decided, the evidence or reasons.
AFFILIATIONS_LINK = "/settings/affiliations"
VERIFICATION_TYPES = frozenset(
    {
        NotificationType.VERIFICATION_COMPLETED,
        NotificationType.DOMAIN_REQUEST_DECIDED,
        NotificationType.VERIFICATION_SUSPENDED,
        NotificationType.VERIFICATION_RESTORED,
        NotificationType.VERIFICATION_CLEARED,
        NotificationType.VERIFICATION_EXPIRED,
    }
)


def _verification_notice(
    type_: NotificationType, data: dict[str, Any], school: str | None
) -> tuple[str, str | None, str | None]:
    domain = str(data.get("domain") or "") or None
    school_text = school or "your school"
    email = f"{domain} email" if domain else "school email"
    match type_:
        case NotificationType.DOMAIN_REQUEST_DECIDED if data.get("outcome") == "accepted":
            return (
                f"You can now verify your {email} for {school_text}",
                "Verifying shows that you control that mailbox. It doesn't confirm enrollment.",
                AFFILIATIONS_LINK,
            )
        case NotificationType.DOMAIN_REQUEST_DECIDED:
            return (
                f"We couldn't confirm {domain or 'that domain'} for {school_text}",
                "Your affiliation stays self-reported. If you have another email address from "
                "this school, you can verify with that one.",
                AFFILIATIONS_LINK,
            )
        case NotificationType.VERIFICATION_SUSPENDED:
            return (
                f"Your {email} verification for {school_text} is paused",
                "We're reviewing this school's email domain. Your verification badge is hidden "
                "until the review ends. You don't need to do anything now.",
                AFFILIATIONS_LINK,
            )
        case NotificationType.VERIFICATION_RESTORED:
            return (
                f"Your {email} verification for {school_text} is active again",
                "Your affiliation shows its verification badge again.",
                AFFILIATIONS_LINK,
            )
        case NotificationType.VERIFICATION_EXPIRED if data.get("extended_until"):
            until = _month_year(data.get("extended_until"))
            return (
                f"Your {email} verification for {school_text} has ended",
                "As an alum, your affiliation shows it as a past verification"
                + (f" until {until}" if until else "")
                + ". It doesn't show you still have that mailbox. Verify again with a current "
                "school address if you have one.",
                AFFILIATIONS_LINK,
            )
        case NotificationType.VERIFICATION_EXPIRED:
            return (
                f"Your {email} verification for {school_text} has expired",
                "Your badge no longer shows. Verify again from your affiliations with an address "
                "the school currently issues.",
                AFFILIATIONS_LINK,
            )
        case _:  # VERIFICATION_CLEARED
            return (
                f"Please verify your school email for {school_text} again",
                "Your earlier verification ended after a review. You can verify again from your "
                "affiliations with an address the school currently issues.",
                AFFILIATIONS_LINK,
            )


def _month_year(value: Any) -> str | None:
    try:
        return datetime.fromisoformat(str(value)).strftime("%b %Y")
    except (TypeError, ValueError):
        return None


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _actor_name(actor: UserSummary | None) -> str:
    return actor.display_name if actor is not None else MASKED_NAME


def _render(
    row: Notification, actor: UserSummary | None, university_names: dict[uuid.UUID, str]
) -> tuple[str, str | None, str | None]:
    """(title, body, link) for one notification."""
    data = row.data or {}
    match row.type:
        case NotificationType.SECURITY_ALERT:
            title = SECURITY_TITLES.get(str(data.get("event")), "Security alert for your account")
            return title, SECURITY_BODY, "/settings/account"
        case NotificationType.VERIFICATION_COMPLETED:
            university_id = _uuid(data.get("university_id"))
            name = university_names.get(university_id) if university_id else None
            subject = f"Your {name} email" if name else "Your university email"
            title = f"{subject} is verified"
            body = "Your affiliation now shows a verification badge."
            return title, body, "/settings/affiliations"
        case (
            NotificationType.DOMAIN_REQUEST_DECIDED
            | NotificationType.VERIFICATION_SUSPENDED
            | NotificationType.VERIFICATION_RESTORED
            | NotificationType.VERIFICATION_CLEARED
            | NotificationType.VERIFICATION_EXPIRED
        ):
            university_id = _uuid(data.get("university_id"))
            school = university_names.get(university_id) if university_id else None
            return _verification_notice(row.type, data, school)
        case NotificationType.CONNECTION_REQUEST_RECEIVED:
            title = f"{_actor_name(actor)} sent you a connection request"
            return title, None, "/connections?tab=received"
        case NotificationType.CONNECTION_REQUEST_ACCEPTED:
            title = f"{_actor_name(actor)} accepted your connection request"
            if actor is not None and not actor.masked:
                return title, None, f"/students/{actor.id}"
            return title, None, "/connections"
        case NotificationType.NEW_MESSAGE:
            count = data.get("count")
            plural = isinstance(count, int) and count > 1
            noun = f"{count} new messages" if plural else "a new message"
            link = f"/messages/{row.entity_id}" if row.entity_id else "/messages"
            return f"{_actor_name(actor)} sent you {noun}", None, link
        case NotificationType.QUESTION_ANSWERED:
            count = data.get("count")
            if isinstance(count, int) and count > 1:
                title = f"{count} new answers to your question"
            else:
                title = f"{_actor_name(actor)} answered your question"
            return title, None, f"/questions/{row.entity_id}" if row.entity_id else None
        case NotificationType.ANSWER_MARKED_HELPFUL:
            question_id = _uuid(data.get("question_id"))
            link = f"/questions/{question_id}#answer-{row.entity_id}" if question_id else None
            return "Your answer was accepted by the person who asked", None, link
        case NotificationType.MODERATION_NOTICE:
            title, body = MODERATION_NOTICES.get(
                str(data.get("kind")),
                ("A moderator reviewed activity on your account", MODERATION_BODY),
            )
            return title, body, "/guidelines"
        case NotificationType.REPORT_RECEIVED:
            return (
                "We received your report",
                "Our moderators review reports against the community guidelines. We don't tell "
                "the member who reported them, and you won't hear about the outcome.",
                "/guidelines",
            )
    return "New notification", None, None  # pragma: no cover - every enum member is handled


async def _university_names(db: AsyncSession, rows: Sequence[Notification]) -> dict[uuid.UUID, str]:
    ids = {
        university_id
        for row in rows
        if row.type in VERIFICATION_TYPES
        and (university_id := _uuid((row.data or {}).get("university_id"))) is not None
    }
    if not ids:
        return {}
    result = await db.execute(select(University.id, University.name).where(University.id.in_(ids)))
    return {university_id: name for university_id, name in result.all()}


async def list_notifications(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    unread_only: bool,
    cursor: str | None,
    limit: int,
) -> CursorPage[NotificationOut]:
    """Newest first, keyed by ``(created_at, id)`` so pages never skip or repeat rows."""
    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    if cursor:
        created_at, row_id = decode_cursor(cursor)
        stmt = stmt.where(
            tuple_(Notification.created_at, Notification.id) < tuple_(created_at, row_id)
        )
    stmt = stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit + 1)
    rows = list((await db.execute(stmt)).scalars())
    has_more = len(rows) > limit
    rows = rows[:limit]

    actors = await build_user_summaries(
        db, {row.actor_id for row in rows if row.actor_id is not None}, viewer_id=user_id
    )
    university_names = await _university_names(db, rows)
    items = []
    for row in rows:
        actor = actors.get(row.actor_id) if row.actor_id is not None else None
        title, body, link = _render(row, actor, university_names)
        items.append(
            NotificationOut(
                id=row.id,
                type=row.type,
                actor=actor,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                data=row.data or {},
                title=title,
                body=body,
                link=link,
                read_at=row.read_at,
                created_at=row.created_at,
            )
        )
    next_cursor = encode_cursor(rows[-1].created_at, rows[-1].id) if has_more and rows else None
    return CursorPage[NotificationOut](items=items, next_cursor=next_cursor, has_more=has_more)


async def unread_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    stmt = select(func.count()).where(
        Notification.user_id == user_id, Notification.read_at.is_(None)
    )
    return int((await db.execute(stmt)).scalar_one())


async def mark_read(db: AsyncSession, user_id: uuid.UUID, notification_id: uuid.UUID) -> None:
    """Idempotent for the owner; anyone else's (or a missing) notification is a 404."""
    owned = await db.scalar(
        select(Notification.id).where(
            Notification.id == notification_id, Notification.user_id == user_id
        )
    )
    if owned is None:
        raise NotFoundError("Notification not found.")
    await db.execute(
        update(Notification)
        .where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=func.now())
        .execution_options(synchronize_session=False)
    )


async def mark_all_read(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        .values(read_at=func.now())
        .execution_options(synchronize_session=False)
    )
