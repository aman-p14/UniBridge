"""D4a security review: the database acting role (``unibridge.actor_role``).

What it is: defense in depth against application bugs. The service sets it per transaction from
the authenticated user's stored role; the triggers refuse trust decisions without ``admin``.
What it isn't: authentication. Anyone who can run arbitrary SQL as the application role can set
it (or, as table owner, disable the triggers): see the D4 plan's residual assumptions.

These tests pin the properties it does need: transaction scope, no leakage through pooled
connections, clearing on rollback and failure, failing closed on any unexpected value, never
coming from request input, and no persistent default.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.enums import UserRole
from app.services import domains
from app.services.production_data import security_setting_findings
from tests.conftest import TEST_DATABASE_URL, ClientFactory
from tests.factories import create_user
from tests.helpers_universities import API
from tests.test_d4a_admin_domains import make_world

ROLE = "SELECT current_setting('unibridge.actor_role', true)"
MAY = "SELECT unibridge_actor_may_decide_trust()"
PID = "SELECT pg_backend_pid()"


@pytest.fixture
async def one_connection(engine: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    """A pool of exactly one connection, so every transaction reuses the same backend."""
    pooled = create_async_engine(TEST_DATABASE_URL, pool_size=1, max_overflow=0)
    try:
        yield pooled
    finally:
        await pooled.dispose()


async def test_the_role_lasts_one_transaction_on_a_reused_connection(
    one_connection: AsyncEngine,
) -> None:
    async with one_connection.connect() as conn, conn.begin():
        pid = await conn.scalar(text(PID))
        await conn.execute(text("SELECT set_config('unibridge.actor_role', 'admin', true)"))
        assert await conn.scalar(text(MAY)) is True
    # The same pooled backend, the next "request".
    async with one_connection.connect() as conn, conn.begin():
        assert await conn.scalar(text(PID)) == pid
        assert (await conn.scalar(text(ROLE))) in (None, "")
        assert await conn.scalar(text(MAY)) is False


@pytest.mark.parametrize("ending", ["rollback", "error", "savepoint"])
async def test_rollback_and_failure_clear_the_role(
    one_connection: AsyncEngine, ending: str
) -> None:
    async with one_connection.connect() as conn:
        if ending == "savepoint":
            async with conn.begin():
                nested = await conn.begin_nested()
                await conn.execute(text("SELECT set_config('unibridge.actor_role', 'admin', true)"))
                await nested.rollback()
                assert await conn.scalar(text(MAY)) is False
            return
        transaction = await conn.begin()
        await conn.execute(text("SELECT set_config('unibridge.actor_role', 'admin', true)"))
        if ending == "error":
            with pytest.raises(Exception, match="division by zero"):
                await conn.execute(text("SELECT 1 / 0"))
        await transaction.rollback()
    async with one_connection.connect() as conn, conn.begin():
        assert await conn.scalar(text(MAY)) is False


async def test_an_admin_request_leaves_nothing_for_the_next_user(
    one_connection: AsyncEngine,
) -> None:
    """Through the real service path and session factory: an administrator's decision commits,
    then a moderator's transaction on the same pooled connection has no administrator role."""
    sessions = async_sessionmaker(one_connection, expire_on_commit=False)
    async with sessions() as db:
        admin = await create_user(db, role=UserRole.ADMIN, email="role.admin@unibridge.org")
        moderator = await create_user(db, role=UserRole.MODERATOR, email="role.mod@unibridge.org")
        await db.commit()
    try:
        async with sessions() as db:
            await domains.act_as(db, admin)
            assert await db.scalar(text(MAY)) is True
            await db.commit()
        async with sessions() as db:
            assert await db.scalar(text(MAY)) is False  # inherited nothing
            await domains.act_as(db, moderator)
            assert await db.scalar(text(ROLE)) == "moderator"
            assert await db.scalar(text(MAY)) is False
            await db.rollback()
    finally:
        async with sessions() as db:
            await db.execute(
                text("DELETE FROM user_preferences WHERE user_id IN (:a, :m)"),
                {"a": admin.id, "m": moderator.id},
            )
            await db.execute(
                text("DELETE FROM student_profiles WHERE user_id IN (:a, :m)"),
                {"a": admin.id, "m": moderator.id},
            )
            await db.execute(
                text("DELETE FROM users WHERE id IN (:a, :m)"), {"a": admin.id, "m": moderator.id}
            )
            await db.commit()


@pytest.mark.parametrize(
    ("value", "allowed"),
    [
        ("admin", True),
        ("Admin", False),
        ("ADMIN", False),
        (" admin", False),
        ("admin ", False),
        ("administrator", False),
        ("admin;", False),
        ("moderator", False),
        ("user", False),
        ("system", False),
        ("", False),
        ("seed", True),  # only off deployed connections (next test)
    ],
)
async def test_only_the_exact_admin_value_counts(
    db: AsyncSession, value: str, allowed: bool
) -> None:
    await db.execute(text("SELECT set_config('unibridge.actor_role', :v, true)"), {"v": value})
    assert await db.scalar(text(MAY)) is allowed


async def test_seed_never_counts_on_a_deployed_connection(db: AsyncSession) -> None:
    await db.execute(text("SELECT set_config('unibridge.actor_role', 'seed', true)"))
    await db.execute(text("SELECT set_config('unibridge.deployed', 'on', true)"))
    assert await db.scalar(text(MAY)) is False


async def test_request_input_never_sets_the_role(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """Headers, query parameters and body fields named like the setting are ignored: a moderator
    stays a moderator and an admin-only decision is refused before the service runs."""
    world = await make_world(db)
    client = await make_client(world.moderator)
    response = await client.post(
        f"{API}/admin/email-domains/{world.domain.id}/approve",
        params={"actor_role": "admin", "unibridge.actor_role": "admin"},
        headers={"X-Actor-Role": "admin", "X-Unibridge-Actor-Role": "admin"},
        json={"actor_role": "admin", "role": "admin"},
    )
    assert response.status_code == 403
    listed = await client.get(
        f"{API}/admin/email-domains/{world.domain.id}", headers={"X-Actor-Role": "admin"}
    )
    assert listed.status_code == 200 and listed.json()["status"] == "pending_review"


async def test_the_service_sets_the_role_from_the_stored_user_role(db: AsyncSession) -> None:
    member = await create_user(db)
    await domains.act_as(db, member)
    assert await db.scalar(text(ROLE)) == "user"
    assert await db.scalar(text(MAY)) is False


async def test_persistent_defaults_are_refused_or_flagged(db: AsyncSession) -> None:
    """``ALTER ROLE ... SET unibridge.actor_role`` would make every transaction look like an
    administrator. PostgreSQL 15+ refuses it to a non-superuser application role (even the
    database owner). A superuser can set one (the postgres:16 image used in CI creates
    POSTGRES_USER as a superuser): the launch gate and deployed readiness must then flag it.
    (ALTER ROLE is transactional: the test's rollback undoes it.)"""
    from sqlalchemy.exc import DBAPIError

    # Start from a clean connection: the test harness's D4d test clock is itself flagged.
    await db.execute(text("SELECT set_config('unibridge.test_clock', '', true)"))
    assert await security_setting_findings(db) == []
    superuser = await db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"))
    statement = "ALTER ROLE current_user SET unibridge.actor_role = 'admin'"
    if not superuser:
        with pytest.raises(DBAPIError, match="permission denied to set parameter"):
            async with db.begin_nested():
                await db.execute(text(statement))
        return
    await db.execute(text(statement))
    categories = {f.category for f in await security_setting_findings(db)}
    assert "database or role defaults for authorization settings" in categories


async def test_a_value_present_at_transaction_start_is_flagged(db: AsyncSession) -> None:
    """E.g. ``-c unibridge.actor_role=admin`` in DATABASE_URL (simulated with a session SET,
    reverted with the test's transaction)."""
    await db.execute(text("SET unibridge.actor_role = 'admin'"))
    categories = {f.category for f in await security_setting_findings(db)}
    assert "authorization settings already set on a new connection" in categories
