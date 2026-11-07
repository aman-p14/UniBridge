"""Periodic domain maintenance jobs, run by the worker every few minutes.

Jobs live in ``app/services/retention.py`` and register themselves with ``@register``
(signature: ``async def job(db, now) -> None``). Each must be idempotent and cheap when there is
nothing to do; each runs in its own transaction, and a failing job doesn't stop the others.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_sessionmaker

logger = logging.getLogger("app.maintenance")

Job = Callable[[AsyncSession, datetime], Awaitable[None]]

JOBS: list[Job] = []


def register(job: Job) -> Job:
    JOBS.append(job)
    return job


async def run_all(now: datetime) -> None:
    import app.services.retention  # noqa: F401 - registers the jobs

    for job in JOBS:
        async with get_sessionmaker()() as db:
            try:
                await job(db, now)
                await db.commit()
            except Exception:
                await db.rollback()
                logger.exception("maintenance_job_failed", extra={"job": job.__name__})
