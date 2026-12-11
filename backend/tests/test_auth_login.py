"""Sign-in, sign-out, /auth/me, CSRF, re-authentication and session management."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from argon2 import PasswordHasher
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthContext, require_recent_reauth
from app.core import security
from app.core.enums import UserStatus
from app.core.security import verify_password
from app.models.user import User, UserPreferences, UserSession
from tests.conftest import ClientFactory
from tests.factories import (
    DEFAULT_PASSWORD,
    create_membership,
    create_university,
    create_user,
    set_status,
)
from tests.helpers_auth import (
    API,
    active_session_count,
    api_login,
    error_code,
    set_cookie_names,
)

AppClient = Callable[[], httpx.AsyncClient]


@pytest.fixture
def new_client(app: object) -> AppClient:
    """Factory for extra anonymous clients sharing the test app (cookie jars are separate)."""
    from tests.conftest import BASE_URL

    def _make() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL)  # type: ignore[arg-type]

    return _make


async def _sessions(db: AsyncSession, user_id: uuid.UUID) -> list[UserSession]:
    stmt = (
        select(UserSession)
        .where(UserSession.user_id == user_id)
        .order_by(UserSession.created_at, UserSession.id)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def test_login_returns_me_and_sets_cookies(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, email="ana@example.com", display_name="Ana Lopez")
    university = await create_university(db)
    membership = await create_membership(db, user, university, verified=True)
    prefs = await db.get(UserPreferences, user.id)
    assert prefs is not None
    prefs.active_membership_id = membership.id
    await db.commit()

    response = await api_login(client, "  ANA@example.com ", DEFAULT_PASSWORD)

    me = response.json()
    assert me["id"] == str(user.id)
    assert me["email"] == "ana@example.com"
    assert me["display_name"] == "Ana Lopez"
    assert me["email_verified"] is True and me["onboarding_completed"] is True
    assert me["role"] == "user" and me["status"] == "active" and me["is_demo"] is False
    assert me["active_membership_id"] == str(membership.id)
    assert [m["id"] for m in me["memberships"]] == [str(membership.id)]
    assert me["memberships"][0]["verification_status"] == "verified"
    cookies = response.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("ub_session="))
    assert "httponly" in session_cookie.lower() and "samesite=lax" in session_cookie.lower()
    csrf_cookie = next(c for c in cookies if c.startswith("ub_csrf="))
    assert "httponly" not in csrf_cookie.lower()

    me_response = await client.get(f"{API}/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["id"] == str(user.id)
    assert "ub_csrf" in set_cookie_names(me_response)  # CSRF cookie refreshed


async def test_every_login_creates_a_new_session(
    client: httpx.AsyncClient, new_client: AppClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    await db.commit()

    first = await api_login(client, user.email, DEFAULT_PASSWORD)
    async with new_client() as other_browser:
        await api_login(other_browser, user.email, DEFAULT_PASSWORD)
    assert await active_session_count(db, user.id) == 2
    first_token = client.cookies.get("ub_session")

    # Signing in again in the same browser replaces (revokes) that browser's session.
    again = await api_login(client, user.email, DEFAULT_PASSWORD)

    assert again.status_code == first.status_code == 200
    assert client.cookies.get("ub_session") != first_token
    sessions = await _sessions(db, user.id)
    assert len(sessions) == 3
    assert sum(s.revoked_at is None for s in sessions) == 2
    assert all(s.user_agent for s in sessions)


async def test_unverified_account_can_sign_in(client: httpx.AsyncClient, db: AsyncSession) -> None:
    user = await create_user(db, verified=False, onboarded=False)
    await db.commit()

    response = await api_login(client, user.email, DEFAULT_PASSWORD)

    assert response.json()["email_verified"] is False
    assert response.json()["onboarding_completed"] is False


async def test_wrong_password_and_unknown_email_look_the_same(
    client: httpx.AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await create_user(db)
    await db.commit()
    dummy_checks: list[str] = []
    real_burn = security.burn_password_check

    async def spy(password: str) -> None:
        dummy_checks.append(password)
        await real_burn(password)

    monkeypatch.setattr(security, "burn_password_check", spy)

    wrong = await api_login(client, user.email, "not-the-password", expect=401)
    assert dummy_checks == []
    unknown = await api_login(client, "nobody@example.com", "not-the-password", expect=401)
    assert dummy_checks == ["not-the-password"]  # Argon2 work happens for unknown emails too

    for response in (wrong, unknown):
        assert error_code(response) == "invalid_credentials"
        assert not set_cookie_names(response)
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert await active_session_count(db, user.id) == 0


async def test_suspended_account_is_refused_only_after_password_matches(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    await set_status(db, user, UserStatus.SUSPENDED)
    await db.commit()

    wrong = await api_login(client, user.email, "not-the-password", expect=401)
    right = await api_login(client, user.email, DEFAULT_PASSWORD, expect=403)

    assert error_code(wrong) == "invalid_credentials"
    assert error_code(right) == "account_suspended"
    assert not set_cookie_names(right)
    assert await active_session_count(db, user.id) == 0


async def test_elapsed_suspension_allows_sign_in(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    await set_status(db, user, UserStatus.SUSPENDED, until=datetime.now(UTC) - timedelta(minutes=1))
    await db.commit()

    response = await api_login(client, user.email, DEFAULT_PASSWORD)

    assert response.json()["status"] == "active"
    await db.refresh(user)
    assert user.status is UserStatus.ACTIVE and user.status_until is None


async def test_restricted_account_can_sign_in(client: httpx.AsyncClient, db: AsyncSession) -> None:
    user = await create_user(db)
    await set_status(db, user, UserStatus.RESTRICTED)
    await db.commit()

    response = await api_login(client, user.email, DEFAULT_PASSWORD)

    assert response.json()["status"] == "restricted"


async def test_login_upgrades_outdated_password_hash(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    old_hash = PasswordHasher(time_cost=2, memory_cost=8192, parallelism=1).hash(DEFAULT_PASSWORD)
    user.password_hash = old_hash
    await db.commit()

    await api_login(client, user.email, DEFAULT_PASSWORD)

    await db.refresh(user)
    assert user.password_hash != old_hash
    assert (await verify_password(user.password_hash, DEFAULT_PASSWORD)) == (True, None)


async def test_login_rate_limit_per_email(client: httpx.AsyncClient, db: AsyncSession) -> None:
    user = await create_user(db)
    await db.commit()
    for _ in range(10):
        await api_login(client, user.email, "not-the-password", expect=401)

    blocked = await api_login(client, user.email.upper(), DEFAULT_PASSWORD, expect=429)

    assert error_code(blocked) == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1
    assert await active_session_count(db, user.id) == 0


async def test_login_validation(client: httpx.AsyncClient) -> None:
    response = await client.post(f"{API}/auth/login", json={"email": "a@example.com"})
    assert response.status_code == 422
    huge = await client.post(
        f"{API}/auth/login", json={"email": "a@example.com", "password": "x" * 1025}
    )
    assert huge.status_code == 422
    assert "x" * 50 not in huge.text


# --- Logout, /auth/me, CSRF ------------------------------------------------------------------


async def test_logout_revokes_session_and_clears_cookies(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    await db.commit()
    await api_login(client, user.email, DEFAULT_PASSWORD)

    response = await client.post(f"{API}/auth/logout")

    assert response.status_code == 204
    cleared = response.headers.get_list("set-cookie")
    assert any(c.startswith("ub_session=") and "Max-Age=0" in c for c in cleared)
    assert any(c.startswith("ub_csrf=") and "Max-Age=0" in c for c in cleared)
    assert await active_session_count(db, user.id) == 0
    assert (await client.get(f"{API}/auth/me")).status_code == 401


async def test_unsafe_request_without_csrf_token_is_rejected(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    await db.commit()
    await api_login(client, user.email, DEFAULT_PASSWORD)
    csrf = client.headers.pop("X-CSRF-Token")

    missing = await client.post(f"{API}/auth/logout")
    # Always different from the real token (replacing the end with fixed text could match it).
    tampered = csrf[:-1] + ("A" if csrf[-1] != "A" else "B")
    wrong = await client.post(f"{API}/auth/logout", headers={"X-CSRF-Token": tampered})

    for response in (missing, wrong):
        assert response.status_code == 403
        assert error_code(response) == "csrf_failed"
    assert await active_session_count(db, user.id) == 1
    ok = await client.post(f"{API}/auth/logout", headers={"X-CSRF-Token": csrf})
    assert ok.status_code == 204


async def test_me_requires_a_session(client: httpx.AsyncClient, db: AsyncSession) -> None:
    anonymous = await client.get(f"{API}/auth/me")
    assert anonymous.status_code == 401
    assert error_code(anonymous) == "not_authenticated"
    client.cookies.set("ub_session", "forged-token")
    assert (await client.get(f"{API}/auth/me")).status_code == 401


async def test_me_for_suspended_session_is_refused(
    make_client: ClientFactory, db: AsyncSession
) -> None:
    user = await create_user(db)
    signed_in = await make_client(user)
    await set_status(db, user, UserStatus.SUSPENDED)
    await db.commit()

    response = await signed_in.get(f"{API}/auth/me")

    assert response.status_code == 403
    assert error_code(response) == "account_suspended"


# --- Re-authentication -----------------------------------------------------------------------


async def test_reauth(
    make_client: ClientFactory, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    signed_in = await make_client(user)
    (session,) = await _sessions(db, user.id)
    with pytest.raises(Exception, match="confirm your password"):
        require_recent_reauth(AuthContext(user=user, session=session))

    wrong = await signed_in.post(f"{API}/auth/reauth", json={"password": "not-the-password"})
    assert wrong.status_code == 401
    assert error_code(wrong) == "invalid_credentials"
    (session,) = await _sessions(db, user.id)
    assert session.reauthenticated_at is None

    ok = await signed_in.post(f"{API}/auth/reauth", json={"password": DEFAULT_PASSWORD})

    assert ok.status_code == 204
    (session,) = await _sessions(db, user.id)
    assert session.reauthenticated_at is not None
    require_recent_reauth(AuthContext(user=user, session=session))  # no longer raises
    anonymous = await client.post(f"{API}/auth/reauth", json={"password": DEFAULT_PASSWORD})
    assert anonymous.status_code == 401


# --- Sessions --------------------------------------------------------------------------------


async def test_list_sessions_shows_only_live_ones(
    make_client: ClientFactory, db: AsyncSession
) -> None:
    user = await create_user(db)
    other = await create_user(db)
    first = await make_client(user)
    await make_client(user)
    await make_client(other)
    now = datetime.now(UTC)
    db.add_all(
        [
            UserSession(
                user_id=user.id,
                token_hash=uuid.uuid4().hex,
                csrf_token="x",
                last_seen_at=now,
                expires_at=now + timedelta(days=1),
                revoked_at=now,
            ),
            UserSession(
                user_id=user.id,
                token_hash=uuid.uuid4().hex,
                csrf_token="x",
                last_seen_at=now - timedelta(days=2),
                expires_at=now - timedelta(days=1),
            ),
            UserSession(
                user_id=user.id,
                token_hash=uuid.uuid4().hex,
                csrf_token="x",
                last_seen_at=now - timedelta(days=20),
                expires_at=now + timedelta(days=5),
            ),
        ]
    )
    await db.commit()

    response = await first.get(f"{API}/auth/sessions")

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 2
    assert sum(item["current"] for item in items) == 1
    assert set(items[0]) == {"id", "user_agent", "created_at", "last_seen_at", "current"}
    assert all(item["user_agent"] == "pytest" for item in items)


async def test_revoke_own_session(make_client: ClientFactory, db: AsyncSession) -> None:
    user = await create_user(db)
    laptop = await make_client(user)
    phone = await make_client(user)
    listed = (await laptop.get(f"{API}/auth/sessions")).json()
    phone_session_id = next(item["id"] for item in listed if not item["current"])

    response = await laptop.delete(f"{API}/auth/sessions/{phone_session_id}")

    assert response.status_code == 204
    assert not set_cookie_names(response)  # a different session: this browser stays signed in
    assert (await phone.get(f"{API}/auth/me")).status_code == 401
    assert (await laptop.get(f"{API}/auth/me")).status_code == 200
    again = await laptop.delete(f"{API}/auth/sessions/{phone_session_id}")
    assert again.status_code == 404


async def test_cannot_revoke_someone_elses_session(
    make_client: ClientFactory, db: AsyncSession
) -> None:
    user = await create_user(db)
    stranger = await create_user(db)
    mine = await make_client(user)
    theirs = await make_client(stranger)
    (stranger_session,) = await _sessions(db, stranger.id)

    response = await mine.delete(f"{API}/auth/sessions/{stranger_session.id}")
    missing = await mine.delete(f"{API}/auth/sessions/{uuid.uuid4()}")
    malformed = await mine.delete(f"{API}/auth/sessions/not-a-uuid")

    assert response.status_code == missing.status_code == 404
    assert error_code(response) == "not_found"
    assert malformed.status_code in (404, 405)
    assert (await theirs.get(f"{API}/auth/me")).status_code == 200


async def test_revoking_current_session_signs_out(
    make_client: ClientFactory, db: AsyncSession
) -> None:
    user = await create_user(db)
    signed_in = await make_client(user)
    (session,) = await _sessions(db, user.id)

    response = await signed_in.delete(f"{API}/auth/sessions/{session.id}")

    assert response.status_code == 204
    assert {"ub_session", "ub_csrf"} <= set_cookie_names(response)
    assert (await signed_in.get(f"{API}/auth/me")).status_code == 401


async def test_session_endpoints_require_auth(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"{API}/auth/sessions")).status_code == 401
    assert (await client.delete(f"{API}/auth/sessions/{uuid.uuid4()}")).status_code == 401
    assert (await client.post(f"{API}/auth/logout")).status_code == 401


async def test_user_object_unchanged_by_failed_login(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    await db.commit()
    before = user.password_hash

    await api_login(client, user.email, "not-the-password", expect=401)

    refreshed = (
        await db.execute(
            select(User).where(User.id == user.id).execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert refreshed.password_hash == before
