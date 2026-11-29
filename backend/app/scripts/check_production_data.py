"""Launch gate: fail if the database holds demo or fictional data, or if an authorization setting
the database triggers rely on has a persistent default (D4a).

    python -m app.scripts.check_production_data

Uses ``DATABASE_URL`` like the API. Prints counts by category only (never names or addresses)
and exits 1 if anything is found, 0 if the database is clean. Safe to run anywhere: it only reads.
Run it against staging and production before launch and after every data import.
"""

from __future__ import annotations

import asyncio
import sys

from app.db.session import get_engine, get_sessionmaker
from app.services.production_data import demo_data_findings, security_setting_findings


async def main() -> int:
    try:
        async with get_sessionmaker()() as db:
            findings = await security_setting_findings(db) + await demo_data_findings(db)
    finally:
        await get_engine().dispose()
    if not findings:
        print("No demo or fictional data found.")
        return 0
    print("Demo or fictional data found:")
    for finding in findings:
        print(f"  {finding.category}: {finding.count}")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
