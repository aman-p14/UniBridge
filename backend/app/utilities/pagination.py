"""Pagination helpers.

* Offset pagination (directories, lists, search): ``PageParams`` + ``paginate``.
* Cursor pagination (message streams): ``encode_cursor`` / ``decode_cursor`` over
  ``(created_at, id)`` so ordering is stable even when timestamps collide.
"""

from __future__ import annotations

import base64
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends, Query
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError

MAX_LIMIT = 100


@dataclass(frozen=True)
class PageParams:
    limit: int
    offset: int


def _page_params(
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT, description="Page size")] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000, description="Items to skip")] = 0,
) -> PageParams:
    return PageParams(limit=limit, offset=offset)


PageParamsDep = Annotated[PageParams, Depends(_page_params)]


async def count_rows(db: AsyncSession, stmt: Select[Any]) -> int:
    """Count rows of an arbitrary select (ordering removed)."""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    return int((await db.execute(count_stmt)).scalar_one())


async def paginate_scalars(
    db: AsyncSession, stmt: Select[Any], params: PageParams
) -> tuple[Sequence[Any], int]:
    """Execute ``stmt`` (which must already be ordered) as one page of ORM scalars + total."""
    total = await count_rows(db, stmt)
    rows = (await db.execute(stmt.limit(params.limit).offset(params.offset))).scalars().all()
    return rows, total


async def paginate_rows(
    db: AsyncSession, stmt: Select[Any], params: PageParams
) -> tuple[Sequence[Any], int]:
    """Like ``paginate_scalars`` but returns full Row tuples (multi-entity selects)."""
    total = await count_rows(db, stmt)
    rows = (await db.execute(stmt.limit(params.limit).offset(params.offset))).all()
    return rows, total


def encode_cursor(created_at: datetime, row_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}|{row_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        created_raw, id_raw = base64.urlsafe_b64decode(padded).decode().split("|", 1)
        return datetime.fromisoformat(created_raw), uuid.UUID(id_raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise BadRequestError("Invalid cursor.", code="invalid_cursor") from exc
