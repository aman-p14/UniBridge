"""Connection requests and connections (``/connections*``)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from app.core.enums import ConnectionReason, ConnectionRequestStatus
from app.schemas.common import APIModel, MultiLine, UserSummary
from app.schemas.profiles import ConnectionStatus, RequestDirection
from app.schemas.refs import UniversityRef
from app.services.connection_rules import CannotRequestReason

RequestMessage = MultiLine(500, min_length=0)
RequestQuestion = MultiLine(500)


class ConnectionRequestCreate(APIModel):
    recipient_id: uuid.UUID
    reason: ConnectionReason
    message: RequestMessage = ""
    # Only with recipients who accept questions from you (see ``can_ask_question``).
    question: RequestQuestion | None = None
    # Optional context: the university this request is about (e.g. the one you were browsing).
    university_id: uuid.UUID | None = None


class RequestAction(StrEnum):
    ACCEPT = "accept"  # recipient
    DECLINE = "decline"  # recipient
    CANCEL = "cancel"  # sender


class ConnectionRequestUpdate(APIModel):
    action: RequestAction


class ConnectionRequestOut(APIModel):
    """A request seen by one of its two members. ``user`` is the *other* member."""

    id: uuid.UUID
    direction: RequestDirection
    status: ConnectionRequestStatus
    reason: ConnectionReason
    message: str
    question: str | None = None
    university: UniversityRef | None = None
    user: UserSummary
    created_at: datetime
    responded_at: datetime | None = None
    # The live connection this request created (accepted requests only).
    connection_id: uuid.UUID | None = None


class ConnectionOut(APIModel):
    id: uuid.UUID
    user: UserSummary
    created_at: datetime
    conversation_id: uuid.UUID | None = None


class ConnectionState(APIModel):
    """Where you stand with another member. Members you can't see read as ``none`` /
    ``unavailable`` (the response never reveals blocks, hidden profiles or missing accounts)."""

    user_id: uuid.UUID
    connection_status: ConnectionStatus = ConnectionStatus.NONE
    connection_id: uuid.UUID | None = None
    pending_request_id: uuid.UUID | None = None
    request_direction: RequestDirection | None = None
    can_request: bool = False
    cannot_request_reason: CannotRequestReason | None = None
    can_ask_question: bool = False
