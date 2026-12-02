"""Alembic environment (async). The database URL comes from app settings (DATABASE_URL),
or from ``alembic -x dburl=...``, or from an existing connection passed programmatically via
``config.attributes["connection"]`` (used by the migration drift test)."""

import asyncio
from logging.config import fileConfig
from typing import Any

import sqlalchemy as sa
from alembic.operations import ops
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.models  # noqa: F401 - registers every table on Base.metadata
from alembic import context
from app.core.config import get_settings
from app.db.base import Base

config = context.config

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _database_url() -> str:
    settings = get_settings()
    return (
        context.get_x_argument(as_dictionary=True).get("dburl")
        or settings.migration_database_url
        or settings.database_url
    )


def _single_enum_checks(_context: Any, _revision: Any, directives: list[Any]) -> None:
    """Render each non-native Enum CHECK exactly once.

    Autogenerate emits the Enum's CHECK as an explicit, conventionally named constraint *and*
    renders the column type with ``create_constraint=True`` (which would create it again when the
    migration runs). Keep the explicit constraint; render the column type without one. The type
    is copied so the live model metadata is untouched.
    """
    if not directives:
        return
    for operation in directives[0].upgrade_ops.ops:
        if not isinstance(operation, ops.CreateTableOp):
            continue
        for item in operation.columns:
            if (
                isinstance(item, sa.Column)
                and isinstance(item.type, sa.Enum)
                and not item.type.native_enum
                and item.type.create_constraint
            ):
                enum_type = item.type.copy()
                enum_type.create_constraint = False
                item.type = enum_type


def _configure(connection: Connection | None = None, url: str | None = None) -> None:
    context.configure(
        connection=connection,
        url=url,
        target_metadata=target_metadata,
        process_revision_directives=_single_enum_checks,
        compare_type=True,
        compare_server_default=False,
        literal_binds=connection is None,
        dialect_opts={"paramstyle": "named"} if connection is None else {},
    )


def run_migrations_offline() -> None:
    """Emit SQL to stdout instead of executing it (``alembic upgrade head --sql``)."""
    _configure(url=_database_url())
    with context.begin_transaction():
        context.run_migrations()


def _become_owner(connection: Connection) -> None:
    """Security plan, stage A: migrations create objects as ``unibridge_owner`` (a NOLOGIN role
    the migration identity may switch to), so no login owns the schema. Skipped where the roles
    don't exist yet; migration 0015 then stops with the bootstrap instructions."""
    if config.attributes.get("as_login"):  # tests: build a pre-0015 database as a login
        return
    member = connection.exec_driver_sql(
        "SELECT pg_has_role(current_user, 'unibridge_owner', 'MEMBER') "
        "FROM pg_roles WHERE rolname = 'unibridge_owner'"
    ).scalar()
    # A database migrated before the role split has objects owned by a login, which the owner
    # can't touch yet: stay as the login, and migration 0015 hands everything over and switches.
    version_owner = connection.exec_driver_sql(
        "SELECT pg_get_userbyid(c.relowner) FROM pg_class c "
        "WHERE c.oid = to_regclass('public.alembic_version')"
    ).scalar()
    if member and version_owner in (None, "unibridge_owner"):
        connection.exec_driver_sql("SET LOCAL ROLE unibridge_owner")


def do_run_migrations(connection: Connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        _become_owner(connection)
        context.run_migrations()


async def run_async_migrations() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _database_url()
    connectable = async_engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        do_run_migrations(connection)
        return
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
