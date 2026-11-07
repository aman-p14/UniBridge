"""Data retention from a trusted shell (policy: docs/architecture.md §12).

    python -m app.scripts.retention            # dry run: how many rows are due, changes nothing
    python -m app.scripts.retention --apply    # purge them (asks for confirmation unless --yes)

Purges report evidence 12 months after the report closed (kept while the same member has another
open report) and the text of questions and answers their authors deleted 30 days ago (kept while
an open report is about them). The worker does the same every few minutes once
``RETENTION_PURGE_ENABLED=true``; until then it only logs counts. Output is counts only.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime

from app.core.config import get_settings
from app.db.session import get_engine, get_sessionmaker
from app.services.retention import BATCH_SIZE, run_retention


def describe(evidence: int, questions: int, answers: int) -> str:
    return (
        f"{evidence} report evidence snapshots, {questions} deleted questions, "
        f"{answers} deleted answers"
    )


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.scripts.retention", description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Purge (default: dry run)")
    parser.add_argument("--yes", action="store_true", help="Don't ask for confirmation")
    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        async with get_sessionmaker()() as db:
            now = datetime.now(UTC)
            due = await run_retention(db, now, apply=False)
            await db.rollback()
            print(
                f"Due (up to {BATCH_SIZE} of each per run; evidence after "
                f"{settings.report_evidence_retention_days} days, deleted posts after "
                f"{settings.deleted_post_retention_days} days): "
                + describe(due.report_evidence, due.questions, due.answers)
            )
            if not args.apply:
                print("Dry run: nothing was changed. Use --apply to purge.")
                return 0
            if not any((due.report_evidence, due.questions, due.answers)):
                return 0
            question = "Purge these now? This can't be undone. [y/N] "
            if not args.yes and (await asyncio.to_thread(input, question)).lower() != "y":
                print("Nothing was changed.")
                return 1
            done = await run_retention(db, datetime.now(UTC), apply=True)
            await db.commit()
            print("Purged: " + describe(done.report_evidence, done.questions, done.answers))
            return 0
    finally:
        await get_engine().dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
