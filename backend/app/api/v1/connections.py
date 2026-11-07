"""Connection requests and connections (``/connections*``)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.dependencies import CurrentUser, DbSession, VerifiedUser, require_verified_active
from app.core import rate_limit
from app.core.enums import ConnectionReason, ConnectionRequestStatus
from app.core.text import clean_single_line
from app.schemas.common import Page
from app.schemas.connections import (
    ConnectionOut,
    ConnectionRequestCreate,
    ConnectionRequestOut,
    ConnectionRequestUpdate,
    ConnectionState,
    RequestAction,
)
from app.schemas.profiles import RequestDirection
from app.services import connections as connection_service
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["connections"])


@router.post(
    "/connections/requests",
    response_model=ConnectionRequestOut,
    status_code=status.HTTP_201_CREATED,
    summary="Send a connection request",
)
async def send_connection_request(
    data: ConnectionRequestCreate, db: DbSession, user: VerifiedUser
) -> ConnectionRequestOut:
    """Uses the same rules as ``can_request`` on cards and profiles. Members you can't see get
    a generic 404; other refusals are 409 with the ``cannot_request_reason`` as the code
    (``request_pending``, ``reverse_request_pending``, ``already_connected``, ``cooldown``…)."""
    await rate_limit.check("connection_request_user", user.id)
    request = await connection_service.send_request(db, user, data)
    await db.commit()
    return request


@router.get(
    "/connections/requests",
    response_model=Page[ConnectionRequestOut],
    summary="List my connection requests",
)
async def list_connection_requests(
    db: DbSession,
    user: VerifiedUser,
    params: PageParamsDep,
    direction: RequestDirection,
    status_: Annotated[
        list[ConnectionRequestStatus] | None,
        Query(alias="status", max_length=5, description="Any of these (default: pending)"),
    ] = None,
    reason: Annotated[
        list[ConnectionReason] | None, Query(max_length=7, description="Any of these")
    ] = None,
) -> Page[ConnectionRequestOut]:
    """``incoming`` = requests sent to me; ``outgoing`` = requests I sent. Newest first."""
    items, total = await connection_service.list_requests(
        db,
        user.id,
        direction=direction,
        statuses=list(dict.fromkeys(status_ or [ConnectionRequestStatus.PENDING])),
        reasons=list(dict.fromkeys(reason or [])),
        params=params,
    )
    return Page[ConnectionRequestOut](
        items=items, total=total, limit=params.limit, offset=params.offset
    )


@router.patch(
    "/connections/requests/{request_id:uuid}",
    response_model=ConnectionRequestOut,
    summary="Accept, decline or cancel a connection request",
)
async def update_connection_request(
    request_id: uuid.UUID, data: ConnectionRequestUpdate, db: DbSession, user: CurrentUser
) -> ConnectionRequestOut:
    """``accept``/``decline``: the recipient; ``cancel``: the sender. 409
    ``request_not_pending`` once the request was answered or canceled. Accepting needs a
    verified email (like every social write); declining and canceling don't."""
    if data.action is RequestAction.ACCEPT:
        await require_verified_active(user)
    request = await connection_service.respond_to_request(db, user, request_id, data.action)
    await db.commit()
    return request


@router.get("/connections", response_model=Page[ConnectionOut], summary="List my connections")
async def list_connections(
    db: DbSession,
    user: VerifiedUser,
    params: PageParamsDep,
    q: Annotated[str | None, Query(max_length=100, description="Filter by name")] = None,
) -> Page[ConnectionOut]:
    cleaned = clean_single_line(q) if q else ""
    items, total = await connection_service.list_connections(
        db, user.id, q=cleaned or None, params=params
    )
    return Page[ConnectionOut](items=items, total=total, limit=params.limit, offset=params.offset)


@router.get(
    "/connections/status/{user_id:uuid}",
    response_model=ConnectionState,
    summary="Get my connection status with a member",
)
async def get_connection_status(
    user_id: uuid.UUID, db: DbSession, user: VerifiedUser
) -> ConnectionState:
    """Same answer for missing, hidden and blocked members (``none`` / ``unavailable``)."""
    return await connection_service.get_connection_state(db, user, user_id)


@router.delete(
    "/connections/{connection_id:uuid}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a connection",
)
async def remove_connection(connection_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Either member can remove it; the other member isn't notified. 404 if it isn't yours
    (or was already removed)."""
    await connection_service.remove_connection(db, user.id, connection_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
