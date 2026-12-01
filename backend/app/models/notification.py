"""In-app notifications and the transactional email outbox."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import EmailStatus, NotificationType
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_column


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        sa.Index("ix_notifications_user_created", "user_id", "created_at", "id"),
        sa.Index(
            "ix_notifications_user_unread",
            "user_id",
            postgresql_where=sa.text("read_at IS NULL"),
        ),
        # At most one unread new_message notification per conversation (coalescing target for
        # INSERT ... ON CONFLICT (user_id, entity_id) WHERE <same predicate> DO UPDATE).
        sa.Index(
            "uq_notifications_unread_message",
            "user_id",
            "entity_id",
            unique=True,
            postgresql_where=sa.text("type = 'new_message' AND read_at IS NULL"),
        ),
        # At most one unread question_answered notification per question (migration 0005).
        sa.Index(
            "uq_notifications_unread_answer",
            "user_id",
            "entity_id",
            unique=True,
            postgresql_where=sa.text("type = 'question_answered' AND read_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    type: Mapped[NotificationType] = mapped_column(
        enum_column(NotificationType, "notification_type")
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    entity_type: Mapped[str | None] = mapped_column(sa.String(40))
    entity_id: Mapped[uuid.UUID | None]
    # IDs and counts only. Names/titles are looked up at read time so they never outlive
    # deletion or moderation.
    data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=sa.text("'{}'::jsonb")
    )
    read_at: Mapped[datetime | None]


class EmailOutbox(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Transactional outbox: rows are written in the same transaction as the business event and
    delivered by ``app.workers.email_worker`` (claimed with a lease, retried with backoff).

    ``to_email``, ``subject``, ``body_text`` and ``body_html`` are encrypted at rest with
    versioned AES-256-GCM keys held outside the database (``app.core.envelope``, D4e-3), bound
    to this row and field; database read access alone never reveals an address, link or code.
    Address and content are scrubbed once a row reaches a terminal state (sent, failed,
    suppressed, expired, cancelled).
    """

    __tablename__ = "email_outbox"
    __table_args__ = (
        sa.Index(
            "ix_email_outbox_due",
            "next_attempt_at",
            postgresql_where=sa.text("status IN ('pending', 'sending')"),
        ),
    )

    # CASCADE: rows are erased with the account. Deletion confirmations are enqueued with
    # user_id = NULL so they survive the delete.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    to_email: Mapped[str | None] = mapped_column(sa.Text)  # encrypted (envelope)
    subject: Mapped[str | None] = mapped_column(sa.Text)  # encrypted
    body_text: Mapped[str | None] = mapped_column(sa.Text)  # encrypted
    body_html: Mapped[str | None] = mapped_column(sa.Text)  # encrypted
    category: Mapped[str] = mapped_column(sa.String(60))
    dedupe_key: Mapped[str | None] = mapped_column(sa.String(200), unique=True)
    status: Mapped[EmailStatus] = mapped_column(
        enum_column(EmailStatus, "email_status"),
        default=EmailStatus.PENDING,
        server_default=EmailStatus.PENDING,
    )
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
    locked_until: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(sa.String(500))
    sent_at: Mapped[datetime | None]
    # D4e: never deliver after this (a verification code's expiry).
    deliver_by: Mapped[datetime | None]
    # D4e: the verification this email carries a code for; its validity is checked just before
    # every attempt (used, superseded, expired, paused or revoked -> not sent).
    verification_request_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("verification_requests.id", ondelete="SET NULL"), index=True
    )
    provider_message_id: Mapped[str | None] = mapped_column(sa.String(128))
    # D4e: keyed hash of the recipient (never the address) and its key version, kept after the
    # address is cleared so a provider event can only annotate the row it really concerns.
    recipient_hash: Mapped[str | None] = mapped_column(sa.String(64))
    recipient_key_version: Mapped[str | None] = mapped_column(sa.String(10))
    # D4e: why a row ended without delivery (fixed codes, never provider text).
    failure_class: Mapped[str | None] = mapped_column(sa.String(40))
