"""Security plan, stage D: member verification, the deployment marker, the directory and the
launch gate, attacked directly.

Every attack logs in **as** the real runtime role (``unibridge_app``, ``unibridge_staff`` or
``unibridge_mailer``, with the test cluster's local passwords), never as the harness, against a
freshly migrated database marked *deployed*. Each runs in its own transaction and commits, so
deferred checks fire too. Run on PostgreSQL 16 and 18.

Threat model: a stolen ``unibridge_app`` credential, used to run arbitrary SQL, must not be able
to create a trusted verification, read or derive a usable code, reset or dodge the attempt limit,
send a code anywhere but the address it was issued to, extend or reuse a code, forge the
deployment state, publish or change trusted directory records, or tamper with the rules. Fictional
data only.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.core.enums import UserRole
from app.models.user import User
from app.services import verification
from app.services.identity import normalize_institutional_email
from app.services.launch_gate import security_boundary_findings, staff_isolation_findings
from app.services.staff_auth import install_attestation_keys
from tests.db_roles import role_url
from tests.factories import create_membership, create_university, create_user
from tests.test_d4d_concurrency import approve_new, interleave, session
from tests.test_migrations import _fresh_migrated_engine

APP = "unibridge_app"
STAFF = "unibridge_staff"
MAILER = "unibridge_mailer"
RUNTIME = (APP, STAFF, MAILER)


@dataclass
class World:
    url: str
    owner: AsyncEngine
    admin: User
    member: User
    other: User
    university_id: uuid.UUID
    domain_id: uuid.UUID
    domain: str
    membership_id: uuid.UUID
    other_membership_id: uuid.UUID
    address: str
    request_id: uuid.UUID
    code: str
    token: str

    @property
    def identity(self) -> str:
        return normalize_institutional_email(self.address).identity_hash

    @property
    def counter(self) -> str:
        return "unibridge_private.attempts_" + str(self.request_id).replace("-", "")


async def _issued(engine: AsyncEngine, request_id: uuid.UUID) -> tuple[str, str]:
    """The code and token a request's email carries (derived as the owner: test setup only)."""
    async with engine.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        row = (
            await conn.execute(
                text(
                    "SELECT unibridge_verification_code(secret) AS code, "
                    "unibridge_verification_token(secret) AS token "
                    "FROM verification_proofs WHERE request_id = :r"
                ),
                {"r": request_id},
            )
        ).one()
    return row.code, row.token


async def _build(engine: AsyncEngine) -> World:
    async with session(engine) as db:
        admin = await create_user(db, role=UserRole.ADMIN)
        member = await create_user(db)
        other = await create_user(db)
        uni = await create_university(db, domains=())
        name = f"atk-{uuid.uuid4().hex[:8]}.example.net"
        domain = await approve_new(db, admin, name, uni.id)
        membership = await create_membership(db, member, uni)
        other_membership = await create_membership(db, other, uni)
        await db.commit()
        address = f"casey@{name}"
        started = await verification.start_verification(
            db, member, membership.id, normalize_institutional_email(address)
        )
        await db.commit()
    code, token = await _issued(engine, started.verification_id)
    async with engine.begin() as conn:
        await install_attestation_keys(conn)
    async with engine.begin() as conn:  # from here on, the database is "deployed"
        await conn.execute(text("UPDATE unibridge_deployment SET deployed = true"))
    return World(
        url=make_url(engine.url).render_as_string(hide_password=False),
        owner=engine,
        admin=admin,
        member=member,
        other=other,
        university_id=uni.id,
        domain_id=domain.id,
        domain=name,
        membership_id=membership.id,
        other_membership_id=other_membership.id,
        address=address,
        request_id=started.verification_id,
        code=code,
        token=token,
    )


@pytest.fixture
async def world() -> AsyncIterator[World]:
    engine = await _fresh_migrated_engine()
    try:
        yield await _build(engine)
    finally:
        await engine.dispose()


async def attempt(world: World, role: str, *statements: str, **params: Any) -> str | None:
    """Run ``statements`` logged in as ``role`` and commit. Returns the refusal, or None."""
    engine = create_async_engine(role_url(world.url, role))
    try:
        async with engine.connect() as conn:
            transaction = await conn.begin()
            assert await conn.scalar(text("SELECT session_user")) == role
            try:
                for statement in statements:
                    await conn.execute(text(statement), params)
                await transaction.commit()
            except DBAPIError as exc:
                await transaction.rollback()
                return str(exc.orig)
            return None
    finally:
        await engine.dispose()


async def rows(
    world: World, role: str, sql: str, *, commit: bool = True, **params: Any
) -> list[Any]:
    """Rows of ``sql`` run as ``role``; committed, or rolled back (``commit=False``)."""
    engine = create_async_engine(role_url(world.url, role))
    try:
        async with engine.connect() as conn:
            transaction = await conn.begin()
            result = list((await conn.execute(text(sql), params)).all())
            if commit:
                await transaction.commit()
            else:
                await transaction.rollback()
            return result
    finally:
        await engine.dispose()


async def attempts(world: World) -> int:
    async with world.owner.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        row = (
            await conn.execute(text(f"SELECT last_value, is_called FROM {world.counter}"))  # noqa: S608
        ).one()
    return int(row.last_value) if row.is_called else 0


REDEEM = "SELECT * FROM unibridge_verification_redeem_code(:u, :r, :c)"
RELEASE = "SELECT * FROM unibridge_verification_release(:r, :a, :h)"
TRUSTED_INSERT = (
    "INSERT INTO membership_verifications (id, user_id, membership_id, university_id, method, "
    "domain, email_domain_id, scope, email_hash, verified_at, expires_at, state, source, "
    "relationship_at_verification) SELECT gen_random_uuid(), m.user_id, m.id, m.university_id, "
    "'institutional_email', :domain, :d, 'institution', :h, now(), now() + interval '1 year', "
    "'trusted', 'code_flow', m.relationship_type FROM university_memberships m WHERE m.id = :m"
)


def denied(message: str | None) -> bool:
    return message is not None and ("permission denied" in message or "must be owner" in message)


# --- Secrets: nothing a runtime role can read gives it a usable code --------------------------


@pytest.mark.parametrize("role", RUNTIME)
async def test_no_runtime_role_can_read_a_proof_or_its_code(world: World, role: str) -> None:
    for sql in (
        "SELECT * FROM verification_proofs",
        "SELECT * FROM verification_redemptions",
        "SELECT unibridge_verification_code(secret) FROM verification_proofs",
        "SELECT unibridge_verification_code('\\x00'::bytea)",
        "SELECT unibridge_verification_token('\\x00'::bytea)",
        f"SELECT last_value FROM {world.counter}",  # noqa: S608 - a test-built name
        f"SELECT setval('{world.counter}', 1, false)",
        f"SELECT nextval('{world.counter}')",
        f"DROP SEQUENCE {world.counter}",
        "CREATE SEQUENCE unibridge_private.forged",
    ):
        assert denied(await attempt(world, role, sql, r=world.request_id)), (role, sql)


async def test_issuing_returns_no_secret_and_requests_hold_none(world: World) -> None:
    issued = await rows(
        world,
        APP,
        "SELECT * FROM unibridge_verification_issue(:u, :m, :a, :h, :d, 30, 5)",
        u=world.member.id,
        m=world.membership_id,
        a=world.address,
        h=world.identity,
        d=world.domain_id,
    )
    assert len(issued) == 1 and set(issued[0]._fields) == {"verification_id", "expires_at"}
    columns = await rows(
        world,
        APP,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'verification_requests'",
    )
    names = {c.column_name for c in columns}
    assert not names & {"code_hash", "token_hash", "attempts", "secret"}


# --- Trust can't be manufactured with direct writes ---------------------------------------


@pytest.mark.parametrize("role", [APP, STAFF])
async def test_direct_writes_cant_manufacture_a_trusted_verification(
    world: World, role: str
) -> None:
    params = {
        "domain": world.domain,
        "d": world.domain_id,
        "h": world.identity,
        "m": world.membership_id,
        "r": world.request_id,
        "u": world.member.id,
    }
    for statements in (
        (TRUSTED_INSERT,),
        # A redemption the caller makes up, or consumes without having redeemed.
        (
            "INSERT INTO verification_redemptions (backend_pid, xact_id, request_id, user_id, "
            "membership_id, email_hash, email_domain) VALUES (pg_backend_pid(), "
            "pg_current_xact_id()::text::bigint, :r, :u, :m, :h, :domain)",
            TRUSTED_INSERT,
        ),
        (
            "SELECT unibridge_verification_consume(:u, :m, :h, :domain, :d, 'institution', NULL)",
            TRUSTED_INSERT,
        ),
        (TRUSTED_INSERT.replace("'trusted', 'code_flow'", "'pending_domain_review', 'code_flow'"),),
        ("UPDATE verification_requests SET verified_at = now() WHERE id = :r",),
        ("DELETE FROM verification_requests WHERE id = :r",),
        ("UPDATE verification_proofs SET max_attempts = 1000",),
        (
            "UPDATE university_memberships SET verification_state = 'trusted', "
            "verification_scope = 'institution', verified_at = now() WHERE id = :m",
        ),
    ):
        message = await attempt(world, role, *statements, **params)
        assert message is not None, (role, statements)
    async with world.owner.connect() as conn:
        assert (
            await conn.scalar(
                text("SELECT count(*) FROM membership_verifications WHERE membership_id = :m"),
                {"m": world.membership_id},
            )
            == 0
        )


async def test_a_redemption_admits_exactly_what_was_issued(world: World) -> None:
    """Redeemed for this member, membership, domain and address only: anything else is refused
    in the same transaction, and the redemption can't be used twice."""
    base = {
        "domain": world.domain,
        "d": world.domain_id,
        "h": world.identity,
        "m": world.membership_id,
        "u": world.member.id,
        "r": world.request_id,
        "c": world.code,
    }
    for changed in (
        {"h": "a" * 64},  # another address (e.g. to squat on someone else's)
        {"domain": "elsewhere.example.net"},
        {"m": world.other_membership_id},  # another member's affiliation
    ):
        message = await attempt(world, APP, REDEEM, TRUSTED_INSERT, **{**base, **changed})
        assert message is not None and ("redeemed" in message or "must match" in message)
    # Each failed attempt above rolled back, so the request is still pending and the code
    # (whose attempts counted) still works once more: the control.
    assert await attempt(world, APP, REDEEM, TRUSTED_INSERT, **base) is None
    # Single use: a second record needs a second redemption, and the code is spent.
    assert "redeemed" in (await attempt(world, APP, TRUSTED_INSERT, **base) or "")
    outcome = await rows(world, APP, REDEEM, u=world.member.id, r=world.request_id, c=world.code)
    assert outcome[0].outcome == "not_pending"
    token = await rows(
        world,
        APP,
        "SELECT * FROM unibridge_verification_redeem_token(:u, :t)",
        u=world.member.id,
        t=world.token,
    )
    assert token[0].outcome == "not_pending"


async def test_the_real_flow_works_with_the_public_credential(world: World) -> None:
    """Control: the application, logged in as unibridge_app, verifies with the emailed code."""
    engine = create_async_engine(role_url(world.url, APP))
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            member = await db.get(User, world.member.id)
            assert member is not None
            proof = verification.Proof(verification_id=world.request_id, code=world.code)
            out = await verification.complete_verification(db, member, proof)
            await db.commit()
            assert out.verification_status == "verified"
    finally:
        await engine.dispose()


async def test_a_trusted_membership_cache_must_match_its_record(world: World) -> None:
    await test_the_real_flow_works_with_the_public_credential(world)
    async with world.owner.connect() as conn:
        record = await conn.scalar(
            text("SELECT current_verification_id FROM university_memberships WHERE id = :m"),
            {"m": world.membership_id},
        )
    for sql, membership in (
        # Point another member's affiliation at this record.
        (
            "UPDATE university_memberships SET verification_state = 'trusted', "
            "verification_scope = 'institution', current_verification_id = :rec, "
            "verified_at = now() WHERE id = :m",
            world.other_membership_id,
        ),
        # Claim another address (squatting) or domain on the verified affiliation.
        (
            "UPDATE university_memberships SET verified_email_hash = repeat('a', 64) WHERE id = :m",
            world.membership_id,
        ),
        (
            "UPDATE university_memberships SET verified_domain = 'other.example.net' WHERE id = :m",
            world.membership_id,
        ),
    ):
        message = await attempt(world, APP, sql, rec=record, m=membership)
        assert message is not None and "must match" in message, sql


# --- Attempts: limited where the caller can't reach -----------------------------------------


async def test_rolled_back_guesses_still_count(world: World) -> None:
    wrong = f"{(int(world.code) + 1) % 1_000_000:06d}"
    for _ in range(5):
        outcome = await rows(
            world, APP, REDEEM, commit=False, u=world.member.id, r=world.request_id, c=wrong
        )
        assert outcome[0].outcome == "invalid_code"
    assert await attempts(world) == 5
    outcome = await rows(world, APP, REDEEM, u=world.member.id, r=world.request_id, c=world.code)
    assert outcome[0].outcome == "too_many_attempts"


async def test_a_brute_force_in_one_statement_stops_at_the_limit(world: World) -> None:
    guesses = [f"{(int(world.code) + i) % 1_000_000:06d}" for i in range(1, 40)] + [world.code]
    outcomes = await rows(
        world,
        APP,
        "SELECT r.outcome FROM unnest(CAST(:g AS text[])) WITH ORDINALITY AS g(code, n), "
        "LATERAL unibridge_verification_redeem_code(:u, :r, g.code) r ORDER BY g.n",
        commit=False,
        g=guesses,
        u=world.member.id,
        r=world.request_id,
    )
    assert "verified" not in {o.outcome for o in outcomes}
    assert await attempts(world) == len(guesses)  # every guess counted, rolled back or not


async def test_another_member_cant_redeem_or_spend_attempts(world: World) -> None:
    outcome = await rows(world, APP, REDEEM, u=world.other.id, r=world.request_id, c=world.code)
    assert outcome[0].outcome == "not_found"
    token = await rows(
        world,
        APP,
        "SELECT * FROM unibridge_verification_redeem_token(:u, :t)",
        u=world.other.id,
        t=world.token,
    )
    assert token[0].outcome == "not_found"
    assert await attempts(world) == 0


async def test_expiry_cant_be_extended_or_bypassed(world: World) -> None:
    for role in (APP, STAFF, MAILER):
        assert denied(
            await attempt(
                world,
                role,
                "UPDATE verification_requests SET expires_at = now() + interval '1 year' "
                "WHERE id = :r",
                r=world.request_id,
            )
        )
    async with world.owner.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        await conn.execute(
            text(
                "UPDATE verification_requests SET expires_at = now() - interval '1 second' "
                "WHERE id = :r"
            ),
            {"r": world.request_id},
        )
    outcome = await rows(world, APP, REDEEM, u=world.member.id, r=world.request_id, c=world.code)
    assert outcome[0].outcome == "not_pending"
    message = await attempt(
        world, MAILER, RELEASE, r=world.request_id, a=world.address, h=world.identity
    )
    assert message is not None and "no longer pending" in message


# --- Delivery: the code goes only to the address it was issued to ----------------------------


async def test_only_the_mailer_receives_a_code_and_only_for_the_bound_address(
    world: World,
) -> None:
    for role in (APP, STAFF):
        assert denied(
            await attempt(
                world, role, RELEASE, r=world.request_id, a=world.address, h=world.identity
            )
        )
    attacker = f"mallory@{world.domain}"
    attacker_identity = normalize_institutional_email(attacker).identity_hash
    for address, identity in (
        (attacker, attacker_identity),  # redirected to another mailbox at the same domain
        (attacker, world.identity),  # ... claiming the victim's identity
        (world.address, attacker_identity),  # the right mailbox, another identity
        ("casey@elsewhere.example.net", world.identity),
    ):
        message = await attempt(world, MAILER, RELEASE, r=world.request_id, a=address, h=identity)
        assert message is not None and "issued to" in message, address
    released = await rows(
        world, MAILER, RELEASE, r=world.request_id, a=world.address.upper(), h=world.identity
    )
    assert (released[0].code, released[0].token) == (world.code, world.token)


async def test_the_mailer_can_do_nothing_else(world: World) -> None:
    for sql in (
        REDEEM,
        "SELECT * FROM unibridge_verification_issue(:u, :m, 'x@y.z', :h, :r, 30, 5)",
        "SELECT * FROM verification_proofs",
        "UPDATE verification_requests SET verified_at = now()",
        "UPDATE university_memberships SET verification_state = NULL",
        "INSERT INTO email_outbox (id, category) VALUES (gen_random_uuid(), 'x')",
        "DELETE FROM email_outbox",
        "SELECT * FROM users",
        "SELECT * FROM staff_sessions",
        "UPDATE email_domains SET allow_subdomains = true",
    ):
        message = await attempt(
            world,
            MAILER,
            sql,
            u=world.member.id,
            r=world.request_id,
            c=world.code,
            m=world.membership_id,
            h=world.identity,
        )
        assert denied(message), sql


# --- Issuance is bound and limited ------------------------------------------------------------


ISSUE = "SELECT * FROM unibridge_verification_issue(:u, :m, :a, :h, :d, 30, 5)"


async def test_issuance_is_bound_to_the_member_domain_and_link(world: World) -> None:
    params = {
        "u": world.member.id,
        "m": world.membership_id,
        "a": world.address,
        "h": world.identity,
        "d": world.domain_id,
    }
    for changed, reason in (
        ({"u": world.other.id}, "no such membership"),  # someone else's affiliation
        ({"a": "casey@evil.example.net"}, "approved domain"),  # not the approved domain
        ({"a": f"casey@x{world.domain}"}, "approved domain"),  # suffix spoof
        ({"d": uuid.uuid4()}, "approved domain"),
        ({"a": "not an address"}, "malformed"),
        ({"h": "short"}, "malformed"),
    ):
        message = await attempt(world, APP, ISSUE, **{**params, **changed})
        assert message is not None and reason in message, changed


async def test_issuance_is_limited_where_the_caller_cant_reset_it(world: World) -> None:
    params = {
        "u": world.member.id,
        "m": world.membership_id,
        "a": world.address,
        "h": world.identity,
        "d": world.domain_id,
    }
    for _ in range(9):  # one was issued when the world was built
        assert await attempt(world, APP, ISSUE, **params) is None
    message = await attempt(world, APP, ISSUE, **params)
    assert message is not None and "too many" in message


async def test_while_paused_nothing_is_issued_released_or_redeemed(world: World) -> None:
    async with world.owner.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        await conn.execute(
            text(
                "INSERT INTO verification_control_events (id, paused, reason, actor_id, "
                "actor_role) VALUES (gen_random_uuid(), true, 'Fictional drill', :a, 'admin')"
            ),
            {"a": world.admin.id},
        )
    message = await attempt(
        world,
        APP,
        ISSUE,
        u=world.member.id,
        m=world.membership_id,
        a=world.address,
        h=world.identity,
        d=world.domain_id,
    )
    assert message is not None and "paused" in message
    message = await attempt(
        world, MAILER, RELEASE, r=world.request_id, a=world.address, h=world.identity
    )
    assert message is not None and "paused" in message
    outcome = await rows(world, APP, REDEEM, u=world.member.id, r=world.request_id, c=world.code)
    assert outcome[0].outcome == "paused"
    assert await attempts(world) == 0


# --- Deployment state can't be forged --------------------------------------------------------


@pytest.mark.parametrize("role", RUNTIME)
async def test_forged_settings_dont_make_a_deployed_database_a_test_one(
    world: World, role: str
) -> None:
    forged = await rows(
        world,
        role,
        "SELECT set_config('unibridge.deployed', 'off', true), "
        "set_config('unibridge.test_clock', 'on', true), unibridge_is_deployed() AS deployed",
        commit=False,
    )
    assert forged[0].deployed is True
    if role != MAILER:  # the mailer can't call the clock at all
        clock = await rows(
            world,
            role,
            "SELECT set_config('unibridge.deployed', 'off', true), "
            "set_config('unibridge.test_clock', 'on', true), "
            "unibridge_test_clock_allowed() AS allowed",
            commit=False,
        )
        assert clock[0].allowed is False
    for sql in (
        "UPDATE unibridge_deployment SET deployed = false",
        "DELETE FROM unibridge_deployment",
    ):
        assert denied(await attempt(world, role, sql))


async def test_a_demo_domain_cant_be_planted_with_forged_settings(world: World) -> None:
    message = await attempt(
        world,
        APP,
        "SELECT set_config('unibridge.deployed', 'off', true)",
        "INSERT INTO email_domains (id, domain, status, source, allow_subdomains, approved_at) "
        "VALUES (gen_random_uuid(), 'planted.example.net', 'approved', 'demo_seed', false, now())",
    )
    assert message is not None and "not allowed in a deployed database" in message


async def test_the_downgrade_refuses_a_deployed_database(world: World) -> None:
    from tests.test_migrations import _run_alembic

    with pytest.raises(RuntimeError, match="marked deployed"):
        async with world.owner.begin() as conn:
            await conn.run_sync(_run_alembic, "downgrade", "0016")


# --- The directory and domains ---------------------------------------------------------------


async def _staff_session(world: World, user: User | None, role: str | None) -> str:
    """A live staff session for ``user`` (made by the owner, as a passkey sign-in would)."""
    import hashlib
    import secrets

    token_hash = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    async with world.owner.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        if user is None:
            user_id = await conn.scalar(
                text(
                    "INSERT INTO users (email, email_canonical, password_hash, role, status, "
                    "age_confirmed_at, terms_accepted_at) VALUES (:e, :e, 'x', 'user', "
                    "'active', now(), now()) RETURNING id"
                ),
                {"e": f"mod-{uuid.uuid4().hex[:6]}@example.net"},
            )
            await conn.execute(
                text("SELECT unibridge_apply_staff_role(:u, :r, NULL)"),
                {"u": user_id, "r": role},
            )
        else:
            user_id = user.id
        await conn.execute(
            text(
                "INSERT INTO staff_sessions (id, user_id, token_hash, expires_at, step_up_at) "
                "VALUES (gen_random_uuid(), :u, :h, now() + interval '1 hour', now())"
            ),
            {"u": user_id, "h": token_hash},
        )
    return token_hash


GROUP = (
    "INSERT INTO institution_groups (id, name, kind) "
    "VALUES (gen_random_uuid(), 'Fictional Group', 'organization')"
)
RENAME = "UPDATE universities SET name = 'Renamed Fictional College' WHERE id = :uni"
PUBLISH = (
    "UPDATE universities SET publication_status = 'published', is_active = true WHERE id = :uni"
)


async def test_the_public_credential_cant_publish_or_change_trusted_records(world: World) -> None:
    for sql in (
        PUBLISH,
        RENAME,
        "DELETE FROM universities WHERE id = :uni",
        GROUP,
        "UPDATE email_domains SET allow_subdomains = true WHERE id = :d",
        "UPDATE email_domains SET status = 'revoked' WHERE id = :d",
        "UPDATE email_domain_institutions SET status = 'removed' WHERE domain_id = :d",
        "DELETE FROM email_domains WHERE id = :d",
    ):
        assert denied(await attempt(world, APP, sql, uni=world.university_id, d=world.domain_id))
    message = await attempt(
        world,
        APP,
        "INSERT INTO universities (id, name, slug, country, data_source, publication_status, "
        "is_active) VALUES (gen_random_uuid(), 'Fictional Planted U', :s, 'US', 'admin', "
        "'published', true)",
        s=f"planted-{uuid.uuid4().hex[:6]}",
    )
    assert message is not None and "members only suggest" in message
    async with session(world.owner) as db:
        elsewhere = (await create_university(db, domains=())).id
        await db.commit()
    message = await attempt(
        world,
        APP,
        "INSERT INTO email_domain_institutions (domain_id, university_id, scope, status) "
        "VALUES (:d, :uni, 'institution', 'approved')",
        d=world.domain_id,
        uni=elsewhere,
    )
    assert message is not None and "permission denied" not in message  # the trigger refuses


async def test_the_staff_credential_needs_an_administrator_for_the_directory(
    world: World,
) -> None:
    begin = "SELECT * FROM unibridge_staff_begin(:h)"
    for sql in (GROUP, RENAME):
        no_session = await attempt(world, STAFF, sql, uni=world.university_id)
        assert no_session is not None and "only an administrator" in no_session, sql
        moderator = await _staff_session(world, None, "moderator")
        as_moderator = await attempt(world, STAFF, begin, sql, h=moderator, uni=world.university_id)
        assert as_moderator is not None and "only an administrator" in as_moderator, sql
    admin = await _staff_session(world, world.admin, None)
    assert await attempt(world, STAFF, begin, GROUP, h=admin) is None  # control
    assert await attempt(world, STAFF, begin, RENAME, h=admin, uni=world.university_id) is None


# --- Rules, functions, roles and history can't be tampered with -------------------------------


@pytest.mark.parametrize("role", RUNTIME)
async def test_no_runtime_role_can_tamper_with_the_rules(world: World, role: str) -> None:
    for sql in (
        "ALTER TABLE membership_verifications DISABLE TRIGGER membership_verifications_redeemed",
        "DROP TRIGGER membership_verifications_redeemed ON membership_verifications",
        "ALTER TABLE universities DISABLE TRIGGER ALL",
        "CREATE OR REPLACE FUNCTION unibridge_verification_redeemed_check() RETURNS trigger "
        "LANGUAGE plpgsql AS 'BEGIN RETURN NEW; END'",
        "CREATE OR REPLACE FUNCTION unibridge_is_deployed() RETURNS boolean "
        "LANGUAGE sql AS 'SELECT false'",
        "ALTER FUNCTION unibridge_verification_release(uuid, text, text) OWNER TO " + role,
        "SET ROLE unibridge_owner",
        "SET ROLE unibridge_mailer" if role != MAILER else "SET ROLE unibridge_app",
        "CREATE SCHEMA forged",
        "CREATE TABLE forged (id int)",
        "UPDATE audit_logs SET action = 'x'",
        "DELETE FROM audit_logs",
        "UPDATE users SET role = 'admin' WHERE id = :u",
    ):
        message = await attempt(world, role, sql, u=world.member.id)
        assert message is not None, (role, sql)
    # Granting on: refused, or (for the mailer, which holds EXECUTE without grant option) a
    # warning that granted nothing.
    await attempt(
        world,
        role,
        "GRANT EXECUTE ON FUNCTION unibridge_verification_release(uuid, text, text) "
        "TO unibridge_app",
    )
    async with world.owner.connect() as conn:
        assert not await conn.scalar(
            text(
                "SELECT has_function_privilege('unibridge_app', "
                "'unibridge_verification_release(uuid, text, text)', 'EXECUTE')"
            )
        )


# --- Concurrency: one code, two confirmations ---------------------------------------------------


async def test_two_concurrent_confirmations_verify_once(world: World) -> None:
    proof = verification.Proof(verification_id=world.request_id, code=world.code)

    async def confirm(db: AsyncSession) -> Any:
        member = await db.get(User, world.member.id)
        assert member is not None
        return await verification.complete_verification(db, member, proof)

    # The application's own path (its sessions run as unibridge_app); interleave proves the
    # second confirmation waited on the first's lock.
    first, second = await interleave(world.owner, confirm, confirm)
    assert not isinstance(first, Exception)
    assert isinstance(second, Exception)
    async with world.owner.connect() as conn:
        count = await conn.scalar(
            text("SELECT count(*) FROM membership_verifications WHERE membership_id = :m"),
            {"m": world.membership_id},
        )
    assert count == 1


# --- The launch gate sees the boundary as it really is ----------------------------------------


async def _gate(world: World, role: str | None = APP) -> set[str]:
    engine = create_async_engine(role_url(world.url, role) if role else world.url)
    try:
        # As the deployed gate runs: logged in as the role, no shared-login role switch.
        async with AsyncSession(engine, info={"keep_role": True}) as db:
            return {f.category for f in await security_boundary_findings(db, deployed=True)}
    finally:
        await engine.dispose()


async def test_the_launch_gate_passes_the_migrated_boundary(world: World) -> None:
    assert await _gate(world, APP) == set()
    assert await _gate(world, STAFF) == set()
    assert staff_isolation_findings() == []


@pytest.mark.parametrize(
    ("tamper", "finding"),
    [
        (
            "GRANT UPDATE ON verification_requests TO unibridge_app",
            "runtime table privileges beyond the registry",
        ),
        (
            "GRANT SELECT ON verification_proofs TO unibridge_staff",
            "staff or verification secrets readable by a runtime role",
        ),
        (
            "ALTER TABLE membership_verifications "
            "DISABLE TRIGGER membership_verifications_redeemed",
            "security triggers disabled",
        ),
        ("DROP TRIGGER universities_guard ON universities", "security triggers missing"),
        (
            "GRANT EXECUTE ON FUNCTION unibridge_verification_release(uuid, text, text) "
            "TO unibridge_app",
            "security function EXECUTE grants differ from the registry",
        ),
        (
            "GRANT USAGE ON SCHEMA unibridge_private TO unibridge_app",
            "verification attempt counters usable by a runtime role",
        ),
        (
            "GRANT CREATE ON SCHEMA public TO unibridge_staff",
            "runtime roles that can create objects",
        ),
        (
            "ALTER FUNCTION unibridge_verification_issue(uuid, uuid, text, text, uuid, integer, "
            "integer) RESET search_path",
            "definer functions without a fixed search_path",
        ),
    ],
)
async def test_the_launch_gate_catches_a_weakened_boundary(
    world: World, tamper: str, finding: str
) -> None:
    async with world.owner.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        await conn.execute(text(tamper))
    assert finding in await _gate(world, APP)


async def test_the_launch_gate_refuses_a_privileged_connection(world: World) -> None:
    found = await _gate(world, None)  # the harness login: a superuser or the owner's member
    assert found & {"connected as a superuser", "connected as the schema owner or migrator"}
    found = await _gate(world, "unibridge_migrator")
    assert "connected as the schema owner or migrator" in found


async def test_the_launch_gate_flags_a_runtime_role_with_more_power(world: World) -> None:
    try:
        async with world.owner.begin() as conn:
            await conn.execute(text("GRANT unibridge_mailer TO unibridge_app"))
    except DBAPIError as exc:  # granting roles needs CREATEROLE / ADMIN on the test cluster
        pytest.skip(f"the test login can't grant roles here: {exc.orig}")
    try:
        assert "runtime roles that are members of another role" in await _gate(world, STAFF)
    finally:
        async with world.owner.begin() as conn:
            await conn.execute(text("REVOKE unibridge_mailer FROM unibridge_app"))


async def test_a_deployed_membership_select_still_works(world: World) -> None:
    """Sanity: the public role still reads what members need (affiliations, requests)."""
    found = await rows(
        world,
        APP,
        "SELECT m.id, r.id AS request FROM university_memberships m "
        "JOIN verification_requests r ON r.membership_id = m.id WHERE m.id = :m",
        m=world.membership_id,
    )
    assert found and found[0].request == world.request_id
