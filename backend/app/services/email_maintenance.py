"""Email maintenance jobs and launch-gate checks (D4e-3, D4e-8, D4e-11).

* ``reencrypt_pending``: moves queued rows to the current encryption key (and rows queued before
  D4e, with a plain recipient or Fernet content, to the envelope format), so an old key can be
  retired. Rows that can't be decrypted are left for the worker, which fails them unsent.
* ``prune_email_records``: provider events after 90 days; soft-bounce suppressions a while after
  they lapse. Hard bounces and complaints are never pruned automatically (operators review them;
  see the runbook).
* ``email_key_findings``: for ``check_production_data``: queued mail or suppressions under a key
  version that isn't configured any more.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import envelope, suppression_keys
from app.core.enums import EmailStatus, SuppressionReason
from app.models.email_delivery import EmailProviderEvent, EmailSuppression
from app.models.notification import EmailOutbox
from app.services import email as email_service
from app.services.production_data import DataFinding
from app.workers.maintenance import register

logger = logging.getLogger("app.email_maintenance")

FIELDS = ("to_email", "subject", "body_text", "body_html")
QUEUED = (EmailStatus.PENDING, EmailStatus.SENDING)
PROVIDER_EVENT_RETENTION = timedelta(days=90)
LAPSED_SOFT_BOUNCE_RETENTION = timedelta(days=30)
REENCRYPT_BATCH = 200


def _not_current(version: str):  # type: ignore[no-untyped-def]
    columns = [getattr(EmailOutbox, field) for field in FIELDS]
    return or_(
        *(and_(column.is_not(None), not_(column.like(f"enc1:{version}:%"))) for column in columns)
    )


async def reencrypt_pending(db: AsyncSession, now: datetime) -> int:
    """Re-encrypt up to ``REENCRYPT_BATCH`` queued rows under the current key. Locked rows (being
    sent right now) are skipped and picked up next time. Returns the number re-encrypted."""
    current = envelope.current_version()
    rows = (
        await db.scalars(
            select(EmailOutbox)
            .where(EmailOutbox.status.in_(QUEUED), _not_current(current))
            .order_by(EmailOutbox.created_at)
            .limit(REENCRYPT_BATCH)
            .with_for_update(skip_locked=True)
        )
    ).all()
    moved = undecryptable = 0
    for row in rows:
        try:
            values = {field: email_service.open_field(row, field) for field in FIELDS}
        except envelope.EnvelopeError:
            undecryptable += 1
            continue
        for field, value in values.items():
            setattr(row, field, email_service.seal_field(row.id, field, value))
        moved += 1
    if moved or undecryptable:
        logger.info(
            "email_reencrypted",
            extra={"rows": moved, "undecryptable": undecryptable, "key_version": current},
        )
    await db.flush()
    return moved


@register
async def reencrypt_pending_job(db: AsyncSession, now: datetime) -> None:
    await reencrypt_pending(db, now)


@register
async def prune_email_records(db: AsyncSession, now: datetime) -> None:
    await db.execute(
        delete(EmailProviderEvent).where(
            EmailProviderEvent.received_at < now - PROVIDER_EVENT_RETENTION
        )
    )
    await db.execute(
        delete(EmailSuppression).where(
            EmailSuppression.reason == SuppressionReason.SOFT_BOUNCE,
            EmailSuppression.expires_at < now - LAPSED_SOFT_BOUNCE_RETENTION,
        )
    )


async def email_key_findings(db: AsyncSession) -> list[DataFinding]:
    """Launch-gate findings for retired keys still in use. Counts only, never values."""
    findings: list[DataFinding] = []
    active = envelope.active_versions()
    prefixes = [f"enc1:{version}:%" for version in active]
    columns = [getattr(EmailOutbox, field) for field in FIELDS]
    unreadable = await db.scalar(
        select(func.count())
        .select_from(EmailOutbox)
        .where(
            EmailOutbox.status.in_(QUEUED),
            or_(
                *(
                    and_(
                        column.like("enc1:%"),
                        *(not_(column.like(prefix)) for prefix in prefixes),
                    )
                    for column in columns
                )
            ),
        )
    )
    if unreadable:
        findings.append(
            DataFinding(
                category="queued email under an encryption key that is no longer configured",
                count=int(unreadable),
            )
        )
    configured = [version for version, _ in suppression_keys.keyring()]
    orphaned = await db.scalar(
        select(func.count())
        .select_from(EmailSuppression)
        .where(EmailSuppression.key_version.not_in(configured))
    )
    if orphaned:
        findings.append(
            DataFinding(
                category="suppressions under a hashing key that is no longer configured",
                count=int(orphaned),
            )
        )
    return findings
