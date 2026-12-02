"""Who may make a trust decision, as the database sees it (D4a, revised for the security plan's
stage B).

Before stage B this was a session setting (``unibridge.actor_role``) the application set and the
triggers believed, which anyone able to run SQL as the application could forge. Now authority
needs the **staff database role** and a **staff action context** that only
``unibridge_staff_begin`` creates, from a valid staff session of a user with an active staff
grant. These tests pin the same properties the setting had to have, for the replacement:
transaction scope, no leakage through pooled connections, clearing on rollback and failure, only
an exact administrator context counting, the seed path only off deployed databases, nothing from
request input; plus that the old setting now counts for nothing.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.enums import UserRole
from app.core.exceptions import ForbiddenError
from app.services import domains, staff_context
from app.services.production_data import security_setting_findings
from tests.conftest import TEST_DATABASE_URL, ClientFactory
from tests.factories import arranged_by_owner, create_user
from tests.helpers_universities import API
from tests.test_d4a_admin_domains import make_world

MAY = "SELECT unibridge_actor_may_decide_trust()"
PID = "SELECT pg_backend_pid()"


async def open_context(conn: AsyncConnection | AsyncSession, user_id: uuid.UUID) -> None:
    """As the staff service would: become the staff role, open a (development) staff session and
    establish its user as the acting staff member for this transaction."""
    token_hash = hashlib.sha256(secrets.token_bytes(16)).hexdigest()
    await conn.execute(text("SET LOCAL ROLE unibridge_staff"))
    await conn.execute(
        text("SELECT unibridge_staff_dev_session(:u, :h)"), {"u": user_id, "h": token_hash}
    )
    await conn.execute(text("SELECT * FROM unibridge_staff_begin(:h)"), {"h": token_hash})


@pytest.fixture
async def one_connection(engine: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    """A pool of exactly one connection, so every transaction reuses the same backend."""
    pooled = create_async_engine(TEST_DATABASE_URL, pool_size=1, max_overflow=0)
    try:
        yield pooled
    finally:
        await pooled.dispose()


@pytest.fixture
async def staff_pair(one_connection: AsyncEngine) -> AsyncIterator[tuple[uuid.UUID, uuid.UUID]]:
    """A committed administrator and moderator (removed afterwards)."""
    sessions = async_sessionmaker(one_connection, expire_on_commit=False)
    async with sessions() as db:
        tag = uuid.uuid4().hex[:8]
        admin = await create_user(db, role=UserRole.ADMIN, email=f"role.admin.{tag}@unibridge.org")
        moderator = await create_user(
            db, role=UserRole.MODERATOR, email=f"role.mod.{tag}@unibridge.org"
        )
        await db.commit()
    try:
        yield admin.id, moderator.id
    finally:
        async with sessions() as db:
            for table in ("user_preferences", "student_profiles"):
                await db.execute(
                    text(f"DELETE FROM {table} WHERE user_id IN (:a, :m)"),  # noqa: S608
                    {"a": admin.id, "m": moderator.id},
                )
            await db.execute(
                text("DELETE FROM users WHERE id IN (:a, :m)"), {"a": admin.id, "m": moderator.id}
            )
            await db.commit()


async def test_the_context_lasts_one_transaction_on_a_reused_connection(
    one_connection: AsyncEngine, staff_pair: tuple[uuid.UUID, uuid.UUID]
) -> None:
    admin_id, _ = staff_pair
    async with one_connection.connect() as conn, conn.begin():
        pid = await conn.scalar(text(PID))
        await open_context(conn, admin_id)
        assert await conn.scalar(text(MAY)) is True
    # The same pooled backend, the next "request", as the staff role again.
    async with one_connection.connect() as conn, conn.begin():
        assert await conn.scalar(text(PID)) == pid
        await conn.execute(text("SET LOCAL ROLE unibridge_staff"))
        assert await conn.scalar(text(MAY)) is False


@pytest.mark.parametrize("ending", ["rollback", "error", "savepoint"])
async def test_rollback_and_failure_clear_the_context(
    one_connection: AsyncEngine, staff_pair: tuple[uuid.UUID, uuid.UUID], ending: str
) -> None:
    admin_id, _ = staff_pair
    async with one_connection.connect() as conn:
        if ending == "savepoint":
            async with conn.begin():
                await conn.execute(text("SET LOCAL ROLE unibridge_staff"))
                nested = await conn.begin_nested()
                await open_context(conn, admin_id)
                await nested.rollback()
                assert await conn.scalar(text(MAY)) is False
            return
        transaction = await conn.begin()
        await open_context(conn, admin_id)
        if ending == "error":
            with pytest.raises(Exception, match="division by zero"):
                await conn.execute(text("SELECT 1 / 0"))
        await transaction.rollback()
    async with one_connection.connect() as conn, conn.begin():
        await conn.execute(text("SET LOCAL ROLE unibridge_staff"))
        assert await conn.scalar(text(MAY)) is False


async def test_an_admin_request_leaves_nothing_for_the_next_user(
    one_connection: AsyncEngine, staff_pair: tuple[uuid.UUID, uuid.UUID]
) -> None:
    """Through the real service path: an administrator's decision commits, then a moderator's
    transaction on the same pooled connection has no administrator authority."""
    admin_id, moderator_id = staff_pair
    sessions = async_sessionmaker(one_connection, expire_on_commit=False)
    async with sessions() as db:
        admin = await db.get(domains.User, admin_id)
        assert admin is not None
        await staff_context.begin(db, admin)
        assert await db.scalar(text(MAY)) is True
        await db.commit()
    async with sessions() as db:
        assert await db.scalar(text(MAY)) is False  # inherited nothing
        moderator = await db.get(domains.User, moderator_id)
        assert moderator is not None
        await staff_context.begin(db, moderator)
        assert await db.scalar(text("SELECT role FROM unibridge_staff_actor()")) == "moderator"
        assert await db.scalar(text(MAY)) is False
        await db.rollback()


@pytest.mark.parametrize(
    "value",
    ["admin", "Admin", "seed", "moderator", "system", "", "admin;"],
)
@pytest.mark.parametrize("role", ["unibridge_app", "unibridge_staff"])
async def test_the_old_setting_counts_for_nothing(db: AsyncSession, value: str, role: str) -> None:
    """Forging ``unibridge.actor_role`` (and ``unibridge.deployed``) authorizes nothing, from
    either runtime role."""
    await db.execute(text(f"SET LOCAL ROLE {role}"))
    await db.execute(text("SELECT set_config('unibridge.actor_role', :v, true)"), {"v": value})
    await db.execute(text("SELECT set_config('unibridge.deployed', 'off', true)"))
    assert await db.scalar(text(MAY)) is False


async def test_only_an_administrator_context_with_a_fresh_step_up_counts(db: AsyncSession) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    moderator = await create_user(db, role=UserRole.MODERATOR)
    member = await create_user(db)
    async with db.begin_nested():
        await open_context(db, moderator.id)
        assert await db.scalar(text(MAY)) is False
    async with db.begin_nested():
        await open_context(db, admin.id)
        assert await db.scalar(text(MAY)) is True
        # The same context, viewed by the public role: no authority.
        await db.execute(text("SET LOCAL ROLE unibridge_app"))
        assert await db.scalar(text(MAY)) is False
    async with db.begin_nested():
        token_hash = hashlib.sha256(b"stale").hexdigest()
        await db.execute(text("SET LOCAL ROLE unibridge_staff"))
        await db.execute(
            text("SELECT unibridge_staff_dev_session(:u, :h)"), {"u": admin.id, "h": token_hash}
        )
        async with arranged_by_owner(db):  # the step-up is now older than five minutes
            await db.execute(
                text(
                    "UPDATE staff_sessions SET step_up_at = now() - interval '6 minutes' "
                    "WHERE token_hash = :h"
                ),
                {"h": token_hash},
            )
        await db.execute(text("SET LOCAL ROLE unibridge_staff"))
        row = (
            await db.execute(text("SELECT * FROM unibridge_staff_begin(:h)"), {"h": token_hash})
        ).one()
        assert row.step_up is False
        assert await db.scalar(text(MAY)) is False
    with pytest.raises(DBAPIError, match="not a staff member"):
        async with db.begin_nested():
            await open_context(db, member.id)


async def test_the_seed_context_works_only_off_deployed_databases(db: AsyncSession) -> None:
    async with db.begin_nested():
        await db.execute(text("SELECT unibridge_seed_begin()"))  # as the public role
        assert await db.scalar(text(MAY)) is True
    async with arranged_by_owner(db):
        await db.execute(text("UPDATE unibridge_deployment SET deployed = true"))
    with pytest.raises(DBAPIError, match="not allowed in a deployed database"):
        async with db.begin_nested():
            await db.execute(text("SELECT unibridge_seed_begin()"))
    with pytest.raises(DBAPIError, match="refused when deployed"):
        async with db.begin_nested():
            await db.execute(text("SET LOCAL ROLE unibridge_staff"))
            await db.execute(
                text("SELECT unibridge_staff_dev_session(:u, :h)"),
                {"u": uuid.uuid4(), "h": "0" * 64},
            )


async def test_request_input_never_sets_authority(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """Headers, query parameters and body fields named like the old setting are ignored: a
    moderator stays a moderator and an admin-only decision is refused before the service runs."""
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


async def test_a_member_never_gets_a_staff_context(db: AsyncSession) -> None:
    member = await create_user(db)
    await domains.act_as(db, member)  # no seed: no context at all
    assert await db.scalar(text(MAY)) is False
    with pytest.raises(ForbiddenError):  # the application refuses first
        await staff_context.begin(db, member)
    with pytest.raises(DBAPIError, match="not a staff member"):  # and the database regardless
        async with db.begin_nested():
            await open_context(db, member.id)


async def test_persistent_defaults_are_refused_or_flagged(db: AsyncSession) -> None:
    """``ALTER ROLE ... SET`` of an authorization setting is still flagged by the launch gate,
    even though the settings no longer authorize anything (defense in depth)."""
    await db.execute(text("RESET ROLE"))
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
