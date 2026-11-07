"""Changing the sign-in email: request, confirmation link, uniqueness, alerts and audit."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import AuthTokenPurpose, NotificationType
from app.models.notification import Notification
from app.models.safety import AuditLog, SanctionedIdentifier
from app.models.user import AuthToken, User
from app.services.accounts import sanctioned_email_hmac
from tests.conftest import ClientFactory
from tests.factories import DEFAULT_PASSWORD, create_user
from tests.helpers_auth import (
    API,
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


async def _token_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    stmt = select(func.count()).select_from(AuthToken).where(AuthToken.user_id == user_id)
    return int(await db.scalar(stmt) or 0)


async def test_change_email_full_flow(
    make_client: ClientFactory, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, email="old.address@example.com", display_name="Mina Park")
    signed_in = await make_client(user)

    response = await signed_in.post(
        f"{API}/auth/change-email",
        json={"password": DEFAULT_PASSWORD, "new_email": " New.Address@Example.com "},
    )

    assert response.status_code == 202
    assert response.json() == {"status": "confirmation_sent"}
    confirm = await only_email(
        db, to_email="new.address@example.com", category="auth.email_change_confirm"
    )
    assert confirm.user_id == user.id
    assert "http://localhost:3000/confirm-email-change#token=" in confirm.text
    assert "Mina" not in confirm.text  # the new inbox isn't proven yet
    notice = await only_email(
        db, to_email="old.address@example.com", category="auth.email_change_notice"
    )
    assert "new.address@example.com" not in notice.text  # masked
    assert "@example.com" in notice.text
    assert (await _fresh_user(db, user.id)).email == "old.address@example.com"

    confirmed = await client.post(f"{API}/auth/confirm-email-change", json={"token": confirm.token})

    assert confirmed.status_code == 204
    refreshed = await _fresh_user(db, user.id)
    assert refreshed.email == "new.address@example.com"
    assert refreshed.email_canonical == "new.address@example.com"
    alerts = (
        (await db.execute(select(Notification).where(Notification.user_id == user.id)))
        .scalars()
        .all()
    )
    assert [(a.type, a.data) for a in alerts] == [
        (NotificationType.SECURITY_ALERT, {"event": "email_changed"})
    ]
    for address in ("new.address@example.com", "old.address@example.com"):
        alert_email = await only_email(db, to_email=address, category="notification.security_alert")
        assert "sign-in email was changed" in alert_email.text
        assert "new.address@example.com" not in alert_email.text
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "auth.email_changed"))
    ).scalar_one()
    assert audit.actor_id == audit.target_id == user.id
    assert "example.com" not in str(audit.details)

    reuse = await client.post(f"{API}/auth/confirm-email-change", json={"token": confirm.token})
    assert reuse.status_code == 400 and error_code(reuse) == "invalid_token"
    await api_login(client, "old.address@example.com", DEFAULT_PASSWORD, expect=401)
    await api_login(client, "new.address@example.com", DEFAULT_PASSWORD)


async def test_change_email_wrong_password(make_client: ClientFactory, db: AsyncSession) -> None:
    user = await create_user(db)
    signed_in = await make_client(user)

    response = await signed_in.post(
        f"{API}/auth/change-email",
        json={"password": "definitely-wrong", "new_email": "elsewhere@example.com"},
    )

    assert response.status_code == 401
    assert error_code(response) == "invalid_credentials"
    assert not await outbox(db, to_email="elsewhere@example.com")
    assert await _token_count(db, user.id) == 0


async def test_change_email_to_unavailable_address_is_silent(
    make_client: ClientFactory, db: AsyncSession
) -> None:
    user = await create_user(db)
    await create_user(db, email="someone.else@gmail.com")
    db.add(
        SanctionedIdentifier(
            kind="email_canonical",
            identifier_hmac=sanctioned_email_hmac("evader@example.com"),
            reason_code="deleted_while_sanctioned",
            expires_at=datetime.now(UTC) + timedelta(days=10),
        )
    )
    signed_in = await make_client(user)

    for address in ("someone.else@gmail.com", "SomeoneElse+x@gmail.com", "evader@example.com"):
        response = await signed_in.post(
            f"{API}/auth/change-email", json={"password": DEFAULT_PASSWORD, "new_email": address}
        )
        assert response.status_code == 202
        assert response.json() == {"status": "confirmation_sent"}

    assert not await outbox(db, category="auth.email_change_confirm")
    assert not await outbox(db, category="auth.email_change_notice")
    assert await _token_count(db, user.id) == 0


async def test_change_email_validation(make_client: ClientFactory, db: AsyncSession) -> None:
    user = await create_user(db, email="same@example.com")
    signed_in = await make_client(user)

    same = await signed_in.post(
        f"{API}/auth/change-email",
        json={"password": DEFAULT_PASSWORD, "new_email": "SAME@example.com"},
    )
    invalid = await signed_in.post(
        f"{API}/auth/change-email", json={"password": DEFAULT_PASSWORD, "new_email": "nope"}
    )

    assert same.status_code == 400 and error_code(same) == "bad_request"
    assert invalid.status_code == 422


async def test_tagged_variant_of_own_mailbox_is_allowed(
    make_client: ClientFactory, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, email="me@example.com")
    signed_in = await make_client(user)

    await signed_in.post(
        f"{API}/auth/change-email",
        json={"password": DEFAULT_PASSWORD, "new_email": "me+uni@example.com"},
    )
    confirm = await only_email(
        db, to_email="me+uni@example.com", category="auth.email_change_confirm"
    )
    response = await client.post(f"{API}/auth/confirm-email-change", json={"token": confirm.token})

    assert response.status_code == 204
    refreshed = await _fresh_user(db, user.id)
    assert (refreshed.email, refreshed.email_canonical) == ("me+uni@example.com", "me@example.com")


async def test_newer_request_supersedes_older_link(
    make_client: ClientFactory, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    signed_in = await make_client(user)
    for address in ("first.choice@example.com", "second.choice@example.com"):
        await signed_in.post(
            f"{API}/auth/change-email", json={"password": DEFAULT_PASSWORD, "new_email": address}
        )
    first = await only_email(
        db, to_email="first.choice@example.com", category="auth.email_change_confirm"
    )

    response = await client.post(f"{API}/auth/confirm-email-change", json={"token": first.token})

    assert response.status_code == 400 and error_code(response) == "invalid_token"


async def test_confirm_fails_if_address_was_taken_meanwhile(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, email="keeper@example.com")
    token = await make_token(
        db, user, AuthTokenPurpose.EMAIL_CHANGE, new_email="contested@example.com"
    )
    await create_user(db, email="contested@example.com")
    await db.commit()

    response = await client.post(f"{API}/auth/confirm-email-change", json={"token": token})

    assert response.status_code == 409
    assert error_code(response) == "email_taken"
    assert (await _fresh_user(db, user.id)).email == "keeper@example.com"


async def test_confirm_email_change_invalidates_links_sent_to_old_address(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, verified=False)
    reset = await make_token(db, user, AuthTokenPurpose.PASSWORD_RESET)
    verify = await make_token(db, user, AuthTokenPurpose.EMAIL_VERIFICATION)
    change = await make_token(
        db, user, AuthTokenPurpose.EMAIL_CHANGE, new_email="moved@example.com"
    )
    await db.commit()

    response = await client.post(f"{API}/auth/confirm-email-change", json={"token": change})

    assert response.status_code == 204
    assert (await token_row(db, reset)).used_at is not None
    assert (await token_row(db, verify)).used_at is not None
    assert (await _fresh_user(db, user.id)).email_verified_at is not None


async def test_confirm_email_change_rejects_bad_tokens(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    expired = await make_token(
        db,
        user,
        AuthTokenPurpose.EMAIL_CHANGE,
        new_email="late@example.com",
        expires_in=timedelta(minutes=-1),
    )
    reset = await make_token(db, user, AuthTokenPurpose.PASSWORD_RESET)
    await db.commit()

    for token in ("garbage", expired, reset):
        response = await client.post(f"{API}/auth/confirm-email-change", json={"token": token})
        assert response.status_code == 400
        assert error_code(response) == "invalid_token"


async def test_change_email_requires_auth(client: httpx.AsyncClient) -> None:
    response = await client.post(
        f"{API}/auth/change-email",
        json={"password": DEFAULT_PASSWORD, "new_email": "x@example.com"},
    )
    assert response.status_code == 401
