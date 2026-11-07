"""Notification center endpoints (``/notifications*``)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.dependencies import CurrentUser, DbSession
from app.schemas.common import CursorPage
from app.schemas.notifications import NotificationOut, UnreadCount
from app.services import notification_feed

router = APIRouter(tags=["notifications"])


@router.get("/notifications", summary="List my notifications")
async def list_notifications(
    db: DbSession,
    user: CurrentUser,
    unread_only: bool = False,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> CursorPage[NotificationOut]:
    """Newest first. Pass the previous page's ``next_cursor`` to load older notifications."""
    return await notification_feed.list_notifications(
        db, user.id, unread_only=unread_only, cursor=cursor, limit=limit
    )


@router.get("/notifications/unread-count", summary="Count my unread notifications")
async def get_unread_count(db: DbSession, user: CurrentUser) -> UnreadCount:
    return UnreadCount(count=await notification_feed.unread_count(db, user.id))


@router.patch(
    "/notifications/{notification_id:uuid}/read",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark a notification as read",
)
async def mark_notification_read(
    notification_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> Response:
    """Idempotent. Another member's notification is a 404."""
    await notification_feed.mark_read(db, user.id, notification_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/notifications/read-all",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark all my notifications as read",
)
async def mark_all_notifications_read(db: DbSession, user: CurrentUser) -> Response:
    await notification_feed.mark_all_read(db, user.id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
