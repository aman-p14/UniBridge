"""Helpers for auth/account tests: outbox inspection, emailed link tokens, API sign-in."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import AuthTokenPurpose
from app.core.security import generate_token, hash_token
from app.models.notification import EmailOutbox
from app.models.user import AuthToken, User, UserSession
from app.services.email import read_field

API = "/api/v1"
STRONG_PASSWORD = "Sturdy-Lantern-Orbit-42"
OTHER_STRONG_PASSWORD = "Quiet-Harbor-Maple-77"
_TOKEN_RE = re.compile(r"#token=([A-Za-z0-9_\-]+)")


@dataclass(frozen=True)
class SentEmail:
    to_email: str | None
    user_id: uuid.UUID | None
    category: str
    subject: str
    text: str
    dedupe_key: str | None

    @property
    def token(self) -> str:
        match = _TOKEN_RE.search(self.text)
        assert match, "email has no #token= link"
        return match.group(1)


async def outbox(
    db: AsyncSession, *, to_email: str | None = None, category: str | None = None
) -> list[SentEmail]:
    """Queued emails (decrypted), optionally filtered by address and/or category."""
    stmt = select(EmailOutbox).order_by(EmailOutbox.id).execution_options(populate_existing=True)
    if category is not None:
        stmt = stmt.where(EmailOutbox.category == category)
    rows = (await db.execute(stmt)).scalars().all()
    emails = [
        SentEmail(
            to_email=read_field(row, "to_email"),
            user_id=row.user_id,
            category=row.category,
            subject=read_field(row, "subject") or "",
            text=read_field(row, "body_text") or "",
            dedupe_key=row.dedupe_key,
        )
        for row in rows
    ]
    # Recipients are encrypted at rest (D4e), so filter after decrypting.
    return [e for e in emails if to_email is None or e.to_email == to_email]


async def only_email(db: AsyncSession, *, to_email: str, category: str) -> SentEmail:
    emails = await outbox(db, to_email=to_email, category=category)
    assert len(emails) == 1, f"expected one {category} email to {to_email}, got {len(emails)}"
    return emails[0]


async def make_token(
    db: AsyncSession,
    user: User,
    purpose: AuthTokenPurpose,
    *,
    expires_in: timedelta = timedelta(hours=1),
    new_email: str | None = None,
) -> str:
    """Insert a token directly (raw value returned) for arranging scenarios."""
    raw = generate_token()
    db.add(
        AuthToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw),
            new_email=new_email,
            expires_at=datetime.now(UTC) + expires_in,
        )
    )
    await db.flush()
    return raw


async def token_row(db: AsyncSession, raw: str) -> AuthToken:
    stmt = (
        select(AuthToken)
        .where(AuthToken.token_hash == hash_token(raw))
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one()


async def active_session_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        )
        or 0
    )


def use_csrf_cookie(client: httpx.AsyncClient) -> None:
    """Echo the CSRF cookie the server set into the header (what the frontend does)."""
    settings = get_settings()
    token = client.cookies.get(settings.csrf_cookie_name)
    assert token, "no CSRF cookie set"
    client.headers[settings.csrf_header_name] = token


async def api_login(
    client: httpx.AsyncClient, email: str, password: str, *, expect: int = 200
) -> httpx.Response:
    response = await client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert response.status_code == expect, response.text
    if response.status_code == 200:
        use_csrf_cookie(client)
    return response


def error_code(response: httpx.Response) -> str:
    return response.json()["error"]["code"]


def set_cookie_names(response: httpx.Response) -> set[str]:
    return {header.split("=", 1)[0].strip() for header in response.headers.get_list("set-cookie")}
