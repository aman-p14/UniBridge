"""Migrations are the source of truth in production; the test suite builds its schema from the
models. These tests prove the two are identical, including what Alembic's autogenerate cannot
see (CHECK constraints, partial-index predicates, generated-column expressions, triggers,
UNLOGGED)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from alembic import command
from app.db.base import Base
from tests.conftest import TEST_DATABASE_URL, ensure_database
from tests.db_roles import DATABASE_SQL, role_url, split_sql

BACKEND_DIR = Path(__file__).resolve().parents[1]

CATALOG_QUERIES = {
    "constraints": """
        SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)
        FROM pg_constraint
        WHERE connamespace = 'public'::regnamespace
          AND conrelid::regclass::text <> 'alembic_version'
        ORDER BY 1, 2
    """,
    "indexes": """
        SELECT tablename, indexname, indexdef FROM pg_indexes
        WHERE schemaname = 'public' AND tablename <> 'alembic_version'
        ORDER BY 1, 2
    """,
    "columns": """
        SELECT table_name, column_name, data_type, is_nullable, column_default,
               is_generated, generation_expression, character_maximum_length
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name <> 'alembic_version'
        ORDER BY 1, 2
    """,
    "triggers": """
        SELECT event_object_table, trigger_name, action_timing, event_manipulation,
               action_statement
        FROM information_schema.triggers
        WHERE trigger_schema = 'public'
        ORDER BY 1, 2, 4
    """,
    # Security plan, stage A: who owns what, what each role may do, and the functions' bodies.
    "owners": """
        SELECT c.relname, pg_get_userbyid(c.relowner) FROM pg_class c
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'S', 'v', 'm')
          AND c.relname <> 'alembic_version'
        ORDER BY 1
    """,
    "table_grants": """
        SELECT table_name, grantee, privilege_type FROM information_schema.role_table_grants
        WHERE table_schema = 'public' AND grantee LIKE 'unibridge%'
          AND grantee <> 'unibridge_owner' AND table_name <> 'alembic_version'
        ORDER BY 1, 2, 3
    """,
    "column_grants": """
        SELECT table_name, column_name, grantee, privilege_type
        FROM information_schema.column_privileges
        WHERE table_schema = 'public' AND grantee LIKE 'unibridge%'
          AND grantee <> 'unibridge_owner' AND table_name <> 'alembic_version'
        ORDER BY 1, 2, 3, 4
    """,
    "functions": """
        SELECT p.oid::regprocedure::text, pg_get_userbyid(p.proowner), p.prosecdef,
               coalesce(array_to_string(p.proconfig, ','), ''),
               md5(regexp_replace(p.prosrc, '\\s+', ' ', 'g')),
               coalesce(array_to_string(p.proacl, ','), '')
        FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace
          AND p.proname LIKE 'unibridge%'
        ORDER BY 1
    """,
    "persistence": """
        SELECT relname, relpersistence FROM pg_class
        WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'
          AND relname <> 'alembic_version'
        ORDER BY 1
    """,
}


def _alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["configure_logger"] = False
    return config


def _run_alembic(connection: Connection, action: str, revision: str) -> None:
    config = _alembic_config()
    config.attributes["connection"] = connection
    getattr(command, action)(config, revision)


async def _catalog(engine: AsyncEngine) -> dict[str, list[Any]]:
    async with engine.connect() as conn:
        return {
            name: [tuple(row) for row in (await conn.execute(text(sql))).all()]
            for name, sql in CATALOG_QUERIES.items()
        }


async def _fresh_migrated_engine() -> AsyncEngine:
    url = make_url(TEST_DATABASE_URL)
    migrations_url = url.set(database=f"{url.database}_migrations")
    await ensure_database(migrations_url.render_as_string(hide_password=False))
    engine = create_async_engine(migrations_url)
    await prepare_database(engine)
    async with engine.begin() as conn:
        await conn.run_sync(_run_alembic, "upgrade", "head")
    async with engine.begin() as conn:
        # A disposable test database: not deployed (0015 inserts the marker as deployed).
        await conn.execute(text("UPDATE unibridge_deployment SET deployed = false"))
    return engine


async def prepare_database(engine: AsyncEngine) -> None:
    """An empty schema set up as db/database.sql does (owner, no PUBLIC access)."""
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("DROP SCHEMA IF EXISTS unibridge_private CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        for statement in split_sql(DATABASE_SQL):
            await conn.exec_driver_sql(statement)


async def test_migrations_match_models_exactly(engine: AsyncEngine) -> None:
    migrated = await _fresh_migrated_engine()
    try:
        async with migrated.connect() as conn:
            diff = await conn.run_sync(
                lambda sync: compare_metadata(
                    MigrationContext.configure(sync, opts={"compare_type": True}),
                    Base.metadata,
                )
            )
        assert diff == [], f"models and migrations drifted (autogenerate): {diff}"

        from_migrations = await _catalog(migrated)
        from_models = await _catalog(engine)  # the test DB is built with create_all
        for key in CATALOG_QUERIES:
            missing = sorted(set(from_models[key]) - set(from_migrations[key]))
            extra = sorted(set(from_migrations[key]) - set(from_models[key]))
            assert not missing and not extra, (
                f"{key} drift. In models but not migrations: {missing}; "
                f"in migrations but not models: {extra}"
            )
    finally:
        await migrated.dispose()


async def test_downgrade_and_upgrade_round_trip() -> None:
    migrated = await _fresh_migrated_engine()
    try:
        async with migrated.begin() as conn:
            await conn.run_sync(_run_alembic, "downgrade", "base")
        async with migrated.begin() as conn:
            await conn.run_sync(_run_alembic, "upgrade", "head")
        catalog = await _catalog(migrated)
        assert len(catalog["persistence"]) == len(Base.metadata.tables)
    finally:
        await migrated.dispose()


async def test_a_database_migrated_before_the_role_split_is_handed_over() -> None:
    """Staging and development databases already at 0014 have objects owned by a login. Upgrading
    hands everything to unibridge_owner and grants the runtime roles, as on a fresh database."""
    migrated = await _fresh_migrated_engine()
    try:
        async with migrated.begin() as conn:
            await conn.run_sync(_run_alembic, "downgrade", "base")
        async with migrated.begin() as conn:
            await conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        config = _alembic_config()
        async with migrated.begin() as conn:  # 0001-0014 as the login, as before stage A

            def legacy(sync: Connection) -> None:
                config.attributes["connection"] = sync
                config.attributes["as_login"] = True
                command.upgrade(config, "0014")

            await conn.run_sync(legacy)
        async with migrated.connect() as conn:
            owners = set(
                (
                    await conn.execute(
                        text(
                            "SELECT DISTINCT pg_get_userbyid(relowner) FROM pg_class "
                            "WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'"
                        )
                    )
                ).scalars()
            )
            assert owners and "unibridge_owner" not in owners
        async with migrated.begin() as conn:
            await conn.run_sync(_run_alembic, "upgrade", "head")
        catalog = await _catalog(migrated)
        assert {owner for _, owner in catalog["owners"]} == {"unibridge_owner"}
        assert catalog["table_grants"], "the runtime roles were granted"
        async with migrated.connect() as conn:
            assert (
                await conn.scalar(
                    text(
                        "SELECT pg_get_userbyid(relowner) FROM pg_class "
                        "WHERE oid = 'alembic_version'::regclass"
                    )
                )
                == "unibridge_owner"
            )
    finally:
        await migrated.dispose()


async def test_the_migrator_login_migrates_a_fresh_database_as_production_does() -> None:
    """Production migrates by logging in as unibridge_migrator (NOINHERIT, no CREATE on the
    schema) on a database set up by db/database.sql; the harness login hides missing grants."""
    url = make_url(TEST_DATABASE_URL)
    fresh_url = url.set(database=f"{url.database}_migrator")
    await ensure_database(fresh_url.render_as_string(hide_password=False))
    harness = create_async_engine(fresh_url)
    migrator = create_async_engine(
        role_url(TEST_DATABASE_URL, "unibridge_migrator", database=fresh_url.database)
    )
    try:
        await prepare_database(harness)
        async with migrator.begin() as conn:
            assert not await conn.scalar(text("SELECT has_schema_privilege('public', 'CREATE')"))
            await conn.run_sync(_run_alembic, "upgrade", "head")
        async with harness.connect() as conn:
            head = await conn.scalar(text("SELECT version_num FROM alembic_version"))
            owners = (
                (
                    await conn.execute(
                        text(
                            "SELECT DISTINCT pg_get_userbyid(relowner) FROM pg_class "
                            "WHERE relnamespace = 'public'::regnamespace"
                        )
                    )
                )
                .scalars()
                .all()
            )
        assert head == ScriptDirectory.from_config(_alembic_config()).get_current_head()
        assert owners == ["unibridge_owner"]
    finally:
        await migrator.dispose()
        await harness.dispose()
