"""Foundation checks: health, errors, CSRF/Origin, headers, limits, sessions, helpers."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import rate_limit
from app.core.exceptions import RateLimitedError
from app.core.security import decrypt_text, encrypt_text, hash_token, keyed_digest, verify_password
from app.core.text import check_identity_text, clean_text
from app.db.session import has_uncommitted_writes
from app.db.types import uuid7
from app.models.profile import Interest
from app.services.identity import canonical_email, domain_matches, normalize_institutional_email
from app.services.sessions import find_valid_session
from tests.conftest import ClientFactory
from tests.factories import DEFAULT_PASSWORD, create_user


async def test_liveness_and_readiness(client: httpx.AsyncClient) -> None:
    live = await client.get("/health")
    assert live.status_code == 200
    assert live.json() == {"status": "ok", "database": None}
    ready = await client.get("/api/v1/health")
    assert ready.status_code == 200
    assert ready.json()["database"] == "ok"


async def test_security_headers_and_request_id(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"X-Request-ID": "abcdef123456"})
    assert response.headers["X-Request-ID"] == "abcdef123456"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert "Cookie" in response.headers["Vary"]
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]


async def test_unknown_route_uses_error_envelope(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/definitely-not-a-route")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["request_id"]


async def test_unexpected_errors_keep_the_envelope_request_id_and_headers() -> None:
    """A crash answers a generic 500 that still carries the request id (to match the log line)
    and the usual security and no-store headers, and never the exception text."""
    from app.main import create_app

    app = create_app()

    @app.get("/api/v1/_boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/v1/_boom", headers={"X-Request-ID": "req-abcdef123"})
    assert response.status_code == 500
    error = response.json()["error"]
    assert error == {
        "code": "internal_error",
        "message": "Something went wrong on our side.",
        "details": None,
        "request_id": "req-abcdef123",
    }
    assert "secret internal detail" not in response.text
    assert response.headers["X-Request-ID"] == "req-abcdef123"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"Origin": "https://evil.example.com"}, 403),
        ({"Origin": "null"}, 403),
        ({"Sec-Fetch-Site": "cross-site"}, 403),
        ({"Origin": "http://localhost:3000"}, 405),  # allowed origin reaches routing
        ({"Sec-Fetch-Site": "same-origin"}, 405),
        ({}, 405),  # non-browser client
    ],
)
async def test_origin_checks_for_unsafe_methods(
    client: httpx.AsyncClient, headers: dict[str, str], expected: int
) -> None:
    response = await client.post("/api/v1/health", headers=headers, json={})
    assert response.status_code == expected
    if expected == 403:
        assert response.json()["error"]["code"] == "forbidden_origin"


async def test_oversized_body_is_rejected(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/health", content=b"x" * (70 * 1024), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_dev_outbox_available_in_tests(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/dev/outbox")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


async def test_session_lookup_and_hashing(db: AsyncSession, make_client: ClientFactory) -> None:
    user = await create_user(db)
    authed = await make_client(user)
    token = authed.cookies.get("ub_session")
    assert token is not None
    found = await find_valid_session(db, token)
    assert found is not None
    session, found_user = found
    assert found_user.id == user.id
    assert session.token_hash == hash_token(token)  # raw token never stored
    ok, _ = await verify_password(found_user.password_hash, DEFAULT_PASSWORD)
    assert ok


async def test_uncommitted_write_detection(db: AsyncSession) -> None:
    assert not has_uncommitted_writes(db)
    db.add(Interest(name="Detection Interest", slug="detection-interest", category="test"))
    assert has_uncommitted_writes(db)
    await db.flush()
    assert has_uncommitted_writes(db)  # flushed but not committed
    await db.commit()
    assert not has_uncommitted_writes(db)


async def test_rate_limit_counts_independently_of_request_transaction() -> None:
    key = f"test-limit:{uuid7()}"
    await rate_limit.enforce_rate_limit(key, limit=2, window_seconds=60)
    await rate_limit.enforce_rate_limit(key, limit=2, window_seconds=60)
    with pytest.raises(RateLimitedError):
        await rate_limit.enforce_rate_limit(key, limit=2, window_seconds=60)


def test_uuid7_is_time_ordered_and_versioned() -> None:
    first, second = uuid7(), uuid7()
    assert first.version == 7
    assert first.variant == "specified in RFC 4122"
    assert str(first)[:8] <= str(second)[:8]


def test_keyed_digest_is_domain_separated() -> None:
    assert keyed_digest("a@b.edu", purpose="x") != keyed_digest("a@b.edu", purpose="y")
    assert keyed_digest("a@b.edu", purpose="x") == keyed_digest("a@b.edu", purpose="x")


def test_outbox_encryption_round_trip() -> None:
    token = encrypt_text("reset: https://example/#token=abc")
    assert token is not None
    assert "token=abc" not in token
    assert decrypt_text(token) == "reset: https://example/#token=abc"
    assert decrypt_text("not-a-token") is None


@pytest.mark.parametrize(
    ("name", "ok"),
    [
        ("Maya Chen", True),
        ("Supportive Sam", True),
        ("Adm1n Sam", False),
        ("UniBridge Support", False),
        ("Verified UTD", False),
        ("Sam ✓", False),
    ],
)
def test_identity_text_guards(name: str, ok: bool) -> None:
    if ok:
        assert check_identity_text(name) == name
    else:
        with pytest.raises(ValueError):
            check_identity_text(name)


def test_invisible_characters_are_stripped() -> None:
    assert clean_text("Ja‮son​") == "Jason"


def test_email_identity_helpers() -> None:
    assert canonical_email("J.Doe+uni@GoogleMail.com") == "jdoe@gmail.com"
    first = normalize_institutional_email("NetID+x@UTDallas.edu")
    second = normalize_institutional_email("netid@utdallas.edu")
    assert first.identity_hash == second.identity_hash
    assert first.domain == "utdallas.edu"
    assert not domain_matches("evilutdallas.edu", "utdallas.edu", allow_subdomains=True)
    assert not domain_matches("utdallas.edu.evil.com", "utdallas.edu", allow_subdomains=True)
    assert domain_matches("mavs.uta.edu", "uta.edu", allow_subdomains=True)
    assert not domain_matches("mavs.uta.edu", "uta.edu", allow_subdomains=False)
