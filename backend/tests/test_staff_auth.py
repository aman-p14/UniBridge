"""Stage C: staff passkeys, sessions and the staff service, through the real HTTP API.

Every ceremony uses a software authenticator producing genuine WebAuthn responses, verified by
py_webauthn and then attested to the database. Fictional data only."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import EmailDomainSource, UserRole
from app.models.domains import EmailDomain, EmailDomainEvent
from app.models.staff import StaffAuthEvent, StaffCredential, StaffSession
from app.models.user import User
from app.services import domains
from tests.conftest import BASE_URL, ClientFactory, RoutingTransport
from tests.factories import arranged_by_owner, create_university, create_user
from tests.staff import AUTHENTICATORS, authenticator_for, open_staff_session, step_up
from tests.webauthn_soft import SoftAuthenticator

STAFF = "/api/v1/staff"
ADMIN = "/api/v1/admin"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture
async def anonymous(app: FastAPI, staff_app: FastAPI) -> Any:
    async with httpx.AsyncClient(
        transport=RoutingTransport(app, staff_app), base_url=BASE_URL
    ) as client:
        yield client


async def issue_enrollment(db: AsyncSession, user: User, *, hours: float = 1) -> str:
    """What ``python -m app.scripts.staff_access enroll`` does (as the migration identity)."""
    token = secrets.token_urlsafe(32)
    async with arranged_by_owner(db):
        await db.execute(
            text(
                "INSERT INTO staff_enrollments (id, user_id, token_hash, expires_at) "
                "VALUES (gen_random_uuid(), :u, :t, :e)"
            ),
            {"u": user.id, "t": _hash(token), "e": datetime.now(UTC) + timedelta(hours=hours)},
        )
    await db.commit()
    return token


async def enroll(
    client: httpx.AsyncClient, token: str, authenticator: SoftAuthenticator, **kwargs: Any
) -> httpx.Response:
    options = await client.post(f"{STAFF}/enroll/options", json={"token": token})
    if options.status_code != 200:
        return options
    body = options.json()
    return await client.post(
        f"{STAFF}/enroll/verify",
        json={
            "token": token,
            "challenge_id": body["challenge_id"],
            "credential": authenticator.register(body["options"], **kwargs),
            "label": "Fictional laptop",
        },
    )


async def sign_in(
    client: httpx.AsyncClient, email: str, authenticator: SoftAuthenticator, **kwargs: Any
) -> httpx.Response:
    options = await client.post(f"{STAFF}/sign-in/options", json={"email": email})
    assert options.status_code == 200, options.text
    body = options.json()
    return await client.post(
        f"{STAFF}/sign-in/verify",
        json={
            "challenge_id": body["challenge_id"],
            "credential": authenticator.assert_(body["options"], **kwargs),
        },
    )


def use_staff_cookies(client: httpx.AsyncClient) -> None:
    settings = get_settings()
    csrf = client.cookies.get(settings.staff_csrf_cookie_name)
    assert csrf
    client.headers[settings.staff_csrf_header_name] = csrf


@pytest.fixture
async def enrolled(
    db: AsyncSession, anonymous: httpx.AsyncClient
) -> tuple[User, SoftAuthenticator]:
    admin = await create_user(db, role=UserRole.ADMIN)
    authenticator = SoftAuthenticator()
    response = await enroll(anonymous, await issue_enrollment(db, admin), authenticator)
    assert response.status_code == 201, response.text
    return admin, authenticator


# --- Enrollment --------------------------------------------------------------------------------


async def test_enrollment_stores_the_passkey_once(
    db: AsyncSession, anonymous: httpx.AsyncClient
) -> None:
    moderator = await create_user(db, role=UserRole.MODERATOR)
    token = await issue_enrollment(db, moderator)
    authenticator = SoftAuthenticator()
    assert (await enroll(anonymous, token, authenticator)).status_code == 201
    async with arranged_by_owner(db):
        stored = (
            await db.scalars(select(StaffCredential).where(StaffCredential.user_id == moderator.id))
        ).all()
        events = await db.scalar(
            select(func.count()).where(
                StaffAuthEvent.user_id == moderator.id, StaffAuthEvent.event == "enrolled"
            )
        )
    assert len(stored) == 1 and stored[0].credential_id == authenticator.credential_id
    assert events == 1
    # Single use: the same token can't add another passkey.
    assert (await enroll(anonymous, token, SoftAuthenticator())).status_code == 401


@pytest.mark.parametrize(
    "attack",
    ["expired", "unknown", "non_staff", "wrong_origin", "wrong_rp", "no_user_verification"],
)
async def test_enrollment_refuses(
    db: AsyncSession, anonymous: httpx.AsyncClient, attack: str
) -> None:
    user = await create_user(
        db, role=UserRole.MODERATOR if attack != "non_staff" else UserRole.USER
    )
    token = (
        secrets.token_urlsafe(32)
        if attack == "unknown"
        else await issue_enrollment(db, user, hours=-1 if attack == "expired" else 1)
    )
    kwargs = {
        "wrong_origin": {"origin": "https://evil.example.net"},
        "wrong_rp": {"rp_id": "evil.example.net"},
        "no_user_verification": {"user_verified": False},
    }.get(attack, {})
    assert (await enroll(anonymous, token, SoftAuthenticator(), **kwargs)).status_code == 401


# --- Sign-in ---------------------------------------------------------------------------------


async def test_sign_in_opens_a_stepped_up_staff_session(
    anonymous: httpx.AsyncClient, enrolled: tuple[User, SoftAuthenticator]
) -> None:
    admin, authenticator = enrolled
    response = await sign_in(anonymous, admin.email, authenticator)
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "admin" and response.json()["step_up_fresh"] is True
    settings = get_settings()
    cookie = response.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookie if c.startswith(settings.staff_session_cookie_name))
    assert "HttpOnly" in session_cookie and "SameSite=strict" in session_cookie
    assert "Path=/" in session_cookie
    me = await anonymous.get(f"{STAFF}/me")
    assert me.status_code == 200 and me.json()["passkeys"][0]["label"] == "Fictional laptop"


@pytest.mark.parametrize(
    "attack",
    ["wrong_origin", "wrong_rp", "tampered", "no_user_verification", "other_users_passkey"],
)
async def test_sign_in_refuses_bad_assertions(
    db: AsyncSession,
    anonymous: httpx.AsyncClient,
    enrolled: tuple[User, SoftAuthenticator],
    attack: str,
) -> None:
    admin, authenticator = enrolled
    if attack == "other_users_passkey":
        other = await create_user(db, role=UserRole.ADMIN)
        other_key = SoftAuthenticator()
        assert (
            await enroll(anonymous, await issue_enrollment(db, other), other_key)
        ).status_code == 201
        response = await sign_in(anonymous, admin.email, other_key)
    else:
        kwargs = {
            "wrong_origin": {"origin": "https://evil.example.net"},
            "wrong_rp": {"rp_id": "evil.example.net"},
            "tampered": {"tamper": True},
            "no_user_verification": {"user_verified": False},
        }[attack]
        response = await sign_in(anonymous, admin.email, authenticator, **kwargs)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "staff_authentication_failed"
    assert (await anonymous.get(f"{STAFF}/me")).status_code == 401


async def test_an_assertion_cant_be_replayed(
    anonymous: httpx.AsyncClient, enrolled: tuple[User, SoftAuthenticator]
) -> None:
    admin, authenticator = enrolled
    options = (await anonymous.post(f"{STAFF}/sign-in/options", json={"email": admin.email})).json()
    assertion = authenticator.assert_(options["options"])
    body = {"challenge_id": options["challenge_id"], "credential": assertion}
    assert (await anonymous.post(f"{STAFF}/sign-in/verify", json=body)).status_code == 200
    anonymous.cookies.clear()
    assert (await anonymous.post(f"{STAFF}/sign-in/verify", json=body)).status_code == 401


async def test_a_signature_counter_that_goes_backwards_is_refused(
    anonymous: httpx.AsyncClient, enrolled: tuple[User, SoftAuthenticator]
) -> None:
    """A cloned authenticator: a fresh challenge, but a counter that doesn't advance."""
    admin, authenticator = enrolled
    assert (await sign_in(anonymous, admin.email, authenticator)).status_code == 200
    anonymous.cookies.clear()
    response = await sign_in(anonymous, admin.email, authenticator, count_step=0)
    assert response.status_code == 401


async def test_an_expired_challenge_is_refused(
    db: AsyncSession, anonymous: httpx.AsyncClient, enrolled: tuple[User, SoftAuthenticator]
) -> None:
    admin, authenticator = enrolled
    options = (await anonymous.post(f"{STAFF}/sign-in/options", json={"email": admin.email})).json()
    async with arranged_by_owner(db):
        await db.execute(
            text(
                "UPDATE staff_challenges SET expires_at = now() - interval '1 second' WHERE id = :c"
            ),
            {"c": options["challenge_id"]},
        )
    await db.commit()
    response = await anonymous.post(
        f"{STAFF}/sign-in/verify",
        json={
            "challenge_id": options["challenge_id"],
            "credential": authenticator.assert_(options["options"]),
        },
    )
    assert response.status_code == 401


async def test_unknown_and_non_staff_addresses_look_the_same(
    db: AsyncSession, anonymous: httpx.AsyncClient, enrolled: tuple[User, SoftAuthenticator]
) -> None:
    admin, _ = enrolled
    member = await create_user(db)
    shapes = []
    for email in (admin.email, member.email, "nobody.fictional@example.net"):
        response = await anonymous.post(f"{STAFF}/sign-in/options", json={"email": email})
        assert response.status_code == 200
        options = response.json()["options"]
        shapes.append(sorted(options))
    assert shapes[0] == shapes[1] == shapes[2]
    # A guessed challenge for a non-staff account never verifies.
    fake = (await anonymous.post(f"{STAFF}/sign-in/options", json={"email": member.email})).json()
    response = await anonymous.post(
        f"{STAFF}/sign-in/verify",
        json={
            "challenge_id": fake["challenge_id"],
            "credential": SoftAuthenticator().assert_(fake["options"]),
        },
    )
    assert response.status_code == 401


# --- Sessions, CSRF and routing ---------------------------------------------------------------


async def test_forged_or_foreign_session_cookies_get_nothing(
    db: AsyncSession, app: FastAPI, staff_app: FastAPI, make_client: ClientFactory
) -> None:
    settings = get_settings()
    admin = await create_user(db, role=UserRole.ADMIN)
    # A public session only (no staff session): the staff service doesn't accept it.
    public_only = await make_client(admin, staff_session=False)
    assert (await public_only.get(f"{ADMIN}/overview")).status_code == 401
    # A random staff cookie.
    async with httpx.AsyncClient(
        transport=RoutingTransport(app, staff_app), base_url=BASE_URL
    ) as forged:
        forged.cookies.set(settings.staff_session_cookie_name, secrets.token_urlsafe(32))
        assert (await forged.get(f"{ADMIN}/overview")).status_code == 401
    # A staff cookie is no public session: the public API ignores it.
    staff_only = await make_client(admin, staff_session=False)
    staff_only.cookies.clear()
    await open_staff_session(db, staff_only, admin)
    assert (await staff_only.get("/api/v1/auth/me")).status_code == 401
    assert (await staff_only.get(f"{ADMIN}/overview")).status_code == 200


async def test_unsafe_staff_requests_need_the_staff_csrf_token(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    settings = get_settings()
    admin = await create_user(db, role=UserRole.ADMIN)
    client = await make_client(admin)
    await step_up(client, admin)
    del client.headers[settings.staff_csrf_header_name]
    response = await client.post(f"{STAFF}/step-up/options")
    assert response.status_code == 403 and response.json()["error"]["code"] == "csrf_failed"
    # The public CSRF token is no substitute.
    client.headers[settings.staff_csrf_header_name] = client.headers[settings.csrf_header_name]
    assert (await client.post(f"{STAFF}/step-up/options")).status_code == 403


async def test_the_public_api_serves_no_staff_route(app: FastAPI, staff_app: FastAPI) -> None:
    paths = staff_app.openapi()["paths"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as c:
        for path, methods in paths.items():
            if path == "/health":
                continue
            concrete = path.replace("{", "").replace("}", "")
            for method in methods:
                response = await c.request(method.upper(), concrete.replace("_id", "") or path)
                assert response.status_code in (404, 405), (method, path, response.status_code)


# --- Step-up and privileged decisions ---------------------------------------------------------


async def domain_to_approve(db: AsyncSession, admin: User) -> EmailDomain:
    from datetime import datetime as dt

    from app.core.enums import DomainEvidenceKind

    uni = await create_university(db, domains=())
    domain = await domains.discover_domain(
        db,
        f"c-{uuid.uuid4().hex[:6]}.example.net",
        source=EmailDomainSource.STAFF,
        university_id=uni.id,
        actor=admin,
    )
    await domains.start_review(db, domain, admin)
    await domains.add_evidence(
        db,
        domain,
        admin,
        kind=DomainEvidenceKind.STUDENT_IT_DOCUMENTATION,
        reference=f"https://it.{domain.domain}/email",
        captured_at=dt.now(UTC),
        university_id=uni.id,
    )
    await db.commit()
    return domain


async def test_privileged_decisions_need_a_fresh_passkey_step_up(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    domain = await domain_to_approve(db, admin)
    client = await make_client(admin)
    url = f"{ADMIN}/email-domains/{domain.id}/approve"
    response = await client.post(url)
    assert (response.status_code, response.json()["error"]["code"]) == (403, "reauth_required")
    await step_up(client, admin)
    assert (await client.post(url)).status_code == 200
    # The audited decision names the passkey-authenticated administrator.
    actors = (
        await db.execute(
            select(EmailDomainEvent.actor_id, EmailDomainEvent.actor_role).where(
                EmailDomainEvent.domain_id == domain.id, EmailDomainEvent.event == "approved"
            )
        )
    ).all()
    assert actors == [(admin.id, "admin")]


async def test_a_stale_step_up_is_refused_by_the_app_and_the_database(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    domain = await domain_to_approve(db, admin)
    client = await make_client(admin)
    await step_up(client, admin)
    async with arranged_by_owner(db):
        await db.execute(
            text(
                "UPDATE staff_sessions SET step_up_at = now() - interval '6 minutes' "
                "WHERE user_id = :u"
            ),
            {"u": admin.id},
        )
    await db.commit()
    response = await client.post(f"{ADMIN}/email-domains/{domain.id}/approve")
    assert (response.status_code, response.json()["error"]["code"]) == (403, "reauth_required")


async def test_a_moderator_cant_approve_a_domain_even_stepped_up(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    moderator = await create_user(db, role=UserRole.MODERATOR)
    domain = await domain_to_approve(db, admin)
    client = await make_client(moderator)
    await step_up(client, moderator)
    assert (await client.post(f"{ADMIN}/email-domains/{domain.id}/approve")).status_code == 403
    await db.refresh(domain)
    assert domain.status.value == "pending_review"


async def test_a_step_up_challenge_belongs_to_its_session(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """A step-up challenge opened by one session can't step up another."""
    admin = await create_user(db, role=UserRole.ADMIN)
    first, second = await make_client(admin), await make_client(admin)
    options = (await first.post(f"{STAFF}/step-up/options")).json()
    response = await second.post(
        f"{STAFF}/step-up/verify",
        json={
            "challenge_id": options["challenge_id"],
            "credential": authenticator_for(admin).assert_(options["options"]),
        },
    )
    assert response.status_code == 401


# --- Revocation ---------------------------------------------------------------------------------


async def test_revoking_the_staff_grant_ends_active_sessions(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    client = await make_client(admin)
    assert (await client.get(f"{STAFF}/me")).status_code == 200
    async with arranged_by_owner(db):  # what create_admin --role user does
        await db.execute(
            text("SELECT unibridge_apply_staff_role(:u, 'user', NULL)"), {"u": admin.id}
        )
    await db.commit()
    assert (await client.get(f"{STAFF}/me")).status_code == 401
    assert (await client.get(f"{ADMIN}/overview")).status_code == 401


async def test_revoking_a_passkey_ends_its_sessions(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    moderator = await create_user(db, role=UserRole.MODERATOR)
    mod_client = await make_client(moderator)
    admin_client = await make_client(admin)
    passkey = (await mod_client.get(f"{STAFF}/me")).json()["passkeys"][0]["id"]
    # Without a fresh step-up, refused; a moderator can't revoke someone else's passkey.
    assert (await admin_client.post(f"{STAFF}/passkeys/{passkey}/revoke")).status_code == 403
    await step_up(admin_client, admin)
    assert (await admin_client.post(f"{STAFF}/passkeys/{passkey}/revoke")).status_code == 204
    assert (await mod_client.get(f"{STAFF}/me")).status_code == 401
    AUTHENTICATORS.pop(moderator.id, None)


async def test_sign_out_ends_the_session(db: AsyncSession, make_client: ClientFactory) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    client = await make_client(admin)
    assert (await client.post(f"{STAFF}/sign-out")).status_code == 204
    async with arranged_by_owner(db):
        live = await db.scalar(
            select(func.count()).where(
                StaffSession.user_id == admin.id, StaffSession.revoked_at.is_(None)
            )
        )
    assert live == 0


# --- The whole legitimate path ------------------------------------------------------------------


async def test_enroll_sign_in_step_up_and_decide(
    db: AsyncSession, anonymous: httpx.AsyncClient, enrolled: tuple[User, SoftAuthenticator]
) -> None:
    admin, authenticator = enrolled
    domain = await domain_to_approve(db, admin)
    assert (await sign_in(anonymous, admin.email, authenticator)).status_code == 200
    use_staff_cookies(anonymous)
    # Signing in is a fresh passkey check: decide straight away.
    assert (await anonymous.post(f"{ADMIN}/email-domains/{domain.id}/approve")).status_code == 200


# --- The operator CLI (migration identity) ------------------------------------------------------


async def test_the_cli_issues_one_time_enrollments_and_revokes_access(
    db: AsyncSession,
    connection: Any,
    anonymous: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.scripts import create_admin, staff_access

    class _NoEngine:
        async def dispose(self) -> None:
            return None

    def sessionmaker() -> object:
        return lambda: AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )

    monkeypatch.setattr(create_admin, "get_sessionmaker", sessionmaker)
    monkeypatch.setattr(staff_access, "get_engine", lambda: _NoEngine())
    moderator = await create_user(db, role=UserRole.MODERATOR)
    member = await create_user(db)
    await db.commit()

    assert await staff_access.main(["enroll", "--email", member.email]) == 1  # not staff
    assert await staff_access.main(["enroll", "--email", moderator.email]) == 0
    out = capsys.readouterr().out
    token = out.split("#token=", 1)[1].strip()
    assert moderator.email not in out  # masked
    authenticator = SoftAuthenticator()
    assert (await enroll(anonymous, token, authenticator)).status_code == 201
    assert (await sign_in(anonymous, moderator.email, authenticator)).status_code == 200
    assert (await anonymous.get(f"{STAFF}/me")).status_code == 200
    # Lost device: revoke everything, then a fresh enrollment.
    assert await staff_access.main(["revoke", "--email", moderator.email]) == 0
    assert (await anonymous.get(f"{STAFF}/me")).status_code == 401
    anonymous.cookies.clear()
    assert (await sign_in(anonymous, moderator.email, authenticator)).status_code == 401
    assert await staff_access.main(["keys"]) == 0
    assert "Never printed" in capsys.readouterr().out


# --- Deployed configuration ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"staff_attestation_keys": None}, "STAFF_ATTESTATION_KEYS is required"),
        ({"staff_attestation_keys": "v1:short"}, "STAFF_ATTESTATION_KEYS is malformed"),
        ({"staff_origins": "http://staff.example.org"}, "STAFF_ORIGINS"),
        ({"staff_rp_id": "localhost"}, "STAFF_RP_ID"),
        ({"database_role": "unibridge_staff"}, "DATABASE_ROLE"),
    ],
)
def test_a_deployed_staff_service_refuses_unsafe_configuration(
    overrides: dict[str, Any], problem: str
) -> None:
    from app.core.config import Settings
    from tests.test_config import SECURE

    good = {
        **SECURE,
        "service": "staff",
        "staff_attestation_keys": "v1:" + "A" * 43,
        "staff_origins": "https://staff.example.org",
        "staff_rp_id": "example.org",
        "database_role": None,  # the test environment sets DATABASE_ROLE
    }
    Settings(_env_file=None, **good)  # the control starts
    with pytest.raises(ValueError, match=problem):
        Settings(_env_file=None, **{**good, **overrides})


def test_a_deployed_public_service_refuses_the_staff_signing_key() -> None:
    from app.core.config import Settings
    from tests.test_config import SECURE

    good = {**SECURE, "service": "public", "database_role": None}
    Settings(_env_file=None, **good)
    with pytest.raises(ValueError, match="STAFF_ATTESTATION_KEYS belongs only"):
        Settings(_env_file=None, **{**good, "staff_attestation_keys": "v1:" + "A" * 43})


async def test_a_deployed_process_never_opens_a_development_session(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.exceptions import ForbiddenError
    from app.services import staff_context

    admin = await create_user(db, role=UserRole.ADMIN)
    monkeypatch.setattr(staff_context, "_development_sessions_allowed", lambda: False)
    with pytest.raises(ForbiddenError, match="staff session is required"):
        await staff_context.begin(db, admin)
