"""Registration (no enumeration), email verification and resending verification links."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import AuthTokenPurpose, UserStatus
from app.core.security import hash_token
from app.models.profile import StudentProfile
from app.models.safety import SanctionedIdentifier
from app.models.user import AuthToken, User, UserPreferences
from app.services.accounts import sanctioned_email_hmac
from tests.conftest import ClientFactory
from tests.factories import create_user, set_status
from tests.helpers_auth import (
    API,
    STRONG_PASSWORD,
    error_code,
    make_token,
    only_email,
    outbox,
    set_cookie_names,
    token_row,
)


def _body(email: str, **overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "email": email,
        "password": STRONG_PASSWORD,
        "display_name": "Priya Raman",
        "age_confirmed": True,
        "terms_accepted": True,
    }
    body.update(overrides)
    return body


async def _user_by_email(db: AsyncSession, email: str) -> User | None:
    stmt = select(User).where(User.email == email).execution_options(populate_existing=True)
    return (await db.execute(stmt)).scalar_one_or_none()


async def test_register_new_address_creates_unverified_account(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    response = await client.post(f"{API}/auth/register", json=_body("  New.Student@Example.com "))

    assert response.status_code == 202
    assert response.json() == {"status": "verification_sent"}
    assert not set_cookie_names(response)  # no session is issued
    user = await _user_by_email(db, "new.student@example.com")
    assert user is not None
    assert user.email_verified_at is None
    assert user.age_confirmed_at is not None and user.terms_accepted_at is not None
    profile = await db.get(StudentProfile, user.id)
    assert profile is not None and profile.display_name == "Priya Raman"
    assert await db.get(UserPreferences, user.id) is not None

    email = await only_email(db, to_email=user.email, category="auth.verify_email")
    assert email.user_id == user.id
    assert email.subject == "Confirm your UniBridge email"
    assert "http://localhost:3000/verify-email#token=" in email.text
    assert "Priya" not in email.text  # unproven inbox: generic greeting only
    token = await token_row(db, email.token)
    assert token.purpose is AuthTokenPurpose.EMAIL_VERIFICATION
    assert token.token_hash == hash_token(email.token) != email.token
    assert token.used_at is None


async def test_register_existing_address_is_indistinguishable(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    existing = await create_user(db, email="taken@example.com", display_name="Original Owner")
    await db.commit()

    fresh = await client.post(f"{API}/auth/register", json=_body("fresh@example.com"))
    taken = await client.post(
        f"{API}/auth/register", json=_body("Taken@Example.com", display_name="Mallory Visit")
    )

    assert fresh.status_code == taken.status_code == 202
    assert fresh.json() == taken.json() == {"status": "verification_sent"}
    assert set_cookie_names(fresh) == set_cookie_names(taken) == set()
    count = await db.scalar(
        select(func.count()).select_from(User).where(User.email == "taken@example.com")
    )
    assert count == 1
    email = await only_email(db, to_email="taken@example.com", category="auth.already_registered")
    assert email.subject == "You already have a UniBridge account"
    assert email.user_id == existing.id  # erased together with the account
    assert "#token=" not in email.text
    assert "Mallory" not in email.text and "Original Owner" not in email.text
    assert not await outbox(db, to_email="taken@example.com", category="auth.verify_email")


async def test_register_same_mailbox_variant_counts_as_existing(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await create_user(db, email="jane.doe@gmail.com")
    await db.commit()

    response = await client.post(f"{API}/auth/register", json=_body("JaneDoe+uni@gmail.com"))

    assert response.status_code == 202
    assert await _user_by_email(db, "janedoe+uni@gmail.com") is None
    await only_email(db, to_email="janedoe+uni@gmail.com", category="auth.already_registered")


async def test_already_registered_mail_is_deduplicated(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await create_user(db, email="popular@example.com")
    await db.commit()

    for _ in range(3):
        response = await client.post(f"{API}/auth/register", json=_body("popular@example.com"))
        assert response.status_code == 202

    emails = await outbox(db, to_email="popular@example.com", category="auth.already_registered")
    assert len(emails) == 1
    assert emails[0].dedupe_key and "popular" not in emails[0].dedupe_key


async def test_register_sanctioned_mailbox_is_treated_as_existing(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    db.add(
        SanctionedIdentifier(
            kind="email_canonical",
            identifier_hmac=sanctioned_email_hmac("banned.person@example.com"),
            reason_code="deleted_while_sanctioned",
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )
    )
    await db.commit()

    response = await client.post(f"{API}/auth/register", json=_body("Banned.Person+2@example.com"))

    assert response.status_code == 202
    assert response.json() == {"status": "verification_sent"}
    assert await _user_by_email(db, "banned.person+2@example.com") is None
    email = await only_email(
        db, to_email="banned.person+2@example.com", category="auth.already_registered"
    )
    assert email.user_id is None


async def test_expired_sanction_does_not_block_registration(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    db.add(
        SanctionedIdentifier(
            kind="email_canonical",
            identifier_hmac=sanctioned_email_hmac("reformed@example.com"),
            reason_code="deleted_while_sanctioned",
            expires_at=datetime.now(UTC) - timedelta(days=1),
        )
    )
    await db.commit()

    response = await client.post(f"{API}/auth/register", json=_body("reformed@example.com"))

    assert response.status_code == 202
    assert await _user_by_email(db, "reformed@example.com") is not None


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"age_confirmed": False}, "body.age_confirmed"),
        ({"terms_accepted": False}, "body.terms_accepted"),
        ({"email": "not-an-email"}, "body.email"),
        ({"email": "someone@localhost"}, "body.email"),
        ({"display_name": "UniBridge Admin"}, "body.display_name"),
        ({"display_name": ""}, "body.display_name"),
    ],
)
async def test_register_validation(
    client: httpx.AsyncClient, overrides: dict[str, object], field: str
) -> None:
    body = {**_body("valid@example.com"), **overrides}
    response = await client.post(f"{API}/auth/register", json=body)

    assert response.status_code == 422
    assert error_code(response) == "validation_error"
    assert field in {detail["field"] for detail in response.json()["error"]["details"]}


@pytest.mark.parametrize(
    "password",
    [
        "short1!",  # too short
        "x" * 129,  # too long
        "aaaaaaaaaaaa",  # one repeated character
        "password1234",  # common + digits
        "Qwertyuiop",  # common (case-insensitive)
        "unibridge2026!",  # common base + digits/symbols
        "alexandra.k",  # equals the email local part
        "my-alexandra.k-pass",  # contains the email local part
    ],
)
async def test_register_password_policy(
    client: httpx.AsyncClient, db: AsyncSession, password: str
) -> None:
    response = await client.post(
        f"{API}/auth/register", json=_body("alexandra.k@example.com", password=password)
    )

    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert [d["field"] for d in details] == ["body.password"]
    assert password not in response.text  # never echoed
    assert await _user_by_email(db, "alexandra.k@example.com") is None


async def test_short_local_part_only_blocks_exact_match(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    response = await client.post(
        f"{API}/auth/register", json=_body("al@example.com", password="totally-al-lowed-42")
    )
    assert response.status_code == 202
    assert await _user_by_email(db, "al@example.com") is not None


async def test_register_is_rate_limited_per_ip(client: httpx.AsyncClient) -> None:
    for i in range(10):
        response = await client.post(f"{API}/auth/register", json=_body(f"burst{i}@example.com"))
        assert response.status_code == 202

    blocked = await client.post(f"{API}/auth/register", json=_body("burst-last@example.com"))

    assert blocked.status_code == 429
    assert error_code(blocked) == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1


# --- Email verification ------------------------------------------------------------------


async def test_verification_link_works_once_and_signs_in(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await client.post(f"{API}/auth/register", json=_body("verify.me@example.com"))
    email = await only_email(db, to_email="verify.me@example.com", category="auth.verify_email")

    response = await client.post(f"{API}/auth/verify-email", json={"token": email.token})

    assert response.status_code == 200, response.text
    me = response.json()
    assert me["email"] == "verify.me@example.com"
    assert me["email_verified"] is True
    assert me["display_name"] == "Priya Raman"
    assert me["status"] == "active" and me["role"] == "user"
    assert me["onboarding_completed"] is False
    assert me["memberships"] == [] and me["active_membership_id"] is None
    assert {"ub_session", "ub_csrf"} <= set_cookie_names(response)
    assert (await client.get(f"{API}/auth/me")).status_code == 200

    again = await client.post(f"{API}/auth/verify-email", json={"token": email.token})
    assert again.status_code == 400
    assert error_code(again) == "invalid_token"
    user = await _user_by_email(db, "verify.me@example.com")
    assert user is not None and user.email_verified_at is not None
    assert (await token_row(db, email.token)).used_at is not None


async def test_verify_email_rejects_bad_tokens(client: httpx.AsyncClient, db: AsyncSession) -> None:
    user = await create_user(db, verified=False)
    expired = await make_token(
        db, user, AuthTokenPurpose.EMAIL_VERIFICATION, expires_in=timedelta(minutes=-1)
    )
    wrong_purpose = await make_token(db, user, AuthTokenPurpose.PASSWORD_RESET)
    await db.commit()

    for token in ("garbage", expired, wrong_purpose):
        response = await client.post(f"{API}/auth/verify-email", json={"token": token})
        assert response.status_code == 400
        assert error_code(response) == "invalid_token"
    await db.refresh(user)
    assert user.email_verified_at is None


async def test_verify_email_spends_link_even_if_sign_in_is_refused(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, verified=False)
    await set_status(db, user, UserStatus.SUSPENDED)
    token = await make_token(db, user, AuthTokenPurpose.EMAIL_VERIFICATION)
    await db.commit()

    response = await client.post(f"{API}/auth/verify-email", json={"token": token})

    assert response.status_code == 403
    assert error_code(response) == "account_suspended"
    assert not set_cookie_names(response)
    assert (await token_row(db, token)).used_at is not None
    again = await client.post(f"{API}/auth/verify-email", json={"token": token})
    assert error_code(again) == "invalid_token"


async def test_resend_verification(make_client: ClientFactory, db: AsyncSession) -> None:
    user = await create_user(db, verified=False)
    old = await make_token(db, user, AuthTokenPurpose.EMAIL_VERIFICATION)
    signed_in = await make_client(user)

    response = await signed_in.post(f"{API}/auth/resend-verification")

    assert response.status_code == 202
    assert response.json() == {"status": "verification_sent"}
    email = await only_email(db, to_email=user.email, category="auth.verify_email")
    assert (await token_row(db, old)).used_at is not None  # superseded
    assert (await token_row(db, email.token)).used_at is None


async def test_resend_verification_when_verified_or_anonymous(
    make_client: ClientFactory, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, verified=True)
    signed_in = await make_client(user)

    response = await signed_in.post(f"{API}/auth/resend-verification")

    assert response.status_code == 202
    assert response.json() == {"status": "already_verified"}
    assert not await outbox(db, to_email=user.email)
    tokens = await db.scalar(
        select(func.count()).select_from(AuthToken).where(AuthToken.user_id == user.id)
    )
    assert tokens == 0
    anonymous = await client.post(f"{API}/auth/resend-verification")
    assert anonymous.status_code == 401
