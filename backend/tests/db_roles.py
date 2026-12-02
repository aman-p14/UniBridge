"""Database roles for disposable test clusters (security plan, stages A-B).

Production roles come from ``db/roles.sql`` (no passwords). On a *test* cluster, the harness
login also needs membership of every role (to build the schema as ``unibridge_owner`` and to run
the suite as ``unibridge_app`` / ``unibridge_staff`` with ``SET ROLE``), and the runtime roles
get fixed local passwords so the adversarial tests can connect *as* them, with nothing else.
Those passwords are test-only and never valid anywhere real.

A login with CREATEROLE (e.g. the CI or Docker superuser) bootstraps this itself. Otherwise
``ensure_test_roles`` stops with the two commands to run once as a cluster superuser.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

ROLES_SQL = (Path(__file__).resolve().parents[1] / "db" / "roles.sql").read_text()
DATABASE_SQL = (Path(__file__).resolve().parents[1] / "db" / "database.sql").read_text()
RUNTIME_ROLES = (
    "unibridge_app",
    "unibridge_staff",
    "unibridge_mailer",
    "unibridge_maintenance",
    "unibridge_migrator",
)
ALL_ROLES = ("unibridge_owner", *RUNTIME_ROLES)
TEST_PASSWORD = "{role}-local-test-only"


def split_sql(script: str) -> list[str]:
    """Statements of a psql-style script (asyncpg runs one statement per call). Handles ``--``
    comments and ``$$`` bodies, which is all these scripts use."""
    statements: list[str] = []
    current: list[str] = []
    in_body = False
    for line in script.splitlines():
        if not in_body and line.strip().startswith("--"):
            continue
        current.append(line)
        if line.count("$$") % 2 == 1:
            in_body = not in_body
        if not in_body and line.rstrip().endswith(";"):
            statement = "\n".join(current).strip().rstrip(";").strip()
            if statement:
                statements.append(statement)
            current = []
    tail = "\n".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


def harness_sql(harness: str) -> str:
    grants = ", ".join(ALL_ROLES)
    passwords = "\n".join(
        f"ALTER ROLE {role} PASSWORD '{TEST_PASSWORD.format(role=role)}';" for role in RUNTIME_ROLES
    )
    return f"GRANT {grants} TO {harness};\n{passwords}\n"


def role_url(base_url: str, role: str, database: str | None = None) -> str:
    """A connection URL that logs in *as* ``role`` (test cluster only)."""
    url = make_url(base_url).set(username=role, password=TEST_PASSWORD.format(role=role))
    if database is not None:
        url = url.set(database=database)
    return url.render_as_string(hide_password=False)


async def _ready(conn: AsyncConnection, harness: str) -> bool:
    missing = await conn.scalar(
        text(
            "SELECT count(*) FROM unnest(CAST(:roles AS text[])) r "
            "WHERE NOT pg_has_role(:harness, r, 'MEMBER')"
        ),
        {"roles": list(ALL_ROLES), "harness": harness},
    )
    exists = await conn.scalar(
        text("SELECT count(*) FROM pg_roles WHERE rolname = ANY(CAST(:roles AS text[]))"),
        {"roles": list(ALL_ROLES)},
    )
    return exists == len(ALL_ROLES) and missing == 0


async def ensure_test_roles(base_url: str) -> None:
    url = make_url(base_url)
    harness = url.username
    assert harness is not None
    admin = create_async_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            roles_exist = await conn.scalar(
                text("SELECT count(*) FROM pg_roles WHERE rolname = ANY(CAST(:r AS text[]))"),
                {"r": list(ALL_ROLES)},
            )
            if roles_exist == len(ALL_ROLES) and await _ready(conn, harness):
                return
            can = await conn.scalar(
                text("SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user")
            )
            if not can:
                raise RuntimeError(
                    "The test cluster has no UniBridge roles. Run once as a superuser:\n"
                    "  psql -d postgres -f backend/db/roles.sql\n"
                    f'  psql -d postgres -c "{harness_sql(harness).replace(chr(10), " ")}"'
                )
            for statement in split_sql(ROLES_SQL) + split_sql(harness_sql(harness)):
                await conn.exec_driver_sql(statement)
    finally:
        await admin.dispose()
