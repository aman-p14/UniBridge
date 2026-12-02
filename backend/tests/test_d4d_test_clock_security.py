"""D4d test-clock security review. ``unibridge_test_clock_allowed()`` relaxes only the
verification-date and recorded-relationship rules, and only on a disposable test database with
both markers explicitly set. These tests try realistic misconfigurations and bypasses: forged
settings (SET and connection options), malformed and missing markers, deployed connections,
production-named databases, persistent defaults, and the launch gate's view of each.

What they can't show (and the review documents): any role that can run arbitrary SQL can set the
two markers, so the markers are not a security boundary on their own; on a test-named database
such a role could use the clock. Deployed databases must not be named like test databases (the
launch gate checks), and only privilege separation (pre-staging) removes the residual risk."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine

from app.db.session import deployed_connect_args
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


async def test_forging_both_markers_with_set_is_refused_on_a_non_test_database(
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


async def test_forging_both_markers_as_connection_options_is_refused(production_named: str) -> None:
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


async def test_a_deployed_connection_that_forges_the_clock_is_refused(
    production_named: str,
) -> None:
    engine = create_async_engine(production_named, connect_args=deployed_connect_args(True))
    try:
        for statements in (
            ("SET LOCAL unibridge.test_clock = 'on'",),
            ("SET LOCAL unibridge.test_clock = 'on'", "SET LOCAL unibridge.deployed = 'off'"),
        ):
            refusal = await _attempt_extension(engine, *statements)
            assert refusal is not None and CLOCK_CHANGE in refusal, statements
    finally:
        await engine.dispose()


# --- The launch gate (deployed readiness and check_production_data) ------------------------------


async def _findings(engine: AsyncEngine, *, deployed: bool = True) -> set[str]:
    async with AsyncSession(engine) as db:
        return {f.category for f in await security_setting_findings(db, deployed=deployed)}


async def test_the_launch_gate_passes_a_clean_deployed_connection(production_named: str) -> None:
    engine = create_async_engine(production_named, connect_args=deployed_connect_args(True))
    try:
        assert await _findings(engine) == set()
    finally:
        await engine.dispose()


async def test_the_launch_gate_flags_a_preset_clock_and_a_missing_marker(
    production_named: str,
) -> None:
    preset = create_async_engine(
        production_named,
        connect_args={
            "server_settings": {"unibridge.deployed": "on", "unibridge.test_clock": "on"}
        },
    )
    unmarked = create_async_engine(production_named)  # a deployed app that lost its marker
    try:
        assert "authorization settings already set on a new connection" in await _findings(preset)
        assert "deployed connection without its deployed marker" in await _findings(unmarked)
    finally:
        await preset.dispose()
        await unmarked.dispose()


async def test_a_persistent_database_default_for_the_clock_is_refused_or_flagged(
    production_named: str,
) -> None:
    engine = create_async_engine(production_named, connect_args=deployed_connect_args(True))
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
            fresh = create_async_engine(production_named, connect_args=deployed_connect_args(True))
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
    await db.execute(text("SELECT set_config('unibridge.deployed', 'on', true)"))
    found = {f.category for f in await security_setting_findings(db, deployed=True)}
    assert "deployed database named like a test database" in found


# --- On the test database: every condition must hold exactly ------------------------------------


@pytest.mark.parametrize(
    ("test_clock", "deployed", "allowed"),
    [
        ("on", "off", True),  # the test harness (control)
        ("on", "on", False),  # a deployed connection
        ("on", "", False),  # marker missing
        ("on", "ON", False),
        ("on", "true", False),
        ("on", " off", False),
        ("on", "Off", False),
        ("ON", "off", False),
        ("true", "off", False),
        ("1", "off", False),
        ("", "off", False),
    ],
)
async def test_the_clock_requires_exact_markers(
    db: AsyncSession, test_clock: str, deployed: str, allowed: bool
) -> None:
    await db.execute(
        text(
            "SELECT set_config('unibridge.test_clock', :c, true), "
            "set_config('unibridge.deployed', :d, true)"
        ),
        {"c": test_clock, "d": deployed},
    )
    assert await db.scalar(text("SELECT unibridge_test_clock_allowed()")) is allowed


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
        allowed = ("membership.py", "production_data.py", "privileges.py")
        if "test_clock" in source and path.name not in allowed:
            offenders.append(str(path))
        if "set_config('unibridge.test_clock'" in source or "unibridge.test_clock =" in source:
            offenders.append(f"{path} sets it")
    assert offenders == []
