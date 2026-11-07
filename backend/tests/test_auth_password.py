"""Forgot/reset password and change password."""

from __future__ import annotations

import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import AuthTokenPurpose, NotificationType
from app.models.notification import Notification
from app.models.safety import AuditLog
from app.models.user import User
from tests.conftest import ClientFactory
from tests.factories import DEFAULT_PASSWORD, create_user
from tests.helpers_auth import (
    API,
    OTHER_STRONG_PASSWORD,
    STRONG_PASSWORD,
    active_session_count,
    api_login,
    error_code,
    make_token,
    only_email,
    outbox,
    token_row,
)


async def _fresh_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    stmt = select(User).where(User.id == user_id).execution_options(populate_existing=True)
    return (await db.execute(stmt)).scalar_one()


async def _notifications(db: AsyncSession, user_id: uuid.UUID) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    return list((await db.execute(stmt)).scalars())


async def _audit_actions(db: AsyncSession, user_id: uuid.UUID) -> list[str]:
    stmt = select(AuditLog.action).where(AuditLog.target_id == user_id)
    return list((await db.execute(stmt)).scalars())


async def test_forgot_password_never_reveals_accounts(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, email="known@example.com", display_name="Known Person")
    await db.commit()

    known = await client.post(f"{API}/auth/forgot-password", json={"email": "Known@Example.com"})
    unknown = await client.post(f"{API}/auth/forgot-password", json={"email": "ghost@example.com"})

    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json() == {"status": "reset_requested"}
    email = await only_email(db, to_email=user.email, category="auth.password_reset")
    assert email.user_id == user.id
    assert "http://localhost:3000/reset-password#token=" in email.text
    assert "Hi Known Person" in email.text  # verified inbox: personal greeting
    assert (await token_row(db, email.token)).purpose is AuthTokenPurpose.PASSWORD_RESET
    assert not await outbox(db, to_email="ghost@example.com")


async def test_forgot_password_is_rate_limited_per_address(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    await db.commit()
    for _ in range(3):
        response = await client.post(f"{API}/auth/forgot-password", json={"email": user.email})
        assert response.status_code == 202

    blocked = await client.post(f"{API}/auth/forgot-password", json={"email": user.email})

    assert blocked.status_code == 429
    assert len(await outbox(db, to_email=user.email, category="auth.password_reset")) == 3


async def test_reset_password_flow(
    client: httpx.AsyncClient, make_client: ClientFactory, db: AsyncSession
) -> None:
    user = await create_user(db, verified=False)
    laptop = await make_client(user)
    phone = await make_client(user)
    other_link = await make_token(db, user, AuthTokenPurpose.PASSWORD_RESET)
    await db.commit()
    await client.post(f"{API}/auth/forgot-password", json={"email": user.email})
    email = await only_email(db, to_email=user.email, category="auth.password_reset")
    assert "Hi there" in email.text  # unverified inbox: generic greeting

    response = await client.post(
        f"{API}/auth/reset-password", json={"token": email.token, "password": STRONG_PASSWORD}
    )

    assert response.status_code == 204
    # Every session is revoked, including those on other devices.
    assert await active_session_count(db, user.id) == 0
    assert (await laptop.get(f"{API}/auth/me")).status_code == 401
    assert (await phone.get(f"{API}/auth/me")).status_code == 401
    refreshed = await _fresh_user(db, user.id)
    assert refreshed.email_verified_at is not None  # the link proved the inbox
    assert (await token_row(db, other_link)).used_at is not None  # other links invalidated
    reuse = await client.post(
        f"{API}/auth/reset-password", json={"token": email.token, "password": OTHER_STRONG_PASSWORD}
    )
    assert reuse.status_code == 400 and error_code(reuse) == "invalid_token"

    (alert,) = await _notifications(db, user.id)
    assert alert.type is NotificationType.SECURITY_ALERT
    assert alert.data == {"event": "password_reset"}
    security_email = await only_email(
        db, to_email=user.email, category="notification.security_alert"
    )
    assert "password was reset" in security_email.text
    assert await _audit_actions(db, user.id) == ["auth.password_reset"]

    await api_login(client, user.email, DEFAULT_PASSWORD, expect=401)
    await api_login(client, user.email, STRONG_PASSWORD)


async def test_rejected_new_password_does_not_spend_the_link(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, email="sebastian.k@example.com")
    token = await make_token(db, user, AuthTokenPurpose.PASSWORD_RESET)
    await db.commit()

    common = await client.post(
        f"{API}/auth/reset-password", json={"token": token, "password": "password1234"}
    )
    local_part = await client.post(
        f"{API}/auth/reset-password", json={"token": token, "password": "Sebastian.K-2026"}
    )

    for response in (common, local_part):
        assert response.status_code == 422
        assert error_code(response) == "validation_error"
        (detail,) = response.json()["error"]["details"]
        assert detail["field"] == "body.password"
        assert detail["type"] == "password_policy"
    assert (await token_row(db, token)).used_at is None
    ok = await client.post(
        f"{API}/auth/reset-password", json={"token": token, "password": STRONG_PASSWORD}
    )
    assert ok.status_code == 204


async def test_reset_password_rejects_bad_tokens(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    expired = await make_token(
        db, user, AuthTokenPurpose.PASSWORD_RESET, expires_in=timedelta(seconds=-5)
    )
    verification = await make_token(db, user, AuthTokenPurpose.EMAIL_VERIFICATION)
    await db.commit()

    for token in ("nope", expired, verification):
        response = await client.post(
            f"{API}/auth/reset-password", json={"token": token, "password": STRONG_PASSWORD}
        )
        assert response.status_code == 400
        assert error_code(response) == "invalid_token"
    await api_login(client, user.email, DEFAULT_PASSWORD)


# --- Change password -------------------------------------------------------------------------


async def test_change_password(
    make_client: ClientFactory, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    current = await make_client(user)
    other_device = await make_client(user)
    pending_reset = await make_token(db, user, AuthTokenPurpose.PASSWORD_RESET)
    await db.commit()

    response = await current.post(
        f"{API}/auth/change-password",
        json={"current_password": DEFAULT_PASSWORD, "new_password": STRONG_PASSWORD},
    )

    assert response.status_code == 204
    assert (await current.get(f"{API}/auth/me")).status_code == 200  # this session survives
    assert (await other_device.get(f"{API}/auth/me")).status_code == 401
    assert await active_session_count(db, user.id) == 1
    assert (await token_row(db, pending_reset)).used_at is not None
    (alert,) = await _notifications(db, user.id)
    assert alert.data == {"event": "password_changed"}
    await only_email(db, to_email=user.email, category="notification.security_alert")
    assert await _audit_actions(db, user.id) == ["auth.password_changed"]
    await api_login(client, user.email, STRONG_PASSWORD)


async def test_change_password_errors(make_client: ClientFactory, db: AsyncSession) -> None:
    user = await create_user(db, email="marguerite@example.com")
    signed_in = await make_client(user)
    url = f"{API}/auth/change-password"

    wrong = await signed_in.post(
        url, json={"current_password": "not-it-at-all", "new_password": STRONG_PASSWORD}
    )
    weak = await signed_in.post(
        url, json={"current_password": DEFAULT_PASSWORD, "new_password": "aaaaaaaaaaaa"}
    )
    local_part = await signed_in.post(
        url, json={"current_password": DEFAULT_PASSWORD, "new_password": "Marguerite-1999"}
    )
    same = await signed_in.post(
        url, json={"current_password": DEFAULT_PASSWORD, "new_password": DEFAULT_PASSWORD}
    )

    assert wrong.status_code == 401 and error_code(wrong) == "invalid_credentials"
    for response in (weak, local_part, same):
        assert response.status_code == 422
        assert response.json()["error"]["details"][0]["field"] == "body.new_password"
    assert not await _notifications(db, user.id)
    assert (await signed_in.get(f"{API}/auth/me")).status_code == 200


async def test_change_password_requires_auth(client: httpx.AsyncClient) -> None:
    response = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": DEFAULT_PASSWORD, "new_password": STRONG_PASSWORD},
    )
    assert response.status_code == 401
