"""Running a staff operation under database authority (security plan, stage B).

``@staff_action()`` wraps every staff-facing service function. Before the function runs it:

1. switches the transaction to the ``unibridge_staff`` database role (``SET LOCAL ROLE``). The
   staff service's login *is* that role, so this is a no-op there; the public login isn't a
   member, so the database refuses (a staff route reached through the public service fails);
2. establishes the human actor with ``unibridge_staff_begin(token_hash)``, which validates a live
   staff session for a user with an active staff grant, and refuses unless that user is the
   ``actor`` the service was given. Trust triggers then check the recorded role and step-up.

Where the proof comes from:

* stage C: the staff service's authentication sets ``current_staff_session`` from the staff
  session cookie (after passkey sign-in), and only for that user;
* development and tests, until then: a short session opened by
  ``unibridge_staff_dev_session``, which the **database** refuses when it's marked deployed
  (``unibridge_deployment``), whatever the application's settings say.

After the function, pending writes are flushed (so they're made as staff) and the previous
role is restored, so in shared-login development and tests later work runs as before.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import inspect
import secrets
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, ParamSpec, TypeVar

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import UserRole
from app.core.exceptions import ForbiddenError
from app.models.user import User

STAFF_ROLE = "unibridge_staff"

P = ParamSpec("P")
R = TypeVar("R")


@dataclass(frozen=True)
class StaffSessionProof:
    """Set by the staff service's authentication (stage C); never from request input."""

    user_id: uuid.UUID
    token: str

    @property
    def token_hash(self) -> str:
        return hashlib.sha256(self.token.encode()).hexdigest()


current_staff_session: ContextVar[StaffSessionProof | None] = ContextVar(
    "current_staff_session", default=None
)


def _development_sessions_allowed() -> bool:
    # The database refuses these when deployed; this only keeps deployed processes from trying.
    return not get_settings().is_deployed


async def _proof_for(db: AsyncSession, actor: User) -> str:
    proof = current_staff_session.get()
    if proof is not None and proof.user_id == actor.id:
        return proof.token_hash
    if not _development_sessions_allowed():
        raise ForbiddenError("A staff session is required.", code="staff_session_required")
    token_hash = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    await db.execute(
        text("SELECT unibridge_staff_dev_session(:user, :hash)"),
        {"user": actor.id, "hash": token_hash},
    )
    return token_hash


async def begin(db: AsyncSession, actor: User) -> str | None:
    """Switch to the staff role and establish ``actor`` as the acting staff member. Returns the
    role to restore afterwards (None if nothing changed)."""
    if actor.role not in (UserRole.ADMIN, UserRole.MODERATOR):
        raise ForbiddenError("Only UniBridge staff can do this.")
    previous = await db.scalar(text("SELECT current_user"))
    switched = previous != STAFF_ROLE
    if not switched:
        current = await db.scalar(text("SELECT user_id FROM unibridge_staff_actor()"))
        if current == actor.id:
            return None  # nested staff call: this actor is already established
    else:
        await db.execute(text(f"SET LOCAL ROLE {STAFF_ROLE}"))
    token_hash = await _proof_for(db, actor)
    row = (
        await db.execute(
            text("SELECT user_id, role, step_up FROM unibridge_staff_begin(:hash)"),
            {"hash": token_hash},
        )
    ).one()
    if row.user_id != actor.id:
        raise ForbiddenError("The staff session belongs to someone else.")
    return previous if switched else None


async def restore(db: AsyncSession, previous: str | None, *, flush: bool = True) -> None:
    if previous is None:
        return
    if flush:
        await db.flush()  # what the operation wrote is written as staff
        await db.execute(text(f'SET LOCAL ROLE "{previous}"'))
        return
    # The operation failed. If its transaction or savepoint is failing too, rolling it back
    # restores the role; never let this mask the original error.
    with contextlib.suppress(Exception):
        await db.execute(text(f'SET LOCAL ROLE "{previous}"'))


async def seed(db: AsyncSession) -> None:
    """Demo fixtures only: the database refuses this when deployed."""
    await db.execute(text("SELECT unibridge_seed_begin()"))


def staff_action(
    actor: str = "actor",
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Run the wrapped service function as the authenticated staff member named by the
    ``actor`` parameter. A None actor (an import or system step) runs unchanged."""

    def decorate(function: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
        signature = inspect.signature(function)

        @functools.wraps(function)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            bound = signature.bind(*args, **kwargs)
            db: Any = bound.arguments.get("db")
            person = bound.arguments.get(actor)
            if not isinstance(db, AsyncSession) or not isinstance(person, User):
                return await function(*args, **kwargs)
            previous = await begin(db, person)
            try:
                result = await function(*args, **kwargs)
            except BaseException:
                await restore(db, previous, flush=False)
                raise
            await restore(db, previous)
            return result

        return wrapper

    return decorate
