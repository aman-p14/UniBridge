"""Notification center schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.core.enums import NotificationType
from app.schemas.common import APIModel, UserSummary


class NotificationOut(APIModel):
    """One in-app notification. ``title``, ``body`` and ``link`` are rendered at read time from
    current data, so renamed or deleted records never leave stale text behind."""

    id: uuid.UUID
    type: NotificationType
    actor: UserSummary | None = None
    entity_type: str | None = None
    entity_id: uuid.UUID | None = None
    data: dict[str, Any]
    title: str
    body: str | None = None
    link: str | None = None
    read_at: datetime | None = None
    created_at: datetime


class UnreadCount(APIModel):
    count: int
