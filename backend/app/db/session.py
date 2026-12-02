"""Async engine, session factory and the per-request session dependency.

Transaction convention (important):
* Services never call ``commit()``; they ``flush()`` when they need generated values.
* The route handler calls ``await db.commit()`` exactly once, after all writes succeed, so
  every request is one atomic unit of work. Exceptions roll the session back.
* Security counters (rate limits) commit in their own transaction (``app.core.rate_limit``);
  single-use tokens and attempt counters are consumed with guarded ``UPDATE ... RETURNING``.
* A request that wrote but did not commit is a bug: it is logged (and raises in tests).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, SessionTransaction

from app.core.config import get_settings

logger = logging.getLogger("app.db")

_UNCOMMITTED = "uncommitted_writes"


@event.listens_for(Session, "after_flush")
def _mark_uncommitted(session: Session, _flush_context: object) -> None:
    session.info[_UNCOMMITTED] = True


@event.listens_for(Session, "after_commit")
def _clear_on_commit(session: Session) -> None:
    session.info.pop(_UNCOMMITTED, None)


@event.listens_for(Session, "after_soft_rollback")
def _clear_on_rollback(session: Session, previous_transaction: SessionTransaction) -> None:
    # Only when the root transaction ends; a SAVEPOINT rollback keeps outer writes pending.
    if previous_transaction.parent is None:
        session.info.pop(_UNCOMMITTED, None)


@event.listens_for(Session, "after_begin")
def _run_as_database_role(
    session: Session, transaction: SessionTransaction, connection: object
) -> None:
    """Shared-login development and tests: every transaction (and savepoint) starts as the
    configured runtime role, so code is exercised with that role's privileges. Deployed
    processes log in as their role and leave DATABASE_ROLE unset."""
    role = get_settings().database_role
    # The session's outermost transaction only: a savepoint inside a staff operation must keep
    # the role that operation switched to. Sessions that share another session's connection
    # (the test harness's rate-limit counters) opt out.
    if role is not None and not transaction.nested and not session.info.get("keep_role"):
        connection.exec_driver_sql(f"SET LOCAL ROLE {role}")  # type: ignore[attr-defined]


def has_uncommitted_writes(session: AsyncSession) -> bool:
    sync = session.sync_session
    return bool(sync.info.get(_UNCOMMITTED) or sync.new or sync.dirty or sync.deleted)


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    return create_async_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        echo=settings.db_echo,
        # Never put bound values (message bodies, emails, token hashes) into error strings or
        # SQL echo logs: a logged database error must not leak user content.
        hide_parameters=True,
        connect_args=deployed_connect_args(settings.is_deployed),
    )


def deployed_connect_args(deployed: bool) -> dict[str, object]:
    """Staging and production mark every connection ``unibridge.deployed = 'on'``; the database
    then refuses demo-fixture domains outright (trigger in ``app.models.domains``)."""
    return {"server_settings": {"unibridge.deployed": "on"}} if deployed else {}


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request, rolled back if not committed."""
    async with get_sessionmaker()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        if has_uncommitted_writes(session):
            logger.error("uncommitted_writes_discarded")
            await session.rollback()
