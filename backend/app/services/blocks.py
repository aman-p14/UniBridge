"""Block lookups shared by discovery, profiles, connections, messaging and notifications.

Blocking is symmetric in effect: if either user blocked the other, they are hidden from each
other and cannot interact.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Select, and_, exists, or_, select, union
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.safety import UserBlock


async def is_blocked_between(db: AsyncSession, user_a: uuid.UUID, user_b: uuid.UUID) -> bool:
    stmt = select(
        exists().where(
            or_(
                and_(UserBlock.blocker_id == user_a, UserBlock.blocked_id == user_b),
                and_(UserBlock.blocker_id == user_b, UserBlock.blocked_id == user_a),
            )
        )
    )
    return bool((await db.execute(stmt)).scalar())


def blocked_either_way_subquery(user_id: uuid.UUID) -> Select[tuple[uuid.UUID]]:
    """SELECT of user ids that ``user_id`` blocked or that blocked ``user_id``.

    Use as ``User.id.not_in(blocked_either_way_subquery(viewer_id))``.
    """
    return select(
        union(
            select(UserBlock.blocked_id.label("uid")).where(UserBlock.blocker_id == user_id),
            select(UserBlock.blocker_id.label("uid")).where(UserBlock.blocked_id == user_id),
        )
        .subquery()
        .c.uid
    )


def not_blocked_clause(
    viewer_id: uuid.UUID, other_user_id_column: ColumnElement[uuid.UUID]
) -> ColumnElement[bool]:
    """SQL predicate: no block in either direction between viewer and ``other_user_id_column``."""
    return ~exists().where(
        or_(
            and_(UserBlock.blocker_id == viewer_id, UserBlock.blocked_id == other_user_id_column),
            and_(UserBlock.blocker_id == other_user_id_column, UserBlock.blocked_id == viewer_id),
        )
    )


async def blocked_either_way_ids(db: AsyncSession, user_id: uuid.UUID) -> set[uuid.UUID]:
    rows = await db.execute(blocked_either_way_subquery(user_id))
    return {row[0] for row in rows}
