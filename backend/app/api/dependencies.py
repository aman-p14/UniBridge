"""Shared FastAPI dependencies: DB session, authentication (+CSRF), role and state guards.

Use the ``Annotated`` aliases in route signatures::

    async def handler(db: DbSession, user: VerifiedUser) -> ...

Guards:
* ``CurrentUser``   signed in (CSRF enforced automatically on unsafe methods)
* ``VerifiedUser``  signed in + account email verified + not restricted. Required for social
                    write actions AND for every endpoint that returns other people's data.
* ``ModeratorUser`` moderator or admin
* ``AdminUser``     admin only
* ``OptionalUser``  user if signed in, else None (public GET endpoints that personalize)
* ``require_recent_reauth(ctx)`` for sensitive admin actions (role changes, email reveal)
* ``StepUpAdmin``   admin who completed a step-up challenge recently (D4-3): high-impact trust
                    decisions on email domains and verifications
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import UserRole, UserStatus
from app.core.exceptions import AppError, ForbiddenError, NotAuthenticatedError
from app.core.security import constant_time_equals
from app.db.session import get_db
from app.models.user import User, UserActivityDay, UserSession
from app.services.sessions import find_valid_session, needs_touch

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

DbSession = Annotated[AsyncSession, Depends(get_db)]


class AccountSuspendedError(ForbiddenError):
    """Only ever raised for the account's own session or after its password matched, so the
    end date and the support address (the path to ask for a review) are safe to include."""

    code = "account_suspended"
    message = "This account is suspended. Contact support if you think this is a mistake."

    def __init__(self, until: datetime | None = None) -> None:
        super().__init__(
            details={
                "until": until.isoformat() if until else None,
                "support_email": get_settings().support_email,
            }
        )


class ReauthRequiredError(ForbiddenError):
    code = "reauth_required"
    message = "Please confirm your password to continue."


@dataclass
class AuthContext:
    user: User
    session: UserSession


async def _resolve(request: Request, db: AsyncSession) -> AuthContext | None:
    token = request.cookies.get(get_settings().session_cookie_name)
    if not token:
        return None
    found = await find_valid_session(db, token)
    if found is None:
        return None
    session, user = found
    now = datetime.now(UTC)
    effective = user.effective_status(now)
    if effective is UserStatus.SUSPENDED:
        raise AccountSuspendedError(user.status_until)
    if user.status is not UserStatus.ACTIVE and effective is UserStatus.ACTIVE:
        # A timed restriction/suspension elapsed: normalize lazily.
        user.status = UserStatus.ACTIVE
        user.status_until = None
        await db.commit()
    return AuthContext(user=user, session=session)


async def _touch(db: AsyncSession, ctx: AuthContext) -> None:
    """Record session activity and the (privacy-light) daily activity row; commits early."""
    now = datetime.now(UTC)
    changed = False
    if needs_touch(ctx.session):
        ctx.session.last_seen_at = now
        changed = True
    if ctx.user.last_active_date != now.date():
        await db.execute(
            insert(UserActivityDay)
            .values(user_id=ctx.user.id, day=now.date())
            .on_conflict_do_nothing()
        )
        ctx.user.last_active_date = now.date()
        changed = True
    if changed:
        await db.commit()


async def get_auth_context(request: Request, db: DbSession) -> AuthContext:
    ctx = await _resolve(request, db)
    if ctx is None:
        raise NotAuthenticatedError()
    if request.method not in SAFE_METHODS:
        # Compared with the server-side session value (never cookie-vs-header), constant time.
        header = request.headers.get(get_settings().csrf_header_name)
        if not constant_time_equals(header, ctx.session.csrf_token):
            raise ForbiddenError(
                "Your session security token is missing or invalid. Refresh and try again.",
                code="csrf_failed",
            )
    await _touch(db, ctx)
    request.state.user_id = str(ctx.user.id)
    return ctx


async def get_current_user(ctx: Annotated[AuthContext, Depends(get_auth_context)]) -> User:
    return ctx.user


async def get_optional_user(request: Request, db: DbSession) -> User | None:
    """For public GET endpoints that personalize responses. Never raises for auth problems."""
    try:
        ctx = await _resolve(request, db)
    except AppError:
        return None
    if ctx is None:
        return None
    await _touch(db, ctx)
    request.state.user_id = str(ctx.user.id)
    return ctx.user


async def require_verified_active(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not user.is_email_verified:
        raise ForbiddenError(
            "Please verify your email address to do this.", code="email_not_verified"
        )
    if user.effective_status(datetime.now(UTC)) is UserStatus.RESTRICTED:
        raise ForbiddenError(
            "Your account is currently restricted from posting, messaging and browsing members.",
            code="account_restricted",
        )
    return user


def _require_active_staff(user: User) -> None:
    """Staff powers need a verified email and an unrestricted account (a restricted or
    suspended moderator can't moderate; suspension already ends every session)."""
    if not user.is_email_verified or user.effective_status(datetime.now(UTC)) is not (
        UserStatus.ACTIVE
    ):
        raise ForbiddenError()


async def require_moderator(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role not in (UserRole.MODERATOR, UserRole.ADMIN):
        raise ForbiddenError()
    _require_active_staff(user)
    return user


async def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role is not UserRole.ADMIN:
        raise ForbiddenError()
    _require_active_staff(user)
    return user


def require_recent_reauth(ctx: AuthContext) -> None:
    """Raise unless this session completed a step-up challenge within REAUTH_WINDOW_MINUTES.

    Method-neutral (D4-3): any step-up method marks the session ``reauthenticated_at``. Today the
    only method is the password (``POST /auth/reauth``), and every account has one. An external
    sign-in provider must add its own step-up method (provider re-prompt or an emailed one-time
    code) that sets the same marker before its accounts can pass this check."""
    window = timedelta(minutes=get_settings().reauth_window_minutes)
    confirmed = ctx.session.reauthenticated_at
    if confirmed is None or datetime.now(UTC) - confirmed > window:
        raise ReauthRequiredError()


async def require_admin_step_up(
    user: Annotated[User, Depends(require_admin)],
    ctx: Annotated[AuthContext, Depends(get_auth_context)],
) -> User:
    """Admin first (a non-admin gets 403 without learning anything), then the step-up check."""
    require_recent_reauth(ctx)
    return user


CurrentAuth = Annotated[AuthContext, Depends(get_auth_context)]
CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]
VerifiedUser = Annotated[User, Depends(require_verified_active)]
ModeratorUser = Annotated[User, Depends(require_moderator)]
AdminUser = Annotated[User, Depends(require_admin)]
StepUpAdmin = Annotated[User, Depends(require_admin_step_up)]
