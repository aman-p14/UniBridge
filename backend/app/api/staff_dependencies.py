"""Authentication for the staff service (security plan, stage C).

A staff request is authenticated by its **staff session cookie** alone, never the public session,
a header or a path. ``unibridge_staff_begin`` checks the session in the database (live,
passkey-opened, active grant, active account, passkey not revoked) and establishes that staff
member as the actor for this request's transaction; the database's trust rules then use it.
Unsafe methods also need the staff CSRF token (header), matched against the session's hash.

The staff app plugs this into the existing admin routes by overriding ``get_auth_context``, so
``ModeratorUser``, ``AdminUser`` and ``StepUpAdmin`` mean: a staff session of that role, and
(step-up) a passkey check within the last five minutes.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api.dependencies import AuthContext, DbSession
from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, NotAuthenticatedError
from app.models.user import User
from app.services import staff_auth
from app.services.staff_context import StaffSessionProof, current_staff_session

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass
class StaffSessionView:
    """What admin routes read from ``ctx.session``: the step-up time, only while fresh."""

    reauthenticated_at: datetime | None


@dataclass
class StaffRequest:
    user: User
    token: str
    step_up: bool


async def get_staff_request(request: Request, db: DbSession) -> StaffRequest:
    settings = get_settings()
    token = request.cookies.get(settings.staff_session_cookie_name)
    if not token:
        raise NotAuthenticatedError(
            "Sign in with your staff passkey.", code="staff_sign_in_required"
        )
    await staff_auth.as_staff_role(db)
    try:
        async with db.begin_nested():
            row = (
                await db.execute(
                    text("SELECT user_id, role, step_up, csrf_hash FROM unibridge_staff_begin(:h)"),
                    {"h": staff_auth.sha256_hex(token)},
                )
            ).one()
    except DBAPIError:
        raise NotAuthenticatedError(
            "Your staff session has ended. Sign in again.", code="staff_sign_in_required"
        ) from None
    if request.method in UNSAFE_METHODS:
        header = request.headers.get(settings.staff_csrf_header_name) or ""
        if not row.csrf_hash or not hmac.compare_digest(
            staff_auth.sha256_hex(header), row.csrf_hash
        ):
            raise ForbiddenError("Refresh the page and try again.", code="csrf_failed")
    user = await db.get(User, row.user_id)
    if user is None:
        raise NotAuthenticatedError(code="staff_sign_in_required")
    # Later staff operations in this request re-establish the same actor from this proof.
    current_staff_session.set(StaffSessionProof(user.id, token))
    return StaffRequest(user=user, token=token, step_up=bool(row.step_up))


StaffRequestDep = Annotated[StaffRequest, Depends(get_staff_request)]


async def get_staff_auth_context(staff: StaffRequestDep) -> AuthContext:
    """``AuthContext`` for the admin routes, from a staff session."""
    view = StaffSessionView(reauthenticated_at=datetime.now(UTC) if staff.step_up else None)
    return AuthContext(user=staff.user, session=view)  # type: ignore[arg-type]
