"""Applies and rollbacks in the staff service's background (D5).

A full IPEDS release is about 70,000 database statements to apply: well under a minute next to
the database, but past a 30-second proxy or load-balancer timeout once the database is a network
hop away. The request therefore only checks authority (an administrator with a fresh step-up, the
release named, the reviewed file) and records a job; the work runs here, in **one** transaction
that also records the job's outcome:

* success commits the import and ``succeeded`` together; a refusal (a stale dry run, a later
  import) rolls the import back and records ``failed`` with the reason;
* if the process stops (deploy, crash), nothing of the import commits; the job is then reported
  ``interrupted`` (no worker holds the import lock) and the same dry run can be applied again;
* one job at a time: a partial unique index on running jobs, and a transaction-level advisory lock
  held by the worker for the whole work transaction.

The work runs as the requesting administrator: the database re-verifies the same staff session
(``unibridge_staff_begin``) in the work transaction, so a revoked or expired session stops it, and
the guards see that administrator as the actor. Nothing here adds authority.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models.directory import DirectoryImportJob
from app.models.user import User
from app.services import staff_auth, staff_context

logger = logging.getLogger(__name__)

LOCK_KEY = 7_355_201_905  # pg advisory lock: "the directory import worker"
STARTUP_GRACE = timedelta(seconds=30)  # a just-recorded job whose worker hasn't locked yet
SessionFactory = Callable[[], AsyncSession]
Work = Callable[[AsyncSession, User], Awaitable[dict[str, Any]]]

_TASKS: set[asyncio.Task[None]] = set()


async def _worker_alive(db: AsyncSession) -> bool:
    """Whether some transaction holds the import lock (a job is really running)."""
    held = await db.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted "
            "AND ((classid::bigint << 32) | objid::bigint) = :key "
            "AND pid <> pg_backend_pid())"
        ),
        {"key": LOCK_KEY},
    )
    return bool(held)


async def reconcile(db: AsyncSession) -> None:
    """Report running jobs whose worker is gone as interrupted (nothing of them committed)."""
    stale = (
        await db.scalars(
            select(DirectoryImportJob).where(
                DirectoryImportJob.status == "running",
                DirectoryImportJob.started_at < datetime.now(UTC) - STARTUP_GRACE,
            )
        )
    ).all()
    if not stale or await _worker_alive(db):
        return
    for job in stale:
        job.status = "interrupted"
        job.finished_at = datetime.now(UTC)
        job.error_code = "interrupted"
        job.error_message = (
            "The staff service stopped before this finished. Nothing was changed; start it again."
        )
    await db.flush()


async def create(
    db: AsyncSession, *, kind: str, run_id: uuid.UUID, actor: User
) -> DirectoryImportJob:
    """Record the job in the request's transaction (the caller commits, then ``launch``es)."""
    await reconcile(db)
    running = await db.scalar(
        select(DirectoryImportJob).where(DirectoryImportJob.status == "running")
    )
    if running is not None:
        raise ConflictError(
            "Another import or rollback is running. Wait for it to finish.",
            code="import_job_running",
            details={"job_id": str(running.id)},
        )
    job = DirectoryImportJob(kind=kind, run_id=run_id, status="running", requested_by_id=actor.id)
    db.add(job)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError:  # a concurrent request recorded one first (partial unique index)
        raise ConflictError(
            "Another import or rollback is running. Wait for it to finish.",
            code="import_job_running",
        ) from None
    return job


async def get(db: AsyncSession, job_id: uuid.UUID) -> DirectoryImportJob:
    await reconcile(db)
    job = await db.get(DirectoryImportJob, job_id, populate_existing=True)
    if job is None:
        raise NotFoundError("This import job doesn't exist.")
    return job


def launch(job_id: uuid.UUID, actor_id: uuid.UUID, work: Work, sessions: SessionFactory) -> None:
    """Run ``work`` in the background (the staff session proof travels in the task's context)."""
    task = asyncio.create_task(_run(job_id, actor_id, work, sessions))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


async def wait_all() -> None:
    """Tests and shutdown: wait for the jobs started in this process."""
    while _TASKS:
        await asyncio.gather(*list(_TASKS), return_exceptions=True)


async def shutdown(*, grace: float) -> None:
    """Stopping the service: wait up to ``grace`` seconds, then cancel what still runs. A
    cancelled job's transaction rolls back (nothing of it commits); it reads as interrupted."""
    if not _TASKS:
        return
    _done, pending = await asyncio.wait(list(_TASKS), timeout=grace)
    for task in pending:
        task.cancel()
    if pending:
        logger.warning("directory_import_jobs_cancelled_at_shutdown", extra={"jobs": len(pending)})
        await asyncio.gather(*pending, return_exceptions=True)


async def _begin(db: AsyncSession, actor_id: uuid.UUID) -> User:
    await staff_auth.as_staff_role(db)
    actor = await db.get(User, actor_id)
    if actor is None:
        raise NotFoundError("The requesting administrator no longer exists.")
    await staff_context.begin(db, actor)  # re-verifies the staff session in this transaction
    return actor


async def _run(
    job_id: uuid.UUID, actor_id: uuid.UUID, work: Work, sessions: SessionFactory
) -> None:
    failure: tuple[str, str] | None = None
    async with sessions() as db:
        try:
            locked = await db.scalar(
                text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LOCK_KEY}
            )
            if not locked:
                raise ConflictError("Another import job holds the lock.", code="import_job_running")
            actor = await _begin(db, actor_id)
            job = await db.get(DirectoryImportJob, job_id, with_for_update=True)
            if job is None or job.status != "running":
                return
            result = await work(db, actor)
            job.status = "succeeded"
            job.finished_at = datetime.now(UTC)
            job.result = {k: v for k, v in result.items() if k != "result_run_id"}
            job.result_run_id = result.get("result_run_id")
            await db.commit()
            return
        except AppError as exc:
            failure = (exc.code, exc.message)
        except DBAPIError as exc:
            logger.warning("directory_import_job_refused", extra={"job_id": str(job_id)})
            failure = ("database_refused", str(getattr(exc, "orig", exc))[:400])
        except Exception:
            logger.exception("directory_import_job_failed", extra={"job_id": str(job_id)})
            failure = ("internal_error", "The import failed unexpectedly. Nothing was changed.")
        with contextlib.suppress(Exception):
            await db.rollback()
    if failure is None:
        return
    async with sessions() as db:
        try:
            await _begin(db, actor_id)
            job = await db.get(DirectoryImportJob, job_id, with_for_update=True)
            if job is not None and job.status == "running":
                job.status = "failed"
                job.finished_at = datetime.now(UTC)
                job.error_code, job.error_message = failure[0][:60], failure[1][:500]
                await db.commit()
        except Exception:
            logger.exception("directory_import_job_unrecorded", extra={"job_id": str(job_id)})
