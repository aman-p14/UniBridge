"""Launch gate: fail if the database holds demo or fictional data, or if an authorization setting
the database triggers rely on has a persistent default (D4a), or if queued email or suppressions
depend on a key that's no longer configured (D4e), or if the database's security boundary isn't
what the application relies on (security plan, stage D4: the connection's role, runtime
privileges, protected functions and their grants, owner-only secrets, the security triggers, no
deployed test clock, and staff routes only in the staff service).

    python -m app.scripts.check_production_data

Uses ``DATABASE_URL`` like the API. Prints counts by category only (never names or addresses)
and exits 1 if anything is found, 0 if the database is clean. Safe to run anywhere: it only reads.
Run it against staging and production before launch and after every data import.
"""

from __future__ import annotations

import asyncio
import sys

from app.core.config import get_settings
from app.db.session import get_engine, get_sessionmaker
from app.services.email_maintenance import email_key_findings
from app.services.launch_gate import security_boundary_findings, staff_isolation_findings
from app.services.production_data import demo_data_findings, security_setting_findings


async def main() -> int:
    try:
        async with get_sessionmaker()() as db:
            findings = (
                await security_setting_findings(db)
                + await security_boundary_findings(db, deployed=get_settings().is_deployed)
                + staff_isolation_findings()
                + await demo_data_findings(db)
                + await email_key_findings(db)  # D4e: retired keys still in use
            )
    finally:
        await get_engine().dispose()
    if not findings:
        print("No demo or fictional data found.")
        return 0
    print("Launch blockers found:")
    for finding in findings:
        print(f"  {finding.category}: {finding.count}")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
