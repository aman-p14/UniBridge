"""Server-side sessions: creation, lookup, revocation and the auth cookies.

The browser holds an opaque random token in the HttpOnly ``ub_session`` cookie; the database
stores only its SHA-256 hash. A per-session CSRF token is exposed in the readable ``ub_csrf``
cookie and must be echoed in ``X-CSRF-Token`` on unsafe requests.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import generate_token, hash_token
from app.models.user import User, UserSession

LAST_SEEN_RESOLUTION = timedelta(minutes=5)


@dataclass(frozen=True)
class IssuedSession:
    session: UserSession
    token: str  # raw token: goes into the cookie, never stored


def utcnow() -> datetime:
    return datetime.now(UTC)


async def create_session(db: AsyncSession, user: User, user_agent: str | None) -> IssuedSession:
    settings = get_settings()
    token = generate_token()
    now = utcnow()
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        csrf_token=generate_token(24),
        user_agent=(user_agent or "")[:200] or None,
        last_seen_at=now,
        expires_at=now + timedelta(days=settings.session_absolute_days),
    )
    db.add(session)
    await db.flush()
    return IssuedSession(session=session, token=token)


async def find_valid_session(db: AsyncSession, token: str) -> tuple[UserSession, User] | None:
    """Return the live session and its user, or None if missing/revoked/expired/idle."""
    settings = get_settings()
    now = utcnow()
    row = (
        await db.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(UserSession.token_hash == hash_token(token))
        )
    ).first()
    if row is None:
        return None
    session, user = row
    idle_deadline = session.last_seen_at + timedelta(days=settings.session_idle_days)
    if session.revoked_at is not None or session.expires_at <= now or idle_deadline <= now:
        return None
    return session, user


def needs_touch(session: UserSession) -> bool:
    return utcnow() - session.last_seen_at >= LAST_SEEN_RESOLUTION


async def revoke_session(db: AsyncSession, session_id: uuid.UUID) -> None:
    await db.execute(
        update(UserSession)
        .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


async def revoke_all_sessions(
    db: AsyncSession, user_id: uuid.UUID, *, except_session_id: uuid.UUID | None = None
) -> None:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    if except_session_id is not None:
        stmt = stmt.where(UserSession.id != except_session_id)
    await db.execute(stmt)


def set_auth_cookies(response: Response, issued: IssuedSession) -> None:
    settings = get_settings()
    max_age = settings.session_absolute_days * 86400
    response.set_cookie(
        settings.session_cookie_name,
        issued.token,
        max_age=max_age,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",  # no Domain attribute: required for the __Host- cookie prefix
    )
    set_csrf_cookie(response, issued.session.csrf_token)


def set_csrf_cookie(response: Response, csrf_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf_token,
        max_age=settings.session_absolute_days * 86400,
        httponly=False,  # the frontend reads it and echoes it in X-CSRF-Token
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    for name in (settings.session_cookie_name, settings.csrf_cookie_name):
        response.delete_cookie(
            name,
            path="/",
            secure=settings.secure_cookies,
            samesite="lax",
        )
