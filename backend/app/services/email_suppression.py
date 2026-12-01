"""The suppression list (D4e-4): recipients not to send to, as versioned keyed hashes.

Rules:
- **Reasons only escalate**: soft bounce (temporary) < hard bounce < complaint. A later, weaker
  event never downgrades a row.
- **Soft bounce**: suppressed until ``SOFT_BOUNCE_HOLD`` (72 h) after the latest soft bounce.
- **Hard bounce**: until a provider-approved reactivation newer than the latest bounce. Never
  released by time; ``review_after`` (1 year) only flags it for an operator's review.
- **Complaint**: no automatic bypass by anyone; a reactivation event never lifts it (an operator
  follows the documented procedure).
- **Ordering**: ``last_at`` is the newest event applied; an older event never overrides a newer
  one, so out-of-order or replayed provider events can't lift a suppression.
- **Key rotation** (D4e-11): every configured key version is checked; a match under an older
  version is re-recorded under the current one, and the old row stays until its key is retired
  (the launch gate refuses to retire a key that still protects rows).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import suppression_keys
from app.core.enums import SuppressionReason
from app.models.email_delivery import EmailSuppression

SOFT_BOUNCE_HOLD = timedelta(hours=72)
HARD_BOUNCE_REVIEW = timedelta(days=365)
STRENGTH = {
    SuppressionReason.SOFT_BOUNCE: 1,
    SuppressionReason.HARD_BOUNCE: 2,
    SuppressionReason.COMPLAINT: 3,
}


def _active(now: datetime):  # type: ignore[no-untyped-def]
    return or_(EmailSuppression.expires_at.is_(None), EmailSuppression.expires_at > now)


async def find(db: AsyncSession, address: str, now: datetime) -> EmailSuppression | None:
    hashes = suppression_keys.all_hashes(address)
    rows = (
        await db.scalars(
            select(EmailSuppression).where(
                or_(
                    *(
                        (EmailSuppression.key_version == version)
                        & (EmailSuppression.address_hmac == digest)
                        for version, digest in hashes
                    )
                ),
                _active(now),
            )
        )
    ).all()
    if not rows:
        return None
    strongest = max(rows, key=lambda r: STRENGTH[r.reason])
    current_version, current_hash = hashes[0]
    if not any(r.key_version == current_version for r in rows):
        # Re-key under the current version (the address is in hand only now).
        await _upsert(
            db,
            current_hash,
            current_version,
            strongest.reason,
            strongest.last_at,
            source=strongest.source,
            event_key=strongest.source_event_key,
            first_at=strongest.first_at,
        )
    return strongest


async def is_suppressed(db: AsyncSession, address: str, now: datetime) -> bool:
    return await find(db, address, now) is not None


async def _upsert(
    db: AsyncSession,
    digest: str,
    version: str,
    reason: SuppressionReason,
    occurred_at: datetime,
    *,
    source: str,
    event_key: str | None,
    first_at: datetime | None = None,
) -> EmailSuppression:
    expires = occurred_at + SOFT_BOUNCE_HOLD if reason is SuppressionReason.SOFT_BOUNCE else None
    review = occurred_at + HARD_BOUNCE_REVIEW if reason is SuppressionReason.HARD_BOUNCE else None
    # Insert-or-lock: concurrent first suppressions of one address never collide.
    created = await db.scalar(
        insert(EmailSuppression)
        .values(
            address_hmac=digest,
            key_version=version,
            reason=reason,
            source=source,
            first_at=first_at or occurred_at,
            last_at=occurred_at,
            expires_at=expires,
            review_after=review,
            source_event_key=event_key,
        )
        .on_conflict_do_nothing(index_elements=["address_hmac", "key_version"])
        .returning(EmailSuppression.id)
    )
    row = await db.scalar(
        select(EmailSuppression)
        .where(EmailSuppression.address_hmac == digest, EmailSuppression.key_version == version)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert row is not None
    if created is not None:
        await db.flush()
        return row
    if STRENGTH[reason] > STRENGTH[row.reason] or (
        reason is row.reason and occurred_at > row.last_at
    ):
        row.reason = reason
        row.source = source
        row.last_at = max(row.last_at, occurred_at)
        row.expires_at = (
            max(row.expires_at or expires, expires) if expires is not None else None  # type: ignore[type-var]
        )
        row.review_after = review if review is not None else row.review_after
        row.source_event_key = event_key
    else:
        row.last_at = max(row.last_at, occurred_at)
    await db.flush()
    return row


async def suppress(
    db: AsyncSession,
    address: str,
    reason: SuppressionReason,
    occurred_at: datetime,
    *,
    source: str,
    event_key: str | None = None,
) -> None:
    version, digest = suppression_keys.all_hashes(address)[0]
    await _upsert(db, digest, version, reason, occurred_at, source=source, event_key=event_key)


async def reactivate(db: AsyncSession, address: str, occurred_at: datetime) -> str:
    """A provider-approved reactivation. Lifts soft and hard bounces recorded *before* it, under
    every key version; never a complaint. Returns the outcome code."""
    rows = (
        await db.scalars(
            select(EmailSuppression)
            .where(
                or_(
                    *(
                        (EmailSuppression.key_version == version)
                        & (EmailSuppression.address_hmac == digest)
                        for version, digest in suppression_keys.all_hashes(address)
                    )
                )
            )
            .with_for_update()
        )
    ).all()
    if any(r.reason is SuppressionReason.COMPLAINT for r in rows):
        return "reactivation_refused"
    lifted = False
    for row in rows:
        if row.last_at < occurred_at:
            await db.delete(row)
            lifted = True
    await db.flush()
    return "applied" if lifted else "no_effect"
