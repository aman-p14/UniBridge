"""Staff sessions and passkeys for tests (security plan, stage C). Fictional data only.

``open_staff_session`` gives a test client a staff session the way a passkey sign-in leaves one
(a software passkey enrolled for the user, the session bound to it), without a fresh step-up.
``step_up`` then performs the *real* passkey step-up through the staff API. The full sign-in and
enrollment ceremonies are exercised by ``tests/test_staff_auth.py``.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.user import User
from tests.webauthn_soft import SoftAuthenticator

STAFF = "/api/v1/staff"
AUTHENTICATORS: dict[uuid.UUID, SoftAuthenticator] = {}


def authenticator_for(user: User) -> SoftAuthenticator:
    return AUTHENTICATORS.setdefault(user.id, SoftAuthenticator())


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


async def _as_owner(db: AsyncSession) -> str:
    previous = await db.scalar(text("SELECT current_user"))
    await db.flush()
    await db.execute(text("SET LOCAL ROLE unibridge_owner"))
    return str(previous)


async def enroll_soft_passkey(db: AsyncSession, user: User) -> tuple[SoftAuthenticator, uuid.UUID]:
    """Store the user's software passkey (as a completed enrollment would)."""
    authenticator = authenticator_for(user)
    previous = await _as_owner(db)
    existing = await db.scalar(
        text("SELECT id FROM staff_credentials WHERE credential_id = :c"),
        {"c": authenticator.credential_id},
    )
    if existing is None:
        existing = uuid.uuid4()
        await db.execute(
            text(
                "INSERT INTO staff_credentials (id, user_id, credential_id, public_key, "
                "sign_count, label) VALUES (:id, :u, :c, :pk, 0, 'Test passkey')"
            ),
            {
                "id": existing,
                "u": user.id,
                "c": authenticator.credential_id,
                "pk": authenticator.cose_public_key(),
            },
        )
    await db.execute(text(f'SET LOCAL ROLE "{previous}"'))
    return authenticator, existing


async def open_staff_session(
    db: AsyncSession, client: httpx.AsyncClient, user: User, *, stepped_up: bool = False
) -> str:
    """A staff session bound to the user's passkey; sets the staff cookies on ``client``."""
    settings = get_settings()
    _, credential = await enroll_soft_passkey(db, user)
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    previous = await _as_owner(db)
    await db.execute(
        text(
            "INSERT INTO staff_sessions (id, user_id, token_hash, csrf_hash, credential_id, "
            "expires_at, step_up_at) VALUES (gen_random_uuid(), :u, :t, :x, :c, :e, :s)"
        ),
        {
            "u": user.id,
            "t": _hash(token),
            "x": _hash(csrf),
            "c": credential,
            "e": datetime.now(UTC) + timedelta(hours=8),
            "s": datetime.now(UTC) if stepped_up else None,
        },
    )
    await db.execute(text(f'SET LOCAL ROLE "{previous}"'))
    await db.commit()
    client.cookies.set(settings.staff_session_cookie_name, token)
    client.cookies.set(settings.staff_csrf_cookie_name, csrf)
    client.headers[settings.staff_csrf_header_name] = csrf
    return token


async def step_up(client: httpx.AsyncClient, user: User) -> httpx.AsyncClient:
    """A real passkey step-up through the staff API."""
    options = await client.post(f"{STAFF}/step-up/options")
    assert options.status_code == 200, options.text
    body = options.json()
    assertion = authenticator_for(user).assert_(body["options"])
    verified = await client.post(
        f"{STAFF}/step-up/verify",
        json={"challenge_id": body["challenge_id"], "credential": assertion},
    )
    assert verified.status_code == 200, verified.text
    return client


async def finish_jobs(db: AsyncSession) -> None:
    """Wait for the background import jobs started by staff requests (D5); they share the test's
    connection, so hand it back as the public runtime role afterwards."""
    from app.services import directory_jobs

    await directory_jobs.wait_all()
    await db.execute(text("SET LOCAL ROLE unibridge_app"))
