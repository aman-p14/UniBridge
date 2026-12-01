"""Email delivery state that outlives an outbox row (D4e).

* ``email_suppressions``: recipients not to send to, as **versioned keyed hashes** of the address
  (``app.core.suppression_keys``), never the address. One row per (hash, key version); the reason
  only ever escalates (soft bounce < hard bounce < complaint).
* ``email_provider_events``: one row per processed provider event, for deduplication and
  metrics. The event key is built from provider identifiers (never an address); no payload,
  address or message content is stored.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import SuppressionReason
from app.db.base import Base, UUIDPrimaryKeyMixin
from app.db.types import enum_column


class EmailSuppression(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "email_suppressions"
    __table_args__ = (
        sa.UniqueConstraint("address_hmac", "key_version"),
        sa.CheckConstraint("length(address_hmac) = 64", name="hmac_length"),
        sa.CheckConstraint(
            "(reason = 'soft_bounce') = (expires_at IS NOT NULL)", name="only_soft_bounces_expire"
        ),
    )

    address_hmac: Mapped[str] = mapped_column(sa.String(64))
    key_version: Mapped[str] = mapped_column(sa.String(10))
    reason: Mapped[SuppressionReason] = mapped_column(
        enum_column(SuppressionReason, "suppression_reason")
    )
    source: Mapped[str] = mapped_column(sa.String(20))  # webhook | smtp | reconcile
    first_at: Mapped[datetime]
    last_at: Mapped[datetime]  # newest event applied (ordering for out-of-order events)
    expires_at: Mapped[datetime | None]  # soft bounces only
    review_after: Mapped[datetime | None]  # hard bounces: a review date, never a release
    source_event_key: Mapped[str | None] = mapped_column(sa.String(200))


class EmailProviderEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "email_provider_events"
    __table_args__ = (
        sa.UniqueConstraint("provider", "event_key"),
        sa.Index("ix_email_provider_events_received_at", "received_at"),
    )

    provider: Mapped[str] = mapped_column(sa.String(20))
    event_key: Mapped[str] = mapped_column(sa.String(200))
    record_type: Mapped[str] = mapped_column(sa.String(40))
    occurred_at: Mapped[datetime]
    received_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
    outbox_id: Mapped[uuid.UUID | None]  # no FK: outbox rows are purged after 14 days
    category: Mapped[str | None] = mapped_column(sa.String(60))
    # applied | stale_ignored | reactivation_refused | no_effect
    outcome: Mapped[str] = mapped_column(sa.String(40))
