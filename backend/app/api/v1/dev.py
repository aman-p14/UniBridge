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
from app.models.notification import EmailOutbox
from app.schemas.common import APIModel
from app.services.email import read_field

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
    # Recipients are encrypted (D4e), so filtering by address happens after decryption, over
    # recent rows only (development and E2E volumes).
    stmt = select(EmailOutbox).order_by(EmailOutbox.created_at.desc()).limit(500 if to else limit)
    rows = (await db.execute(stmt)).scalars().all()
    wanted = to.strip().lower() if to else None
    found: list[OutboxEmailOut] = []
    for row in rows:
        recipient = read_field(row, "to_email")
        if wanted is not None and (recipient or "").lower() != wanted:
            continue
        found.append(
            OutboxEmailOut(
                id=row.id,
                to_email=recipient,
                subject=read_field(row, "subject"),
                body_text=read_field(row, "body_text"),
                category=row.category,
                status=row.status,
                created_at=row.created_at,
            )
        )
        if len(found) >= limit:
            break
    return found
