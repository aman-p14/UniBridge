"""Test-clock security (D4d, hardened in security plan stage D2). ``unibridge_test_clock_allowed()``
relaxes only the verification-date and recorded-relationship rules, and only when all three
hold: the transaction set ``unibridge.test_clock`` to exactly 'on', the owner-written deployment
marker (``unibridge_deployment``) says *not deployed*, and the database is named like a
disposable test database.

Stage D2 removed the ``unibridge.deployed`` session setting: no setting, connection option or
default decides whether a database is deployed. These tests try forged settings (SET and
connection options), persistent defaults, a missing marker, direct writes to the marker by the
runtime roles, production-named databases, and the launch gate's view of each."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine

from app.services.production_data import security_setting_findings
from tests.conftest import TEST_DATABASE_URL, ensure_database
from tests.test_migrations import _run_alembic, prepare_database

BACKEND = Path(__file__).resolve().parents[1]
CLOCK_CHANGE = "change only with a new verification"


async def _production_named_url() -> str:
    url = make_url(TEST_DATABASE_URL).set(database="unibridge_clockguard")
    rendered = url.render_as_string(hide_password=False)
    await ensure_database(rendered)
    return rendered


@pytest.fixture
async def production_named() -> AsyncIterator[str]:
    """A disposable, migrated database named like a production one (no test/e2e suffix)."""
    url = await _production_named_url()
    engine = create_async_engine(url)
    try:
        await prepare_database(engine)
        async with engine.begin() as conn:
            await conn.run_sync(_run_alembic, "upgrade", "head")
        async with engine.begin() as conn:
            await _seed_membership(conn)
        yield url
    finally:
        await engine.dispose()


async def _seed_membership(conn: AsyncConnection) -> None:
    user_id = await conn.scalar(
        text(
            "INSERT INTO users (email, email_canonical, password_hash, role, status, "
            "age_confirmed_at, terms_accepted_at) VALUES ('c@example.net', 'c@example.net', 'x', "
            "'user', 'active', now(), now()) RETURNING id"
        )
    )
    uni_id = await conn.scalar(
        text(
            "INSERT INTO universities (id, name, slug, country, data_source, publication_status, "
            "is_active) VALUES (gen_random_uuid(), 'Fictional Guard College', "
            "'fictional-guard-college', 'US', 'admin', 'draft', false) RETURNING id"
        )
    )
    await conn.execute(
        text(
            "INSERT INTO university_memberships (id, user_id, university_id, relationship_type, "
            "is_primary, is_public, is_transfer, verified_at, verification_expires_at, "
            "verification_method, verified_domain, verification_state, verification_scope, "
            "verification_relationship) VALUES (gen_random_uuid(), :u, :n, 'alumni', true, true, "
            "false, now() - interval '2 years', now() - interval '1 year', "
            "'institutional_email', 'guard.example.net', 'trusted', 'institution', 'enrolled')"
        ),
        {"u": user_id, "n": uni_id},
    )


EXTEND = "UPDATE university_memberships SET verification_expires_at = now() + interval '10 years'"


async def _attempt_extension(engine: AsyncEngine, *settings: str) -> str | None:
    """Try to push a membership's verification expiry into the future (the 'extend trust' attack)
    after running ``settings``; returns the database's refusal message, or None if it worked."""
    async with engine.connect() as conn:
        tx = await conn.begin()
        try:
            for statement in settings:
                await conn.execute(text(statement))
            await conn.execute(text(EXTEND))
        except DBAPIError as exc:
            await tx.rollback()
            return str(exc.orig)
        await tx.rollback()
        return None


# --- On a production-named database: forging the markers achieves nothing -------------------------


async def test_a_plain_connection_cant_extend_a_verification(production_named: str) -> None:
    engine = create_async_engine(production_named)
    try:
        refusal = await _attempt_extension(engine)
        assert refusal is not None and CLOCK_CHANGE in refusal
    finally:
        await engine.dispose()


async def test_forging_the_old_settings_with_set_is_refused(
    production_named: str,
) -> None:
    engine = create_async_engine(production_named)
    try:
        for scope in ("LOCAL", "SESSION"):
            refusal = await _attempt_extension(
                engine,
                f"SET {scope} unibridge.test_clock = 'on'",
                f"SET {scope} unibridge.deployed = 'off'",
            )
            assert refusal is not None and CLOCK_CHANGE in refusal, scope
    finally:
        await engine.dispose()


async def test_forging_the_old_settings_as_connection_options_is_refused(
    production_named: str,
) -> None:
    """As if someone put ``-c unibridge.test_clock=on -c unibridge.deployed=off`` in
    DATABASE_URL."""
    engine = create_async_engine(
        production_named,
        connect_args={
            "server_settings": {"unibridge.test_clock": "on", "unibridge.deployed": "off"}
        },
    )
    try:
        refusal = await _attempt_extension(engine)
        assert refusal is not None and CLOCK_CHANGE in refusal
    finally:
        await engine.dispose()


async def test_a_production_named_database_marked_not_deployed_still_refuses(
    production_named: str,
) -> None:
    """Even if its operator wrongly marked it not deployed, a database that isn't named like a
    test database never runs the clock."""
    engine = create_async_engine(production_named)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE unibridge_deployment SET deployed = false"))
        try:
            refusal = await _attempt_extension(engine, "SET LOCAL unibridge.test_clock = 'on'")
            assert refusal is not None and CLOCK_CHANGE in refusal
        finally:
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE unibridge_deployment SET deployed = true"))
    finally:
        await engine.dispose()


# --- The launch gate (deployed readiness and check_production_data) ------------------------------


async def _findings(engine: AsyncEngine, *, deployed: bool = True) -> set[str]:
    async with AsyncSession(engine) as db:
        return {f.category for f in await security_setting_findings(db, deployed=deployed)}


async def test_the_launch_gate_passes_a_clean_deployed_connection(production_named: str) -> None:
    engine = create_async_engine(production_named)
    try:
        assert await _findings(engine) == set()
    finally:
        await engine.dispose()


async def test_the_launch_gate_flags_a_preset_clock_and_an_unmarked_database(
    production_named: str,
) -> None:
    preset = create_async_engine(
        production_named,
        connect_args={"server_settings": {"unibridge.test_clock": "on"}},
    )
    plain = create_async_engine(production_named)
    try:
        assert "authorization settings already set on a new connection" in await _findings(preset)
        async with plain.begin() as conn:
            await conn.execute(text("UPDATE unibridge_deployment SET deployed = false"))
        try:
            assert "deployed database not marked deployed" in await _findings(plain)
        finally:
            async with plain.begin() as conn:
                await conn.execute(text("UPDATE unibridge_deployment SET deployed = true"))
    finally:
        await preset.dispose()
        await plain.dispose()


async def test_a_persistent_database_default_for_the_clock_is_refused_or_flagged(
    production_named: str,
) -> None:
    engine = create_async_engine(production_named)
    try:
        async with engine.connect() as conn:
            tx = await conn.begin()
            try:
                await conn.execute(
                    text("ALTER DATABASE unibridge_clockguard SET unibridge.test_clock = 'on'")
                )
                await tx.commit()
            except DBAPIError as exc:
                await tx.rollback()
                assert "permission denied" in str(exc.orig)
                return
        try:
            fresh = create_async_engine(production_named)
            try:
                found = await _findings(fresh)
                assert "database or role defaults for authorization settings" in found
                # Even with a persistent default, the clock stays off on this database.
                refusal = await _attempt_extension(fresh)
                assert refusal is not None and CLOCK_CHANGE in refusal
            finally:
                await fresh.dispose()
        finally:
            async with engine.begin() as conn:
                await conn.execute(
                    text("ALTER DATABASE unibridge_clockguard RESET unibridge.test_clock")
                )
    finally:
        await engine.dispose()


async def test_the_launch_gate_refuses_a_test_named_deployed_database(db: AsyncSession) -> None:
    await db.execute(text("SELECT set_config('unibridge.test_clock', '', true)"))
    found = {f.category for f in await security_setting_findings(db, deployed=True)}
    assert "deployed database named like a test database" in found
    # The test database is marked not deployed, which the gate also reports.
    assert "deployed database not marked deployed" in found


# --- On the test database: the exact setting, and the owner's marker -----------------------------


@pytest.mark.parametrize(
    ("test_clock", "forged_deployed", "allowed"),
    [
        ("on", None, True),  # the test harness (control)
        ("on", "on", True),  # the old setting means nothing any more, either way
        ("on", "off", True),
        ("ON", None, False),
        ("true", None, False),
        ("1", None, False),
        (" on", None, False),
        ("", None, False),
    ],
)
async def test_the_clock_requires_the_exact_setting(
    db: AsyncSession, test_clock: str, forged_deployed: str | None, allowed: bool
) -> None:
    await db.execute(text("SELECT set_config('unibridge.test_clock', :c, true)"), {"c": test_clock})
    if forged_deployed is not None:
        await db.execute(
            text("SELECT set_config('unibridge.deployed', :d, true)"), {"d": forged_deployed}
        )
    assert await db.scalar(text("SELECT unibridge_test_clock_allowed()")) is allowed


@pytest.mark.parametrize("marker", ["deployed", "missing"])
async def test_a_deployed_or_unmarked_database_never_runs_the_clock(
    db: AsyncSession, marker: str
) -> None:
    """The owner marks a database deployed, or the marker row is gone (fails closed): forged
    settings change nothing."""
    from tests.factories import arranged_by_owner

    async with arranged_by_owner(db):
        if marker == "deployed":
            await db.execute(text("UPDATE unibridge_deployment SET deployed = true"))
        else:
            await db.execute(text("DELETE FROM unibridge_deployment"))
    await db.execute(
        text(
            "SELECT set_config('unibridge.test_clock', 'on', true), "
            "set_config('unibridge.deployed', 'off', true)"
        )
    )
    assert await db.scalar(text("SELECT unibridge_is_deployed()")) is True
    assert await db.scalar(text("SELECT unibridge_test_clock_allowed()")) is False


@pytest.mark.parametrize("role", ["unibridge_app", "unibridge_staff", "unibridge_mailer"])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE unibridge_deployment SET deployed = false",
        "DELETE FROM unibridge_deployment",
        "INSERT INTO unibridge_deployment (id, deployed) VALUES (2, false)",
        "TRUNCATE unibridge_deployment",
        "ALTER TABLE unibridge_deployment DISABLE TRIGGER ALL",
        "CREATE OR REPLACE FUNCTION unibridge_is_deployed() RETURNS boolean "
        "LANGUAGE sql AS 'SELECT false'",
        "CREATE FUNCTION pg_temp.unibridge_is_deployed() RETURNS boolean "
        "LANGUAGE sql AS 'SELECT false'",
    ],
)
async def test_no_runtime_role_can_change_the_marker(
    db: AsyncSession, role: str, statement: str
) -> None:
    with pytest.raises(DBAPIError, match=r"permission denied|must be owner"):
        async with db.begin_nested():
            await db.execute(text(f"SET LOCAL ROLE {role}"))
            await db.execute(text(statement))


async def test_the_clock_never_bypasses_the_trust_state_rule(db: AsyncSession) -> None:
    """Even where the clock is allowed, making a record trusted still needs an administrator's
    acting role: the clock relaxes dates and the recorded relationship, nothing else."""
    from tests.factories import create_university, create_user
    from tests.test_d2_trust import legacy

    user = await create_user(db)
    uni = await create_university(db, domains=())
    _, record = await legacy(db, user, uni)
    await db.execute(text("SELECT set_config('unibridge.actor_role', '', true)"))
    assert await db.scalar(text("SELECT unibridge_test_clock_allowed()")) is True
    with pytest.raises(DBAPIError, match="only an administrator"):
        async with db.begin_nested():
            await db.execute(
                text("UPDATE membership_verifications SET state = 'trusted' WHERE id = :r"),
                {"r": record.id},
            )


def test_no_application_code_sets_the_clock() -> None:
    """Only the test harness and the E2E helper set it; the application never does."""
    offenders = []
    for path in (BACKEND / "app").rglob("*.py"):
        source = path.read_text()
        # privileges.py only grants EXECUTE on the clock's check function (stage A).
        # verification_proof.py only calls the check function (stage D1).
        allowed = ("membership.py", "production_data.py", "privileges.py", "verification_proof.py")
        if "test_clock" in source and path.name not in allowed:
            offenders.append(str(path))
        if "set_config('unibridge.test_clock'" in source or "unibridge.test_clock =" in source:
            offenders.append(f"{path} sets it")
    assert offenders == []
