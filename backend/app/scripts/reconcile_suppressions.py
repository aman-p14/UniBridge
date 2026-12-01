"""Reconcile the local suppression list with the provider's (D4e-4).

    python -m app.scripts.reconcile_suppressions export.json            # dry run (default)
    python -m app.scripts.reconcile_suppressions export.json --apply    # record missing ones

``export.json`` is the provider's suppression dump for the message stream, fetched by an
operator (Postmark: ``GET /message-streams/{stream}/suppressions/dump`` with the *server* token;
shape ``{"Suppressions": [{"EmailAddress", "SuppressionReason", "Origin", "CreatedAt"}]}``,
**confirm at setup**). The app never holds the provider API token.

Only protective changes are made: provider suppressions missing locally are recorded (complaints
as complaints, everything else as hard bounces). Local suppressions the provider doesn't have are
**counted, never lifted**: an operator decides (runbook). Output is counts only; delete the
export file afterwards (it contains addresses).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import suppression_keys
from app.core.enums import SuppressionReason
from app.models.email_delivery import EmailSuppression
from app.services import email_suppression

MAX_ENTRIES = 1_000_000


@dataclass
class Report:
    provider_entries: int = 0
    invalid_entries: int = 0
    already_suppressed: int = 0
    added: int = 0
    local_only: int = 0


def _entries(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("Suppressions"), list):
        raise ValueError("expected an object with a 'Suppressions' list")
    entries = payload["Suppressions"]
    if len(entries) > MAX_ENTRIES:
        raise ValueError("too many entries")
    return entries


def _when(raw: object, now: datetime) -> datetime:
    if isinstance(raw, str):
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            parsed = parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
            return min(parsed, now)
        except ValueError:
            pass
    return now


async def reconcile(
    db: AsyncSession, payload: Any, *, apply: bool, now: datetime | None = None
) -> Report:
    now = now or datetime.now(UTC)
    report = Report()
    seen: set[str] = set()
    current = suppression_keys.keyring()[0][0]
    for entry in _entries(payload):
        report.provider_entries += 1
        address = entry.get("EmailAddress") if isinstance(entry, dict) else None
        if not isinstance(address, str) or "@" not in address or len(address) > 320:
            report.invalid_entries += 1
            continue
        seen.add(suppression_keys.address_hash(address, current))
        reason = (
            SuppressionReason.COMPLAINT
            if entry.get("SuppressionReason") == "SpamComplaint"
            else SuppressionReason.HARD_BOUNCE
        )
        existing = await email_suppression.find(db, address, now)
        if existing is not None and (
            email_suppression.STRENGTH[existing.reason] >= email_suppression.STRENGTH[reason]
        ):
            report.already_suppressed += 1
            continue
        report.added += 1
        if apply:
            await email_suppression.suppress(
                db,
                address,
                reason,
                _when(entry.get("CreatedAt"), now),
                source="reconcile",
            )
    local = (
        await db.scalars(
            select(EmailSuppression.address_hmac).where(
                EmailSuppression.key_version == current,
                EmailSuppression.reason != SuppressionReason.SOFT_BOUNCE,
            )
        )
    ).all()
    report.local_only = sum(1 for digest in local if digest not in seen)
    return report


async def _main(payload: Any, apply: bool) -> int:
    from app.db.session import get_engine, get_sessionmaker

    try:
        async with get_sessionmaker()() as db:
            report = await reconcile(db, payload, apply=apply)
            if apply:
                await db.commit()
            else:
                await db.rollback()
    finally:
        await get_engine().dispose()
    mode = "applied" if apply else "dry run (nothing written; pass --apply)"
    print(f"Suppression reconciliation: {mode}")
    for name, value in vars(report).items():
        print(f"  {name}: {value}")
    print("Delete the export file now: it contains addresses.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("export", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    payload = json.loads(args.export.read_text(encoding="utf-8"))
    sys.exit(asyncio.run(_main(payload, args.apply)))


if __name__ == "__main__":
    main()
