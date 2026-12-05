"""Test harness.

* A dedicated PostgreSQL database (``TEST_DATABASE_URL``, default ``unibridge_test``) is created
  if missing and its schema rebuilt once per session from the models. Migrations are checked
  separately by ``test_migrations.py``.
* Every test runs inside one outer transaction that is rolled back afterwards. Each HTTP request
  gets its *own* ``AsyncSession`` bound to that connection (like production), using SAVEPOINTs,
  so a route that forgets ``await db.commit()`` loses its writes, and tests catch it.
* ``db`` is a session for arranging data and asserting on it. After requests change rows, call
  ``db.expire_all()`` (or query with fresh statements) before asserting.
* Use ``make_client(user)`` for an authenticated client (session cookie + CSRF header) and
  ``client`` for an anonymous one.

Run against a private database (e.g. when several test runs execute concurrently):
    TEST_DATABASE_URL=postgresql+asyncpg://unibridge:unibridge@localhost:5432/ub_test_x pytest
"""

from __future__ import annotations

import os

_TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_test",
)
# Configure the app for tests *before* importing anything from it.
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": _TEST_DB_URL,
        "TEST_DATABASE_URL": _TEST_DB_URL,
        "SECRET_KEY": "test-secret-key-for-automated-tests-only-0123456789",
        "ARGON2_TIME_COST": "1",
        "ARGON2_MEMORY_COST": "8192",
        "ARGON2_PARALLELISM": "1",
        "EMAIL_BACKEND": "none",
        "RUN_EMAIL_WORKER": "false",
        "ENABLE_DEV_ENDPOINTS": "true",
        "LOG_JSON": "false",
        "LOG_LEVEL": "WARNING",
        "FRONTEND_URL": "http://localhost:3000",
        "CORS_ORIGINS": "http://localhost:3000",
        # Security plan, stage A: the suite runs with the public runtime role's privileges.
        "DATABASE_ROLE": "unibridge_app",
        # Stage C: fictional, test-only staff passkey settings.
        "STAFF_ATTESTATION_KEYS": "v1:dGVzdC1vbmx5LXN0YWZmLWF0dGVzdGF0aW9uLWtleTAx",
        "STAFF_RP_ID": "localhost",
        "STAFF_ORIGINS": "http://localhost:3000",
    }
)

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    create_async_engine,
)

import app.models  # noqa: E402
from app.core import rate_limit  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.enums import UserRole  # noqa: E402
from app.db import privileges  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db, has_uncommitted_writes  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.sessions import create_session  # noqa: E402
from app.services.staff_auth import install_attestation_keys  # noqa: E402
from tests.db_roles import DATABASE_SQL, ensure_test_roles, split_sql  # noqa: E402

TEST_DATABASE_URL = _TEST_DB_URL
BASE_URL = "http://testserver"


async def ensure_database(url: str) -> None:
    """Create the database named in ``url`` if it doesn't exist (role needs CREATEDB)."""
    target = make_url(url)
    admin = create_async_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": target.database},
            )
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    finally:
        await admin.dispose()


async def build_schema(target: AsyncEngine) -> None:
    """The schema as production has it: owned by unibridge_owner, runtime roles granted exactly
    what app.db.privileges lists, and marked not deployed (a disposable test database)."""
    async with target.begin() as conn:
        await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        await conn.execute(text("DROP SCHEMA IF EXISTS unibridge_private CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        for statement in split_sql(DATABASE_SQL):
            await conn.exec_driver_sql(statement)
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        await conn.execute(text("SET LOCAL ROLE unibridge_owner"))
        await conn.run_sync(Base.metadata.create_all)
        tables = list(
            (
                await conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                )
            ).scalars()
        )
        for statement in privileges.statements(tables):
            await conn.exec_driver_sql(statement)
        await conn.execute(
            text(
                "INSERT INTO unibridge_deployment (id, deployed) VALUES (1, false) "
                "ON CONFLICT (id) DO UPDATE SET deployed = false"
            )
        )
        # Stage C: the staff service's attestation key, installed as the migration identity
        # installs it (the test settings hold the same key).
        await install_attestation_keys(conn)


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    await ensure_database(TEST_DATABASE_URL)
    await ensure_test_roles(TEST_DATABASE_URL)
    test_engine = create_async_engine(TEST_DATABASE_URL, pool_size=5, max_overflow=5)
    await build_schema(test_engine)
    yield test_engine
    await test_engine.dispose()


@pytest.fixture
async def connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    async with engine.connect() as conn:
        outer = await conn.begin()
        # D4d: tests backdate verifications to simulate expiry. The database refuses changing a
        # verification's dates without a new verification, except on a disposable test database
        # its owner marked not deployed, with the transaction-local test clock set explicitly
        # (app.models.membership; stage D2). Tests of that rule turn it off themselves.
        await conn.execute(text("SELECT set_config('unibridge.test_clock', 'on', true)"))
        await conn.execute(text("SET LOCAL ROLE unibridge_app"))
        try:
            yield conn
        finally:
            await outer.rollback()


def _session(conn: AsyncConnection) -> AsyncSession:
    return AsyncSession(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)


@pytest.fixture(autouse=True)
def _rate_limits_in_test_transaction(connection: AsyncConnection) -> Iterator[None]:
    """Rate-limit counters commit in their own session; in tests bind it to the per-test
    transaction (as a SAVEPOINT) so counters roll back with everything else."""

    def counter_session() -> AsyncSession:
        session = _session(connection)
        session.sync_session.info["keep_role"] = True  # don't reset the request's role
        return session

    rate_limit.session_factory = counter_session
    try:
        yield
    finally:
        rate_limit.session_factory = None


@pytest.fixture
async def db(connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    session = _session(connection)
    try:
        yield session
    finally:
        await session.close()


@pytest.fixture
async def app(connection: AsyncConnection) -> AsyncIterator[FastAPI]:
    from app.main import app as fastapi_app

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with _session(connection) as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
            # A route that wrote without committing loses its writes in production.
            assert not has_uncommitted_writes(session), "route wrote without db.commit()"

    fastapi_app.dependency_overrides[get_db] = override_get_db
    try:
        yield fastapi_app
    finally:
        fastapi_app.dependency_overrides.clear()


@pytest.fixture
async def staff_app(connection: AsyncConnection) -> AsyncIterator[FastAPI]:
    """The staff service (stage C), on the same test transaction."""
    from app.staff_main import create_staff_app

    staff = create_staff_app()

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with _session(connection) as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
            assert not has_uncommitted_writes(session), "route wrote without db.commit()"
        # In production the staff service has its own connections; here it shares the test's,
        # so hand it back as the public runtime role.
        await connection.execute(text("SET LOCAL ROLE unibridge_app"))

    staff.dependency_overrides[get_db] = override_get_db
    # D5: background import jobs open their own sessions; here, on the test transaction (a test
    # waits for them with tests.staff.finish_jobs before touching the database again).
    from app.api.v1 import admin_directory

    staff.dependency_overrides[admin_directory.job_sessions] = lambda: lambda: _session(connection)
    yield staff


STAFF_PREFIXES = ("/api/v1/admin", "/api/v1/staff")


class RoutingTransport(httpx.AsyncBaseTransport):
    """Like the Next.js proxy: staff paths go to the staff service, everything else to the
    public API. (Cookie isolation is tested separately against the proxy rules.)"""

    def __init__(self, public: FastAPI, staff: FastAPI) -> None:
        self.public = httpx.ASGITransport(app=public)
        self.staff = httpx.ASGITransport(app=staff)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        target = self.staff if request.url.path.startswith(STAFF_PREFIXES) else self.public
        return await target.handle_async_request(request)


@pytest.fixture
async def client(app: FastAPI, staff_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = RoutingTransport(app, staff_app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as c:
        yield c


ClientFactory = Callable[..., Awaitable[httpx.AsyncClient]]


@pytest.fixture
async def make_client(
    app: FastAPI, staff_app: FastAPI, db: AsyncSession
) -> AsyncIterator[ClientFactory]:
    """``await make_client(user)``: client signed in as ``user``; no argument: anonymous. A staff
    member also gets a staff session (a software passkey, enrolled; no step-up yet: use
    ``tests.staff.step_up``)."""
    settings = get_settings()
    created: list[httpx.AsyncClient] = []

    async def _make(user: User | None = None, *, staff_session: bool = True) -> httpx.AsyncClient:
        c = httpx.AsyncClient(transport=RoutingTransport(app, staff_app), base_url=BASE_URL)
        if user is not None:
            issued = await create_session(db, user, "pytest")
            await db.commit()
            c.cookies.set(settings.session_cookie_name, issued.token)
            c.cookies.set(settings.csrf_cookie_name, issued.session.csrf_token)
            c.headers[settings.csrf_header_name] = issued.session.csrf_token
            if staff_session and user.role in (UserRole.ADMIN, UserRole.MODERATOR):
                from tests.staff import open_staff_session

                await open_staff_session(db, c, user)
        created.append(c)
        return c

    try:
        yield _make
    finally:
        for c in created:
            await c.aclose()
