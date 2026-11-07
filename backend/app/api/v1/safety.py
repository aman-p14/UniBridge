"""Member safety: blocking (``/blocks*``) and reporting (``/reports``)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession
from app.core import rate_limit
from app.core.exceptions import ForbiddenError
from app.schemas.common import Page
from app.schemas.safety import BlockCreate, BlockOut, ReportCreate, ReportReceipt
from app.services import safety as safety_service
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["safety"])


@router.get("/blocks", response_model=Page[BlockOut], summary="List members I blocked")
async def list_blocks(db: DbSession, user: CurrentUser, params: PageParamsDep) -> Page[BlockOut]:
    """Only your own blocks. Nobody can find out who blocked them."""
    items, total = await safety_service.list_blocks(db, user.id, params)
    return Page[BlockOut](items=items, total=total, limit=params.limit, offset=params.offset)


@router.post(
    "/blocks",
    response_model=BlockOut,
    status_code=status.HTTP_201_CREATED,
    summary="Block a member",
)
async def block_member(data: BlockCreate, db: DbSession, user: CurrentUser) -> BlockOut:
    """Idempotent. Hides you from each other and ends requests, the connection, saved profiles
    and notifications between you, in one transaction. The member isn't notified. Open to any
    signed-in member (also unverified or restricted ones): it only ever reduces contact."""
    await rate_limit.check("block_user", user.id)
    block = await safety_service.block_user(db, user, data.user_id)
    await db.commit()
    return block


@router.delete(
    "/blocks/{user_id:uuid}", status_code=status.HTTP_204_NO_CONTENT, summary="Unblock a member"
)
async def unblock_member(user_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Idempotent. Nothing that blocking ended comes back."""
    await safety_service.unblock_user(db, user.id, user_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/reports",
    response_model=ReportReceipt,
    status_code=status.HTTP_201_CREATED,
    summary="Report a member or messages",
)
async def submit_report(data: ReportCreate, db: DbSession, user: CurrentUser) -> ReportReceipt:
    """Needs a verified email (restricted members may still report). One active report per
    target (409 ``report_already_open``). The reported member is never told. Message reports
    (``target_type=conversation``) need ``message_ids`` from the other member and
    ``share_messages=true``; anyone who isn't a participant gets 404."""
    if not user.is_email_verified:
        raise ForbiddenError(
            "Please verify your email address to do this.", code="email_not_verified"
        )
    await rate_limit.check("report_user", user.id)
    receipt = await safety_service.submit_report(db, user, data)
    await db.commit()
    return receipt
