"""Hardening D1: demo and fictional data stay out of staging and production.

Two safeguards: demo data is written only in development/test to a local database
(``demo_data_refusal``), and a deployed database holding demo or fictional data fails readiness
and the launch gate (``demo_data_findings``).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.api.v1 import health
from app.core.config import Settings
from app.core.enums import DataSource
from app.models.profile import Interest
from app.models.university import University
from app.scripts import check_production_data, seed
from app.services.production_data import (
    DemoDataRefusedError,
    assert_demo_data_allowed,
    demo_data_findings,
    demo_data_refusal,
)
from tests.factories import arranged_by_owner, create_university, create_user
from tests.test_config import SECURE

LOCAL = "postgresql+asyncpg://unibridge:unibridge@localhost:5432/{name}"


def env(environment: str, **overrides: Any) -> Settings:
    base = SECURE if environment in ("staging", "production") else {}
    return Settings(_env_file=None, **{**base, "environment": environment, **overrides})


# --- Configuration: staging is a deployed environment --------------------------------------


def test_staging_gets_production_rules() -> None:
    staging = env("staging")
    assert staging.is_deployed and not staging.is_production
    assert staging.secure_cookies
    assert not staging.api_docs_enabled
    assert not staging.dev_endpoints_enabled
    assert not staging.retain_sent_email_bodies
    with pytest.raises(ValueError, match="Invalid staging configuration: SECRET_KEY"):
        env("staging", secret_key="short")
    with pytest.raises(ValueError, match="ENABLE_DEV_ENDPOINTS"):
        env("staging", enable_dev_endpoints=True)


def test_development_and_test_are_not_deployed() -> None:
    assert not env("development").is_deployed
    assert not env("test").is_deployed


# --- Where demo data may be written ---------------------------------------------------------


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployed_environments_refuse_demo_data_even_on_a_local_database(environment: str) -> None:
    settings = env(environment, database_url=LOCAL.format(name="unibridge"))
    assert "ENVIRONMENT is " + environment in (demo_data_refusal(settings) or "")
    with pytest.raises(DemoDataRefusedError):
        assert_demo_data_allowed(settings)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://u:p@db.internal.example.org:5432/unibridge",
        "postgresql+asyncpg://u:p@10.0.0.5:5432/unibridge",
        "postgresql+asyncpg://u:p@unibridge.abc123.us-east-1.rds.amazonaws.com/unibridge",
    ],
)
def test_development_refuses_a_database_that_is_not_on_this_machine(url: str) -> None:
    reason = demo_data_refusal(env("development"), url)
    assert reason is not None and "not on this machine" in reason


@pytest.mark.parametrize("name", ["unibridge_prod", "unibridge_staging", "live_unibridge"])
def test_development_refuses_a_local_database_named_like_a_deployed_one(name: str) -> None:
    reason = demo_data_refusal(env("development"), LOCAL.format(name=name))
    assert reason is not None and "looks like a deployed database" in reason


@pytest.mark.parametrize(
    "url",
    [
        LOCAL.format(name="unibridge"),  # local development
        LOCAL.format(name="unibridge_test"),  # pytest
        LOCAL.format(name="unibridge_e2e"),  # Playwright (e2e/start-api.sh)
        LOCAL.format(name="unibridge_visual_review"),  # visual review
        "postgresql+asyncpg://unibridge:unibridge@127.0.0.1:5432/unibridge_e2e",
        "postgresql+asyncpg://unibridge:unibridge@[::1]:5432/unibridge_e2e",
        "postgresql+asyncpg://unibridge@/unibridge?host=/tmp",  # Unix socket
    ],
)
@pytest.mark.parametrize("environment", ["development", "test"])
def test_existing_isolated_environments_keep_working(environment: str, url: str) -> None:
    assert demo_data_refusal(env(environment), url) is None


# --- The seed script ------------------------------------------------------------------------


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize("demo", [False, True])
async def test_seed_refuses_deployed_environments_before_connecting(
    monkeypatch: pytest.MonkeyPatch, environment: str, demo: bool
) -> None:
    monkeypatch.setattr(seed, "get_settings", lambda: env(environment))

    def no_connection() -> None:
        raise AssertionError("the seed connected to a database it should have refused")

    # The seed connects through the migration identity's session (stage C).
    from app.scripts import create_admin

    monkeypatch.setattr(create_admin, "owner_session", no_connection)
    with pytest.raises(SystemExit, match="Refusing to write demo data"):
        await seed.main(demo=demo)


@pytest.mark.parametrize("environment", ["staging", "production"])
async def test_demo_writers_check_their_own_target(
    monkeypatch: pytest.MonkeyPatch, db: AsyncSession, environment: str
) -> None:
    monkeypatch.setattr(seed, "get_settings", lambda: env(environment))
    with pytest.raises(DemoDataRefusedError):
        await seed.seed_reference(db)
    with pytest.raises(DemoDataRefusedError):
        await seed.seed_demo(db)
    demo_rows = select(func.count()).where(University.data_source == DataSource.DEMO_SEED)
    assert await db.scalar(demo_rows) == 0


async def test_taxonomy_only_is_allowed_in_production_and_writes_no_institutions_or_people(
    monkeypatch: pytest.MonkeyPatch, db: AsyncSession
) -> None:
    monkeypatch.setattr(seed, "get_settings", lambda: env("production"))
    async with arranged_by_owner(db):  # the seed runs as the migration identity
        counts = await seed.seed_taxonomy(db)
    assert counts["majors"] > 0 and counts["interests"] > 0 and counts["skills"] > 0
    assert await db.scalar(select(func.count()).select_from(Interest)) == counts["interests"]
    assert await demo_data_findings(db) == []


async def test_development_seed_still_writes_the_demo_catalog(db: AsyncSession) -> None:
    async with arranged_by_owner(db):  # the seed runs as the migration identity
        counts = await seed.seed_reference(db)
        assert counts["universities"] > 0
        assert await seed.seed_demo(db) > 0
    categories = {finding.category for finding in await demo_data_findings(db)}
    assert {"demo_seed universities", "demo accounts"} <= categories


# --- What a deployed database may contain ---------------------------------------------------


async def test_a_clean_database_has_no_findings(db: AsyncSession) -> None:
    # (Test domains are demo_seed fixtures, which the gate rightly flags; a real record has none
    # until staff approve one with evidence.)
    await create_university(db, data_source=DataSource.OFFICIAL, domains=())
    await create_user(db, email="real.member@university.edu")
    assert await demo_data_findings(db) == []


async def test_demo_and_fictional_rows_are_found_by_category(db: AsyncSession) -> None:
    await create_university(db, data_source=DataSource.DEMO_SEED)
    demo = await create_user(db, email="someone@university.edu")
    demo.is_demo = True
    await create_user(db, email="sample@visual-review.example")
    await create_user(db, email="Person@Example.COM")
    await db.flush()
    findings = {f.category: f.count for f in await demo_data_findings(db)}
    assert findings["demo_seed universities"] == 1
    assert findings["domain associations of demo_seed universities"] == 1
    assert findings["demo accounts"] == 1
    assert findings["accounts at reserved example or test domains"] == 2


async def test_launch_gate_command_fails_on_demo_data(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], db: AsyncSession
) -> None:
    await create_university(db, data_source=DataSource.DEMO_SEED)

    class Session:
        async def __aenter__(self) -> AsyncSession:
            return db

        async def __aexit__(self, *_: object) -> None:
            return None

    class Engine:
        async def dispose(self) -> None:
            return None

    monkeypatch.setattr(check_production_data, "get_sessionmaker", lambda: Session)
    monkeypatch.setattr(check_production_data, "get_engine", lambda: Engine())
    assert await check_production_data.main() == 1
    output = capsys.readouterr().out
    assert "demo_seed universities: 1" in output
    assert "@" not in output  # counts only, never addresses


# --- Readiness --------------------------------------------------------------------------------


@pytest.fixture
async def deployed(monkeypatch: pytest.MonkeyPatch, connection: AsyncConnection) -> None:
    monkeypatch.setattr(health, "get_settings", lambda: SimpleNamespace(is_deployed=True))
    monkeypatch.setattr(health, "_clean_until", 0.0)
    # A deployed connection never carries the test harness's D4d test clock (conftest sets it per
    # test transaction); the launch gate would rightly flag it.
    await connection.execute(text("SELECT set_config('unibridge.test_clock', '', true)"))


@pytest.mark.usefixtures("deployed")
async def test_deployed_readiness_fails_while_demo_data_exists(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await create_university(db, data_source=DataSource.DEMO_SEED)
    response = await client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "ok"}


@pytest.mark.usefixtures("deployed")
async def test_deployed_readiness_passes_on_a_clean_database(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"


async def test_local_readiness_ignores_demo_data(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await create_university(db, data_source=DataSource.DEMO_SEED)
    assert (await client.get("/api/v1/health")).status_code == 200
