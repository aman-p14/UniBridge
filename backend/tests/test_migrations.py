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
from sqlalchemy import text
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from alembic import command
from app.db.base import Base
from tests.conftest import TEST_DATABASE_URL, ensure_database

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
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    async with engine.begin() as conn:
        await conn.run_sync(_run_alembic, "upgrade", "head")
    return engine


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
