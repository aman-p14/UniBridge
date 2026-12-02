"""Security plan, stages A-B: the database boundary, attacked directly.

Every attack logs in **as** the real runtime role (``unibridge_app`` or ``unibridge_staff``, with
the test cluster's local passwords), never as the harness, against a freshly migrated database
marked *deployed*, as staging and production are. Each runs in its own transaction and commits,
so deferred checks fire too. Run on PostgreSQL 16 and 18.

Threat model (docs/UNIBRIDGE_PRODUCTION_SECURITY_CI_PLAN.md):

* a compromised **public** credential can do anything the public service may do, and nothing
  staff, owner or migration-level: no staff accounts, sessions or credentials, no trust
  decisions, no trigger or function changes, no escalation, no audit tampering;
* the **staff** credential alone, without a valid staff session, decides nothing; a moderator's
  session can't make an administrator's decision; a stale step-up can't either; staff writes
  can't name someone else as the actor;
* what the staff credential *can* still do is listed at the end and in the plan.

Fictional data only.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.enums import DomainEvidenceKind, EmailDomainSource, UserRole, VerificationState
from app.models.membership import UniversityMembership
from app.services import domains
from app.services.staff_auth import install_attestation_keys
from tests.db_roles import role_url
from tests.factories import create_university, create_user
from tests.test_d4d_concurrency import make_world, session
from tests.test_migrations import _fresh_migrated_engine

APP = "unibridge_app"
STAFF = "unibridge_staff"
REFUSED = (
    "permission denied",
    "must be owner",
    "only an administrator",
    "insufficient_privilege",
    "needs an authenticated staff actor",
    "need an authenticated staff actor",
    "administrators only",
    "recorded actor must be",
    "recorded role must be",
    "can't record a staff actor",
    "only staff",
    "roles change only",
    "never staff",
    "only lifts a restriction",
    "must match its current verification record",
    "needs an approved domain",
    "no valid staff session",
    "refused when deployed",
    "not allowed in a deployed database",
    "fresh step-up",
    "append-only",
    # Stage C.
    "not attested",
    "members only suggest",
    "only staff change institution records",
    "unknown or revoked passkey",
    "expired, used or unknown",
    "publishes, withdraws or removes",
    "restrict a staff account",
)


@dataclass
class Target:
    url: str
    owner: AsyncEngine
    admin_id: uuid.UUID
    moderator_id: uuid.UUID
    member_id: uuid.UUID
    university_id: uuid.UUID
    pending_domain_id: uuid.UUID
    suspended_membership_id: uuid.UUID
    suspended_record_id: uuid.UUID


async def _build(engine: AsyncEngine) -> Target:
    # A suspended trusted claim: verified through an approved domain, then the domain revoked.
    world = await make_world(engine, "priv")
    async with session(engine) as db:
        from app.services import verification

        await verification.complete_verification(db, world.member, world.pending)
        await db.commit()
        domain = await db.get(domains.EmailDomain, world.domain_id)
        assert domain is not None
        await domains.revoke_domain(db, domain, world.admin, "Fictional: compromised")
        await db.commit()
        membership = await db.get(UniversityMembership, world.membership_id)
        assert membership is not None
        assert membership.verification_state is VerificationState.SUSPENDED
        record_id = membership.current_verification_id
        assert record_id is not None
        moderator = await create_user(db, role=UserRole.MODERATOR)
        # A domain under review with institution-authored evidence: one admin step from approval.
        uni = await create_university(db, domains=())
        pending = await domains.discover_domain(
            db,
            f"pending-{uuid.uuid4().hex[:6]}.example.net",
            source=EmailDomainSource.STAFF,
            university_id=uni.id,
            actor=world.admin,
        )
        await domains.start_review(db, pending, world.admin)
        await domains.add_evidence(
            db,
            pending,
            world.admin,
            kind=DomainEvidenceKind.STUDENT_IT_DOCUMENTATION,
            reference=f"https://it.{pending.domain}/email",
            captured_at=datetime.now(UTC),
            university_id=uni.id,
        )
        await db.commit()
        target = Target(
            url="",
            owner=engine,
            admin_id=world.admin.id,
            moderator_id=moderator.id,
            member_id=world.member.id,
            university_id=uni.id,
            pending_domain_id=pending.id,
            suspended_membership_id=world.membership_id,
            suspended_record_id=record_id,
        )
    async with engine.begin() as conn:  # stage C: the staff service's key, as installed by CLI
        await install_attestation_keys(conn)
    async with engine.begin() as conn:  # from here on, the database is "deployed"
        await conn.execute(text("UPDATE unibridge_deployment SET deployed = true"))
    return target


@pytest.fixture
async def target() -> AsyncIterator[Target]:
    engine = await _fresh_migrated_engine()
    try:
        built = await _build(engine)
        built.url = make_url(engine.url).render_as_string(hide_password=False)
        yield built
    finally:
        await engine.dispose()


async def attempt(target: Target, role: str, *statements: str, **params: Any) -> str | None:
    """Run ``statements`` logged in as ``role`` and commit. Returns the refusal, or None."""
    engine = create_async_engine(role_url(target.url, role))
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


def refused(message: str | None) -> bool:
    return message is not None and any(reason in message for reason in REFUSED)


async def staff_session(target: Target, user_id: uuid.UUID, *, stale: bool = False) -> str:
    """A staff session as stage C will issue after passkey sign-in (made here by the owner,
    since a deployed database refuses development sessions). Returns its token hash."""
    token_hash = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    async with target.owner.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        await conn.execute(
            text(
                "INSERT INTO staff_sessions (id, user_id, token_hash, expires_at, step_up_at) "
                "VALUES (gen_random_uuid(), :u, :h, now() + interval '1 hour', "
                "now() - CASE WHEN :stale THEN interval '6 minutes' ELSE interval '0' END)"
            ),
            {"u": user_id, "h": token_hash, "stale": stale},
        )
    return token_hash


BEGIN = "SELECT * FROM unibridge_staff_begin(:h)"
APPROVE = "UPDATE email_domains SET status = 'approved', approved_at = now() WHERE id = :d"
RESTORE_RECORD = "UPDATE membership_verifications SET state = 'trusted' WHERE id = :r"
RESTORE_CACHE = "UPDATE university_memberships SET verification_state = 'trusted' WHERE id = :m"


# --- The roles themselves ---------------------------------------------------------------------


async def test_runtime_roles_have_no_power_beyond_their_grants(target: Target) -> None:
    async with target.owner.connect() as conn:
        roles = (
            await conn.execute(
                text(
                    "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, "
                    "rolreplication FROM pg_roles WHERE rolname = ANY(:r)"
                ),
                {"r": [APP, STAFF, "unibridge_maintenance", "unibridge_migrator"]},
            )
        ).all()
        assert len(roles) == 4
        assert all(not any(row[1:]) for row in roles), roles
        owned = await conn.scalar(
            text(
                "SELECT count(*) FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace "
                "AND pg_get_userbyid(c.relowner) <> 'unibridge_owner'"
            )
        )
        assert owned == 0
        for role in (APP, STAFF, "unibridge_maintenance"):
            assert not await conn.scalar(
                text("SELECT has_schema_privilege(:r, 'public', 'CREATE')"), {"r": role}
            )
            assert not await conn.scalar(
                text("SELECT has_database_privilege(:r, current_database(), 'CREATE, TEMP')"),
                {"r": role},
            )
            memberships = await conn.scalar(
                text(
                    "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member "
                    "WHERE r.rolname = :r"
                ),
                {"r": role},
            )
            assert memberships == 0, role
        # Every definer function: owned by the owner, fixed search_path, no EXECUTE for PUBLIC.
        definers = (
            await conn.execute(
                text(
                    "SELECT p.oid::regprocedure::text, pg_get_userbyid(p.proowner), "
                    "array_to_string(p.proconfig, ','), "
                    "has_function_privilege('public', p.oid, 'EXECUTE') "
                    "FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace "
                    "AND p.prosecdef"
                )
            )
        ).all()
        assert definers
        for name, owner, config, public in definers:
            assert owner == "unibridge_owner", name
            assert config == "search_path=pg_catalog, pg_temp", name
            assert not public, name


# --- A compromised public credential ----------------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        # Promote an account to staff.
        "UPDATE users SET role = 'admin' WHERE id = :a",
        "INSERT INTO staff_grants (user_id, role) VALUES (:a, 'admin')",
        "SELECT unibridge_set_staff_role(:a, 'admin')",
        "SELECT unibridge_apply_staff_role(:a, 'admin', NULL)",
        "SELECT unibridge_seed_staff_role(:a, 'admin')",
        # Read or alter staff credentials and sessions; create a session.
        "SELECT * FROM staff_sessions",
        "SELECT * FROM staff_grants",
        "SELECT * FROM staff_action_contexts",
        "INSERT INTO staff_sessions (id, user_id, token_hash, expires_at, step_up_at) "
        "VALUES (gen_random_uuid(), :a, repeat('a', 64), now() + interval '1 day', now())",
        "SELECT unibridge_staff_dev_session(:a, repeat('b', 64))",
        "SELECT * FROM unibridge_staff_begin(repeat('c', 64))",
        "INSERT INTO staff_action_contexts (backend_pid, xact_id, user_id, role, step_up) "
        "VALUES (pg_backend_pid(), pg_current_xact_id()::text::bigint, :a, 'admin', true)",
        # Forge trust decisions, with or without the old setting.
        APPROVE,
        "SELECT set_config('unibridge.actor_role', 'admin', true); " + APPROVE,
        RESTORE_RECORD,
        RESTORE_CACHE,
        "SELECT unibridge_seed_begin()",
        "INSERT INTO verification_control_events (paused, reason) VALUES (false, 'x')",
        # Disable triggers, change protected functions, shadow names.
        "ALTER TABLE email_domains DISABLE TRIGGER ALL",
        "DROP TRIGGER email_domains_transition ON email_domains",
        "CREATE OR REPLACE FUNCTION unibridge_actor_may_decide_trust() RETURNS boolean "
        "LANGUAGE sql AS $$ SELECT true $$",
        "ALTER FUNCTION unibridge_staff_begin(text) OWNER TO unibridge_app",
        "CREATE TEMP TABLE staff_action_contexts (x int)",
        "CREATE SCHEMA shadow",
        "CREATE TABLE public.shadow (x int)",
        # Escalate.
        "SET ROLE unibridge_staff",
        "SET ROLE unibridge_owner",
        "SET SESSION AUTHORIZATION unibridge_owner",
        "ALTER ROLE unibridge_app SUPERUSER",
        "ALTER ROLE unibridge_app CREATEROLE",
        "GRANT unibridge_owner TO unibridge_app",
        "CREATE ROLE intruder",
        "DO $$ BEGIN EXECUTE format('ALTER DATABASE %I SET unibridge.actor_role = "
        "''admin''', current_database());END $$",
        # Tamper with audit history.
        "UPDATE audit_logs SET action = 'x'",
        "DELETE FROM audit_logs",
        "UPDATE email_domain_events SET reason = 'x'",
        "DELETE FROM email_domain_evidence",
        "DELETE FROM verification_control_events",
        "DELETE FROM staff_grant_events",
        "TRUNCATE audit_logs",
    ],
)
async def test_a_public_credential_cant(target: Target, statement: str) -> None:
    params = {
        "a": target.member_id,
        "d": target.pending_domain_id,
        "r": target.suspended_record_id,
        "m": target.suspended_membership_id,
    }
    parts = [part for part in statement.split("; ") if part]
    used = {k: v for k, v in params.items() if any(f":{k}" in p for p in parts)}
    outcome = await attempt(target, APP, *parts, **used)
    assert refused(outcome), outcome


async def test_a_public_credential_cant_forge_a_code_flow_trust_for_an_unapproved_domain(
    target: Target,
) -> None:
    outcome = await attempt(
        target,
        APP,
        "INSERT INTO membership_verifications (id, user_id, membership_id, university_id, "
        "email_domain_id, verified_at, method, domain, state, scope, source, email_hash) "
        "SELECT gen_random_uuid(), m.user_id, m.id, :u, :d, now(), 'institutional_email', "
        "'pending.example.net', 'trusted', 'institution', 'code_flow', repeat('e', 64) "
        "FROM university_memberships m WHERE m.id = :m",
        u=target.university_id,
        d=target.pending_domain_id,
        m=target.suspended_membership_id,
    )
    assert refused(outcome), outcome


async def test_the_public_credential_still_does_member_work(target: Target) -> None:
    """Control: ordinary member writes still work for the public role."""
    outcome = await attempt(
        target,
        APP,
        "UPDATE student_profiles SET bio = 'Fictional bio' WHERE user_id = :a",
        "INSERT INTO audit_logs (action, actor_id, actor_role) VALUES ('x', :a, 'user')",
        a=target.member_id,
    )
    assert outcome is None


# --- The staff credential ----------------------------------------------------------------------


async def test_the_staff_credential_alone_decides_nothing(target: Target) -> None:
    for attempt_ in (
        (APPROVE,),
        (RESTORE_RECORD,),
        ("SELECT set_config('unibridge.actor_role', 'admin', true)", APPROVE),
        ("SELECT * FROM unibridge_staff_begin(repeat('f', 64))", APPROVE),  # forged token
        ("SELECT unibridge_staff_dev_session(:a, repeat('d', 64))",),  # deployed: refused
        ("UPDATE users SET role = 'admin' WHERE id = :m",),
        ("UPDATE users SET status = 'suspended' WHERE id = :m",),
        ("SELECT unibridge_set_staff_role(:m, 'admin')",),
        ("INSERT INTO verification_control_events (paused, reason) VALUES (true, 'x')",),
    ):
        outcome = await attempt(
            target,
            STAFF,
            *attempt_,
            **{
                k: v
                for k, v in {
                    "d": target.pending_domain_id,
                    "r": target.suspended_record_id,
                    "a": target.admin_id,
                    "m": target.member_id,
                }.items()
                if any(f":{k}" in s for s in attempt_)
            },
        )
        assert refused(outcome), (attempt_, outcome)


async def test_a_moderator_session_cant_make_an_administrators_decision(target: Target) -> None:
    token = await staff_session(target, target.moderator_id)
    for statements, extra in (
        ((BEGIN, APPROVE), {"d": target.pending_domain_id}),
        ((BEGIN, RESTORE_RECORD), {"r": target.suspended_record_id}),
        ((BEGIN, "SELECT unibridge_set_staff_role(:m, 'admin')"), {"m": target.member_id}),
        (
            (
                BEGIN,
                "INSERT INTO verification_control_events (paused, reason, actor_id, "
                "actor_role) VALUES (true, 'x', :mod, 'moderator')",
            ),
            {"mod": target.moderator_id},
        ),
    ):
        outcome = await attempt(target, STAFF, *statements, h=token, **extra)
        assert refused(outcome), (statements, outcome)


async def test_a_stale_step_up_cant_decide(target: Target) -> None:
    token = await staff_session(target, target.admin_id, stale=True)
    outcome = await attempt(target, STAFF, BEGIN, APPROVE, h=token, d=target.pending_domain_id)
    assert refused(outcome), outcome


async def test_staff_writes_cant_name_someone_else(target: Target) -> None:
    token = await staff_session(target, target.moderator_id)
    for statement in (
        "INSERT INTO audit_logs (action, actor_id, actor_role) VALUES ('x', :other, 'moderator')",
        "INSERT INTO audit_logs (action, actor_id, actor_role) VALUES ('x', :me, 'admin')",
        "INSERT INTO email_domain_events (domain_id, event, actor_id, actor_role) "
        "VALUES (:d, 'note', :other, 'admin')",
    ):
        outcome = await attempt(
            target,
            STAFF,
            BEGIN,
            statement,
            h=token,
            **{
                k: v
                for k, v in {
                    "other": target.admin_id,
                    "me": target.moderator_id,
                    "d": target.pending_domain_id,
                }.items()
                if f":{k}" in statement
            },
        )
        assert refused(outcome), (statement, outcome)


async def test_the_staff_credential_cant_change_the_database_itself(target: Target) -> None:
    for statement in (
        "ALTER TABLE email_domains DISABLE TRIGGER ALL",
        "CREATE OR REPLACE FUNCTION unibridge_staff_actor() RETURNS TABLE "
        "(user_id uuid, role text, step_up boolean) LANGUAGE sql AS $$ SELECT NULL::uuid, "
        "'admin', true $$",
        "SET ROLE unibridge_owner",
        "ALTER ROLE unibridge_staff SUPERUSER",
        "CREATE TEMP TABLE x (y int)",
        "UPDATE staff_sessions SET step_up_at = now()",
        "INSERT INTO staff_grants (user_id, role) VALUES (gen_random_uuid(), 'admin')",
        "DELETE FROM audit_logs",
        "DELETE FROM staff_grant_events",
        "UPDATE unibridge_deployment SET deployed = false",
    ):
        outcome = await attempt(target, STAFF, statement)
        assert refused(outcome), (statement, outcome)


async def test_a_valid_admin_session_with_a_fresh_step_up_can_decide(target: Target) -> None:
    """Control: the boundary isn't simply closed. A real administrator decides, and the
    database records who."""
    token = await staff_session(target, target.admin_id)
    outcome = await attempt(target, STAFF, BEGIN, APPROVE, h=token, d=target.pending_domain_id)
    assert outcome is None
    async with session(target.owner) as db:
        status = await db.scalar(
            select(domains.EmailDomain.status).where(
                domains.EmailDomain.id == target.pending_domain_id
            )
        )
        assert status.value == "approved"


async def test_search_path_tricks_dont_reach_definer_functions(target: Target) -> None:
    token = await staff_session(target, target.moderator_id)
    # The caller's search_path can't steer a definer function (fixed search_path, qualified
    # names), and no runtime role can create anything to steer it to.
    outcome = await attempt(
        target,
        STAFF,
        "SET LOCAL search_path = pg_temp, public",
        BEGIN,
        # Fails at run time (an invalid cast) unless the context is exactly this moderator.
        "SELECT coalesce((SELECT CASE WHEN role = 'moderator' THEN '1' END "
        "FROM unibridge_staff_actor()), 'no context')::int",
        h=token,
    )
    assert outcome is None
    assert refused(
        await attempt(
            target,
            STAFF,
            "CREATE FUNCTION pg_temp.now() RETURNS int LANGUAGE sql AS $$ SELECT 1 $$",
        )
    )


async def test_the_development_shortcuts_are_closed_when_deployed(target: Target) -> None:
    for role in (APP, STAFF):
        assert refused(await attempt(target, role, "SELECT unibridge_seed_begin()"))
        assert refused(
            await attempt(
                target, role, "SELECT unibridge_seed_staff_role(:m, 'admin')", m=target.member_id
            )
        )
    assert refused(
        await attempt(
            target,
            STAFF,
            "SELECT unibridge_staff_dev_session(:a, repeat('a', 64))",
            a=target.admin_id,
        )
    )


# --- Stage C: passkeys, attestation and the directory ------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM staff_credentials",
        "SELECT * FROM staff_challenges",
        "SELECT * FROM staff_enrollments",
        "SELECT * FROM staff_auth_events",
        "SELECT * FROM staff_attestation_keys",
        "SELECT * FROM unibridge_staff_challenge_open('sign_in', :a, NULL)",
        "SELECT unibridge_staff_session_close(repeat('a', 64))",
        "SELECT unibridge_staff_mac_ok('v1', 'x', 'y')",
        "UPDATE staff_sessions SET step_up_at = now()",
        "INSERT INTO staff_credentials (id, user_id, credential_id, public_key) "
        "VALUES (gen_random_uuid(), :a, '\\x01', '\\x02')",
        # Directory: members only suggest unpublished institutions.
        "INSERT INTO universities (id, slug, name, data_source, is_active, publication_status, "
        "published_at) VALUES (gen_random_uuid(), 'forged-u', 'Forged University', 'admin', true, "
        "'published', now())",
        "UPDATE universities SET name = 'Renamed'",
        "DELETE FROM universities",
        "INSERT INTO majors (id, name, slug) VALUES (gen_random_uuid(), 'Forged', 'forged')",
        "INSERT INTO institution_groups (id, name, kind) VALUES (gen_random_uuid(), 'F', 'system')",
        "UPDATE directory_import_runs SET status = 'applied'",
    ],
)
async def test_a_public_credential_cant_touch_passkeys_or_the_directory(
    target: Target, statement: str
) -> None:
    params = {"a": target.admin_id} if ":a" in statement else {}
    outcome = await attempt(target, APP, statement, **params)
    assert refused(outcome), outcome


async def test_a_member_suggestion_is_still_allowed(target: Target) -> None:
    """Control: the one directory write members make."""
    outcome = await attempt(
        target,
        APP,
        "INSERT INTO universities (id, slug, name, data_source, is_active) VALUES "
        "(gen_random_uuid(), 'suggested-u', 'Suggested University', 'user_submitted', false)",
    )
    assert outcome is None


async def _credential(target: Target, user_id: uuid.UUID) -> bytes:
    credential = secrets.token_bytes(32)
    async with target.owner.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        await conn.execute(
            text(
                "INSERT INTO staff_credentials (id, user_id, credential_id, public_key) "
                "VALUES (gen_random_uuid(), :u, :c, '\\x00')"
            ),
            {"u": user_id, "c": credential},
        )
    return credential


async def _challenge(target: Target, user_id: uuid.UUID) -> uuid.UUID:
    """As the staff credential could: open a sign-in challenge (not secret, single use)."""
    engine = create_async_engine(role_url(target.url, STAFF))
    try:
        async with engine.begin() as conn:
            return await conn.scalar(
                text(
                    "SELECT challenge_id FROM unibridge_staff_challenge_open('sign_in', :u, NULL)"
                ),
                {"u": user_id},
            )
    finally:
        await engine.dispose()


def _mac(key: bytes, *fields: str) -> str:
    return hmac.new(key, "|".join(fields).encode(), hashlib.sha256).hexdigest()


SIGN_IN = "SELECT unibridge_staff_sign_in(:c, :cred, :n, :t, :x, :v, :m)"


async def test_a_stolen_staff_credential_cant_mint_a_session(target: Target) -> None:
    """Everything a database credential can see or do, except the staff service's attestation
    key: a real challenge, a real passkey id, a counter that moves forward. No session."""
    credential = await _credential(target, target.admin_id)
    challenge = await _challenge(target, target.admin_id)
    token_hash, csrf_hash = "a" * 64, "b" * 64
    fields = ("sign_in", str(challenge), credential.hex(), "1", token_hash, csrf_hash)
    for version, mac in (
        ("v1", "0" * 64),  # no key: a guess
        ("v1", _mac(b"a-key-the-attacker-made-up-0000000", *fields)),  # a made-up key
        ("v1", _mac(b"", *fields)),
        ("v9", _mac(b"x" * 32, *fields)),  # an unknown version
    ):
        outcome = await attempt(
            target,
            STAFF,
            SIGN_IN,
            c=challenge,
            cred=credential,
            n=1,
            t=token_hash,
            x=csrf_hash,
            v=version,
            m=mac,
        )
        assert refused(outcome) and "not attested" in str(outcome), outcome


async def test_the_attestation_is_the_only_missing_piece(target: Target) -> None:
    """Control for the test above: with the staff service's key (which only it holds), the same
    call opens a session, once (the challenge is then used)."""
    from app.core.config import get_settings
    from app.services.staff_auth import parse_attestation_keys

    version, key = parse_attestation_keys(get_settings().staff_attestation_keys)[0]
    credential = await _credential(target, target.admin_id)
    challenge = await _challenge(target, target.admin_id)
    token_hash, csrf_hash = secrets.token_hex(32), secrets.token_hex(32)
    mac = _mac(key, "sign_in", str(challenge), credential.hex(), "1", token_hash, csrf_hash)
    params = dict(c=challenge, cred=credential, n=1, t=token_hash, x=csrf_hash, v=version, m=mac)
    assert await attempt(target, STAFF, SIGN_IN, **params) is None
    replay = await attempt(target, STAFF, SIGN_IN, **{**params, "t": secrets.token_hex(32)})
    assert refused(replay), replay  # a new token can't reuse the challenge (and the MAC differs)


async def test_a_stolen_staff_credential_cant_step_up_or_enroll(target: Target) -> None:
    token = await staff_session(target, target.admin_id, stale=True)
    credential = await _credential(target, target.admin_id)
    for statement, params in (
        (
            "SELECT unibridge_staff_step_up(gen_random_uuid(), :cred, 5, :t, 'v1', :m)",
            {"cred": credential, "t": token, "m": "0" * 64},
        ),
        (
            "SELECT unibridge_staff_credential_add(:t, gen_random_uuid(), :cred, '\\x01', 0, "
            "NULL, NULL, 'v1', :m)",
            {"cred": secrets.token_bytes(32), "t": "c" * 64, "m": "0" * 64},
        ),
        ("UPDATE staff_sessions SET step_up_at = now() WHERE token_hash = :t", {"t": token}),
        ("SELECT * FROM staff_sessions", {}),
        ("SELECT * FROM staff_attestation_keys", {}),
        (
            "INSERT INTO staff_enrollments (id, user_id, token_hash, expires_at) VALUES "
            "(gen_random_uuid(), :a, repeat('d', 64), now() + interval '1 day')",
            {"a": target.admin_id},
        ),
    ):
        outcome = await attempt(target, STAFF, statement, **params)
        assert refused(outcome), (statement, outcome)


async def test_a_moderator_session_cant_restrict_an_administrator(target: Target) -> None:
    token = await staff_session(target, target.moderator_id)
    outcome = await attempt(
        target,
        STAFF,
        BEGIN,
        "UPDATE users SET status = 'suspended' WHERE id = :a",
        h=token,
        a=target.admin_id,
    )
    assert refused(outcome), outcome


async def test_publication_needs_an_administrator_with_a_fresh_step_up(target: Target) -> None:
    moderator = await staff_session(target, target.moderator_id)
    stale_admin = await staff_session(target, target.admin_id, stale=True)
    publish = "UPDATE universities SET is_active = false WHERE id = :u"
    for token in (moderator, stale_admin):
        outcome = await attempt(target, STAFF, BEGIN, publish, h=token, u=target.university_id)
        assert refused(outcome), outcome
    fresh = await staff_session(target, target.admin_id)
    assert await attempt(target, STAFF, BEGIN, publish, h=fresh, u=target.university_id) is None
