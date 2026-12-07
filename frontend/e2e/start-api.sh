#!/usr/bin/env bash
# FastAPI instance for the Playwright suite (started by playwright.config.ts).
#
# Isolation: its own database (E2E_DATABASE_URL, default "unibridge_e2e"), dropped, recreated,
# migrated and seeded at the start of every run (local *_e2e databases only; E2E_KEEP_DATABASE=1
# keeps the existing one); never the development database. Differences from `uvicorn` with backend/.env:
#   * ENABLE_DEV_ENDPOINTS=true so tests can read the emails the app sends (/api/v1/dev/outbox);
#   * RATE_LIMIT_ENABLED=false because every test registers accounts from the same IP
#     (rate limiting itself is covered by the backend test suite);
#   * RECOMMENDATIONS_REQUIRE_VERIFIED=false so the (self-reported) demo students are recommended.
set -euo pipefail

cd "$(dirname "$0")/../../backend"
PY=.venv/bin/python
if [[ ! -x "$PY" ]]; then
  echo "backend/.venv is missing: see README.md" >&2
  exit 1
fi

export DATABASE_URL="${E2E_DATABASE_URL:-postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_e2e}"
WEB_ORIGIN="http://localhost:${E2E_WEB_PORT:-3100}"
export ENVIRONMENT=development \
  ENABLE_DEV_ENDPOINTS=true \
  RATE_LIMIT_ENABLED=false \
  RECOMMENDATIONS_REQUIRE_VERIFIED=false \
  EMAIL_BACKEND=console \
  RUN_EMAIL_WORKER=true \
  LOG_JSON=false \
  LOG_LEVEL="${E2E_API_LOG_LEVEL:-WARNING}" \
  FRONTEND_URL="$WEB_ORIGIN" \
  CORS_ORIGINS="$WEB_ORIGIN"

# Create the database if it doesn't exist (the role needs CREATEDB, as for the test database).
"$PY" - <<'PY'
import asyncio, os
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

async def main() -> None:
    url = make_url(os.environ["DATABASE_URL"])
    if url.database in {"unibridge"}:
        raise SystemExit("Refusing to run the E2E suite against the development database.")
    # Every run starts from an empty, freshly migrated and seeded database, so nothing an earlier
    # run left (fictional institutions, domain requests, switch history) can affect this one.
    # Destructive, so only for a local database named *_e2e; E2E_KEEP_DATABASE=1 keeps it.
    reset = os.environ.get("E2E_KEEP_DATABASE") != "1"
    if reset and ((url.host or "localhost") not in {"localhost", "127.0.0.1", "::1"} or not url.database.endswith("_e2e")):
        raise SystemExit(f"Refusing to reset {url.host}/{url.database}: not a local *_e2e database.")
    admin = create_async_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            exists = await conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database})
            if exists and reset:
                await conn.execute(text(f'DROP DATABASE "{url.database}" WITH (FORCE)'))
                exists = None
                print(f"reset database {url.database}")
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{url.database}"'))
                print(f"created database {url.database}")
    finally:
        await admin.dispose()
    # Security plan, stage A: the per-database setup (schema owned by unibridge_owner, runtime
    # roles granted nothing by default). Idempotent. Needs the cluster roles (backend/db/roles.sql).
    from tests.db_roles import DATABASE_SQL, ensure_test_roles, split_sql

    await ensure_test_roles(os.environ["DATABASE_URL"])
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            for statement in split_sql(DATABASE_SQL):
                await conn.exec_driver_sql(statement)
    finally:
        await engine.dispose()

asyncio.run(main())
PY

.venv/bin/alembic upgrade head
# A disposable E2E database: not deployed (migration 0015 inserts its marker as deployed).
"$PY" - <<'PY'
import asyncio, os
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

async def main() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE unibridge_deployment SET deployed = false"))
    finally:
        await engine.dispose()

asyncio.run(main())
PY
# The API, worker and seed run with the public runtime role's privileges; staff actions switch
# to the staff role through development staff sessions (refused on deployed databases).
export DATABASE_ROLE=unibridge_app
"$PY" -m app.scripts.seed --demo
# One standing administrator for the whole run, which no test changes. Tests make their own
# disposable staff accounts and may demote them again; with this account present, the last-admin
# rule (enforced as usual) never depends on which other tests happen to hold admin at that moment.
# It never signs in: its password is random and never printed or stored.
E2E_STANDING_ADMIN="e2e.standing-keeper@example.com"
"$PY" - "$E2E_STANDING_ADMIN" <<'PY'
import asyncio, secrets, sys

from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.scripts.create_admin import owner_session
from app.services.accounts import create_user_account, get_user_by_email

async def main(email: str) -> None:
    database = make_url(get_settings().database_url).database or ""
    if not database.endswith("_e2e"):
        raise SystemExit(f"Refusing to add an E2E account to {database!r}: not a *_e2e database.")
    async with owner_session() as db:
        if await get_user_by_email(db, email) is None:
            await create_user_account(
                db, email=email, password=secrets.token_urlsafe(32), display_name="Standing Keeper", email_verified=True
            )
            await db.commit()

asyncio.run(main(sys.argv[1]))
PY
"$PY" -m app.scripts.create_admin --email "$E2E_STANDING_ADMIN" --role admin --yes >/dev/null
# `python -m app` applies the keep-alive the Next proxy needs (see app/__main__.py).
exec "$PY" -m app --host 127.0.0.1 --port "${E2E_API_PORT:-8001}"
