"""Blocking and reporting (``/blocks*``, ``/reports``): what members send and see."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from app.core.enums import ReportReason, ReportTargetType
from app.schemas.common import APIModel, MultiLine, UserSummary

ReportDetails = MultiLine(1000, min_length=0)


class BlockCreate(APIModel):
    user_id: uuid.UUID


class BlockOut(APIModel):
    """A member you blocked (shown to you unmasked: you chose to block them)."""

    user: UserSummary
    created_at: datetime


class ReportCreate(APIModel):
    """``user``: an account (its profile is snapshotted). ``conversation``: messages in one of
    your conversations; ``target_id`` is the conversation, ``message_ids`` the 1-20 messages
    the other member sent that you choose to share, and ``share_messages`` must be true (your
    explicit consent to show them to moderators). ``question`` / ``answer``: a public post
    (``target_id`` is its id)."""

    target_type: ReportTargetType
    target_id: uuid.UUID
    reason: ReportReason
    details: ReportDetails | None = None
    message_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=20)
    share_messages: bool | None = None  # consent: must be true for message reports


class ReportReceipt(APIModel):
    """Neutral acknowledgement: no status, outcome or reviewer is ever shown to members."""

    id: uuid.UUID
    created_at: datetime
