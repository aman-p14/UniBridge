"""Coordinating trust-granting and trust-withdrawing operations (D4d-8).

Required behavior: a verification never becomes trusted after a conflicting pause, revocation or
retirement has already committed. Every interleaving must equal some serial order:

- pause commits first -> the confirmation is refused (``verification_paused``);
- confirmation commits first -> the claim is trusted; the later pause leaves it alone;
- domain or link revocation first -> the confirmation is refused (``domain_not_accepted``);
- confirmation first -> the claim is trusted, then suspended by the revocation;
- revocation first -> an individual restore is refused;
- restore first -> the claim is restored, then suspended by the revocation.

**Linearization points** (all locks are transaction-scoped and released at commit/rollback):

- *Pause/resume*: the exclusive advisory lock on ``SWITCH_LOCK_KEY``, then the history row.
- *Start / confirmation*: the shared advisory lock on ``SWITCH_LOCK_KEY`` (then the switch is read),
  then ``FOR SHARE`` on the domain row and its link row; approval is re-read after the locks, so
  it's what was committed last. The commit of the claim is the linearization point.
- *Revoke / retire a domain; revoke or end a link*: ``FOR UPDATE`` on the domain row (and the link
  row for link decisions), then the suspension in the same transaction.
- *Individual restore*: ``FOR SHARE`` on the approved domain and link rows, then the membership.

**Lock order** (never reversed, so these operations can't deadlock with each other): switch lock
→ domain row → link row → membership row → verification records. Every coordinated transaction
sets ``lock_timeout`` so a stuck lock fails fast (``busy_try_again``) instead of hanging.
"""

from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.domains import EmailDomain, EmailDomainInstitution

# Any fixed 64-bit value no other advisory lock in the application uses.
SWITCH_LOCK_KEY = 4_120_013_017
LOCK_TIMEOUT = "5s"
_LOCK_NOT_AVAILABLE = "55P03"


class BusyError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "busy_try_again"
    message = "Another change to this verification is in progress. Please try again."


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


async def _execute(db: AsyncSession, statement) -> None:  # type: ignore[no-untyped-def]
    try:
        await db.execute(statement)
    except DBAPIError as exc:
        if _sqlstate(exc) == _LOCK_NOT_AVAILABLE:
            raise BusyError() from exc
        raise


async def bounded(db: AsyncSession) -> None:
    """Fail fast on a lock wait instead of holding a request open (bounded duration)."""
    await db.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))


async def switch_shared(db: AsyncSession) -> None:
    await bounded(db)
    await _execute(
        db, text("SELECT pg_advisory_xact_lock_shared(:key)").bindparams(key=SWITCH_LOCK_KEY)
    )


async def switch_exclusive(db: AsyncSession) -> None:
    await bounded(db)
    lock = text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=SWITCH_LOCK_KEY)
    await _execute(db, lock)


async def lock_domain(db: AsyncSession, domain_id: uuid.UUID, *, share: bool) -> None:
    await bounded(db)
    if share:  # stage D3: through a definer function (row locks need UPDATE privilege)
        await _execute(db, text("SELECT unibridge_hold_domain(:d)").bindparams(d=domain_id))
        return
    stmt = select(EmailDomain.id).where(EmailDomain.id == domain_id)
    await _execute(db, stmt.with_for_update())


async def lock_link(
    db: AsyncSession, domain_id: uuid.UUID, university_id: uuid.UUID, *, share: bool
) -> None:
    await bounded(db)
    if share:
        await _execute(
            db,
            text("SELECT unibridge_hold_link(:d, :u)").bindparams(d=domain_id, u=university_id),
        )
        return
    stmt = select(EmailDomainInstitution.domain_id).where(
        EmailDomainInstitution.domain_id == domain_id,
        EmailDomainInstitution.university_id == university_id,
    )
    await _execute(db, stmt.with_for_update())
