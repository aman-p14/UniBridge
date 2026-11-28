"""Run one SQL statement against the visual-review database (``frontend/visual-review``).

    DATABASE_URL=... python -m app.scripts.visual_review_sql "UPDATE users SET ..."

The visual-review seed writes some fictional rows directly through SQL. Before connecting, this
applies two independent guards, so a wrong database name alone can't let it write elsewhere:

* the D1 demo-data guard (``assert_demo_data_allowed``): development or test only, a database on
  this machine (loopback host or local socket), and no deployed-looking name;
* the database must be exactly ``unibridge_visual_review``.

Prints the affected row count. Exits 1 with the reason if refused.
"""

from __future__ import annotations

import asyncio
import os
import sys

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.services.production_data import DemoDataRefusedError, assert_demo_data_allowed

VISUAL_REVIEW_DATABASE = "unibridge_visual_review"


def refusal(database_url: str) -> str | None:
    try:
        assert_demo_data_allowed(get_settings(), database_url)
    except DemoDataRefusedError as exc:
        return str(exc)
    if make_url(database_url).database != VISUAL_REVIEW_DATABASE:
        return f"Refusing: not the {VISUAL_REVIEW_DATABASE} database."
    return None


async def run(database_url: str, statement: str) -> int:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as conn:
            return (await conn.execute(text(statement))).rowcount
    finally:
        await engine.dispose()


def main() -> int:
    database_url = os.environ.get("DATABASE_URL", "")
    if len(sys.argv) != 2 or not database_url:
        print("usage: DATABASE_URL=... python -m app.scripts.visual_review_sql STATEMENT")
        return 2
    reason = refusal(database_url)
    if reason is not None:
        print(reason, file=sys.stderr)
        return 1
    print(asyncio.run(run(database_url, sys.argv[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
