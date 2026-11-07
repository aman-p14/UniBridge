"""Serialize changes to the relationship between two members.

Blocking, sending a connection request and accepting one each take a transaction-scoped
Postgres advisory lock on the (unordered) pair before reading any state. A block therefore can't
interleave with a concurrent request or acceptance: whichever transaction locks second sees the
first one's committed result (READ COMMITTED re-reads per statement). Unique indexes stay in
place as the backstop. Locks are released at commit or rollback.
"""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.visibility import ordered_pair


def pair_lock_key(a: uuid.UUID, b: uuid.UUID) -> int:
    """Signed 64-bit key, identical for (a, b) and (b, a)."""
    low, high = ordered_pair(a, b)
    digest = hashlib.sha256(b"pair:" + low.bytes + high.bytes).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


async def lock_pair(db: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> None:
    await db.execute(select(func.pg_advisory_xact_lock(pair_lock_key(a, b))))
