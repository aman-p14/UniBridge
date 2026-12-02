"""The school-email verification switch (D4c-2).

* **Effective state** = paused if ``VERIFICATION_FORCE_PAUSED`` is set (an environment override can
  only force verification *off*), otherwise the newest ``verification_control_events`` row (none
  means on).
* **Fails closed:** if the state can't be read, verification is treated as paused. The read runs
  in a savepoint so a failure doesn't poison the caller's transaction.
* **Scope:** new code requests and confirmations of pending codes, at every entry point
  (``services.verification``). Administrative revocation, review, suspension, restore and clear
  are never affected, and existing trusted claims are never cleared or revoked by the switch.
* **Changes:** administrators only, with recent step-up (enforced at the route), a reason, and an
  audit entry; the event row records actor, role, time and request id.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import UserRole
from app.core.exceptions import AppError, BadRequestError, ForbiddenError
from app.core.logging import get_request_id
from app.models.user import User
from app.models.verification_controls import VerificationControlEvent
from app.services import coordination
from app.services.audit import record_audit
from app.services.staff_context import staff_action

logger = logging.getLogger(__name__)


class VerificationPausedError(AppError):
    """409, not 5xx: members see this message as is (a 5xx reads as "something broke")."""

    status_code = status.HTTP_409_CONFLICT
    code = "verification_paused"
    message = (
        "Verifying school emails is paused for now. Your existing verification isn't affected. "
        "Please try again later."
    )


@dataclass(frozen=True)
class SwitchState:
    paused: bool
    forced: bool  # the environment override is on
    reason: str | None
    changed_at: datetime | None
    changed_by_role: str | None
    request_id: str | None


async def _latest(db: AsyncSession) -> VerificationControlEvent | None:
    return await db.scalar(
        select(VerificationControlEvent)
        .order_by(VerificationControlEvent.created_at.desc(), VerificationControlEvent.id.desc())
        .limit(1)
    )


async def current_state(db: AsyncSession) -> SwitchState:
    """For the administrators' screen. Raises if the history can't be read."""
    forced = get_settings().verification_force_paused
    latest = await _latest(db)
    return SwitchState(
        paused=forced or (latest is not None and latest.paused),
        forced=forced,
        reason=latest.reason if latest else None,
        changed_at=latest.created_at if latest else None,
        changed_by_role=latest.actor_role if latest else None,
        request_id=latest.request_id if latest else None,
    )


async def is_paused(db: AsyncSession) -> bool:
    """Whether new verifications are stopped. Fails closed: an unreadable state counts as paused."""
    if get_settings().verification_force_paused:
        return True
    try:
        async with db.begin_nested():
            latest = await _latest(db)
    except Exception:
        logger.exception("verification_switch_unreadable", extra={"request_id": get_request_id()})
        return True
    return latest is not None and latest.paused


async def assert_open(db: AsyncSession, *, coordinate: bool = False) -> None:
    """``coordinate`` (D4d-8): hold the shared switch lock for the rest of the transaction, so a
    pause can't commit between this check and the caller's commit (and one already committed is
    seen here)."""
    if coordinate:
        await coordination.switch_shared(db)
    if await is_paused(db):
        raise VerificationPausedError()


@staff_action()
async def set_paused(db: AsyncSession, actor: User, *, paused: bool, reason: str) -> SwitchState:
    """Record a change of the switch. The route enforces administrator + recent step-up; this
    re-checks the role so no other caller can change it."""
    if actor.role is not UserRole.ADMIN:
        raise ForbiddenError("Only UniBridge administrators can change verification.")
    # D4d-8: waits for confirmations in progress; later ones see this change once committed.
    await coordination.switch_exclusive(db)
    text = reason.strip()
    if len(text) < 3:
        raise BadRequestError("Give a reason.", code="reason_required")
    db.add(
        VerificationControlEvent(
            paused=paused,
            reason=text[:1000],
            actor_id=actor.id,
            actor_role=actor.role.value,
            request_id=get_request_id(),
        )
    )
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="verification.paused" if paused else "verification.resumed",
        target_type="verification_switch",
        details={"reason": text[:1000]},
    )
    return await current_state(db)
