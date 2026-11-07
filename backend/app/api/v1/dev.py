"""Development-only helpers, mounted only when ENABLE_DEV_ENDPOINTS=true in development/test.

``GET /api/v1/dev/outbox`` lets local developers and the Playwright E2E suite read the emails
the app would have sent (verification links, codes) without a real mailbox.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.dependencies import DbSession
from app.core.security import decrypt_text
from app.models.notification import EmailOutbox
from app.schemas.common import APIModel

router = APIRouter(prefix="/dev", tags=["dev"])


class OutboxEmailOut(APIModel):
    id: uuid.UUID
    to_email: str | None
    subject: str | None
    body_text: str | None
    category: str
    status: str
    created_at: datetime


@router.get("/outbox", response_model=list[OutboxEmailOut], summary="Recent outbox emails (dev)")
async def list_outbox(
    db: DbSession,
    to: Annotated[str | None, Query(max_length=320)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[OutboxEmailOut]:
    stmt = select(EmailOutbox).order_by(EmailOutbox.created_at.desc()).limit(limit)
    if to:
        stmt = stmt.where(EmailOutbox.to_email == to.strip().lower())
    rows = (await db.execute(stmt)).scalars().all()
    return [
        OutboxEmailOut(
            id=row.id,
            to_email=row.to_email,
            subject=decrypt_text(row.subject),
            body_text=decrypt_text(row.body_text),
            category=row.category,
            status=row.status,
            created_at=row.created_at,
        )
        for row in rows
    ]
