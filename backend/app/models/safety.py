"""Blocking, abuse reports, moderation history, audit log and ban-evasion identifiers.

Audit/moderation attribution columns (``actor_id``, ``moderator_id``, ``resolved_by_id``,
``moderation_actions.target_user_id``) are plain UUIDs *without* foreign keys, plus a role
snapshot, so deleting an account can never erase who performed a privileged action.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import ModerationActionType, ReportReason, ReportStatus, ReportTargetType
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_column


class UserBlock(CreatedAtMixin, Base):
    __tablename__ = "user_blocks"
    __table_args__ = (sa.CheckConstraint("blocker_id <> blocked_id", name="not_self"),)

    blocker_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    blocked_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Report(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (
        # One active (open or in review) report per reporter and target (D30; migration 0003).
        sa.Index(
            "uq_reports_open_per_reporter_target",
            "reporter_id",
            "target_type",
            "target_id",
            unique=True,
            postgresql_where=sa.text("status IN ('open', 'in_review')"),
        ),
        sa.Index("ix_reports_status_created", "status", "created_at"),
        sa.Index("ix_reports_target", "target_type", "target_id"),
    )

    reporter_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # For message reports target_type='conversation' and target_id is the conversation; the
    # selected messages are snapshotted in ``evidence``.
    target_type: Mapped[ReportTargetType] = mapped_column(
        enum_column(ReportTargetType, "report_target_type")
    )
    target_id: Mapped[uuid.UUID]
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    reason: Mapped[ReportReason] = mapped_column(enum_column(ReportReason, "report_reason"))
    details: Mapped[str | None] = mapped_column(sa.String(1000))
    # Snapshot of exactly the reported content (for messages: only the messages the reporter
    # explicitly selected and consented to share). Purged after the retention window.
    evidence: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=sa.text("'{}'::jsonb")
    )
    # Whether this report counts toward automatic hiding (reporter was trusted at report time).
    counts_toward_auto_hide: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    status: Mapped[ReportStatus] = mapped_column(
        enum_column(ReportStatus, "report_status"),
        default=ReportStatus.OPEN,
        server_default=ReportStatus.OPEN,
    )
    resolution_note: Mapped[str | None] = mapped_column(sa.String(1000))
    resolved_by_id: Mapped[uuid.UUID | None]  # no FK: attribution survives account deletion
    resolved_at: Mapped[datetime | None]
    evidence_purged_at: Mapped[datetime | None]


class ReportNote(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A staff note on a report (append-only: the database rejects UPDATE)."""

    __tablename__ = "report_notes"
    __table_args__ = (sa.Index("ix_report_notes_report_created", "report_id", "created_at"),)

    report_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("reports.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID | None]  # no FK (see module doc)
    author_role: Mapped[str | None] = mapped_column(sa.String(20))
    body: Mapped[str] = mapped_column(sa.String(2000))


class ModerationAction(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "moderation_actions"
    __table_args__ = (sa.Index("ix_moderation_actions_created_at", "created_at"),)

    moderator_id: Mapped[uuid.UUID | None] = mapped_column(index=True)  # no FK (see module doc)
    moderator_role: Mapped[str | None] = mapped_column(sa.String(20))
    action: Mapped[ModerationActionType] = mapped_column(
        enum_column(ModerationActionType, "moderation_action_type")
    )
    target_type: Mapped[str] = mapped_column(sa.String(40))
    target_id: Mapped[uuid.UUID]
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(index=True)  # no FK
    report_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("reports.id", ondelete="SET NULL"), index=True
    )
    reason: Mapped[str | None] = mapped_column(sa.String(1000))
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=sa.text("'{}'::jsonb")
    )
    expires_at: Mapped[datetime | None]


class AuditLog(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only record of privileged and security-relevant actions. IDs only, no secrets."""

    __tablename__ = "audit_logs"
    __table_args__ = (sa.Index("ix_audit_logs_created_at", "created_at"),)

    actor_id: Mapped[uuid.UUID | None] = mapped_column(index=True)  # no FK (see module doc)
    actor_role: Mapped[str | None] = mapped_column(sa.String(20))
    action: Mapped[str] = mapped_column(sa.String(80), index=True)
    target_type: Mapped[str | None] = mapped_column(sa.String(40))
    target_id: Mapped[uuid.UUID | None]
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=sa.text("'{}'::jsonb")
    )
    request_id: Mapped[str | None] = mapped_column(sa.String(64))


class SanctionedIdentifier(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """HMACs of identifiers belonging to accounts deleted *while sanctioned*, checked at
    registration and institutional verification to stop ban evasion. A documented retention
    exception: no plaintext, no profile data, optional expiry."""

    __tablename__ = "sanctioned_identifiers"
    __table_args__ = (sa.UniqueConstraint("kind", "identifier_hmac"),)

    kind: Mapped[str] = mapped_column(sa.String(30))  # "email_canonical" | "institutional_email"
    identifier_hmac: Mapped[str] = mapped_column(sa.String(64))
    reason_code: Mapped[str] = mapped_column(sa.String(40))
    expires_at: Mapped[datetime | None]


# --- Append-only enforcement (migration 0003) -------------------------------------------------
# Audit rows can't be changed or deleted through the application: the database refuses. A
# deliberate maintenance job (e.g. a future retention purge) must opt in per transaction with
# ``SET LOCAL unibridge.audit_maintenance = 'on'``, which no API code path does. Report notes are
# never edited (they may still go when their report is deleted). Created by ``create_all`` too, so
# the test database has the same protection as migrated databases.
APPEND_ONLY_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_reject_change() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('unibridge.audit_maintenance', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is append-only (' || TG_OP || ' rejected)',
        ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql
"""
AUDIT_TRIGGER = (
    "CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
)
NOTES_TRIGGER = (
    "CREATE TRIGGER report_notes_append_only BEFORE UPDATE ON report_notes "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
)
sa.event.listen(AuditLog.__table__, "after_create", sa.DDL(APPEND_ONLY_FUNCTION))
sa.event.listen(AuditLog.__table__, "after_create", sa.DDL(AUDIT_TRIGGER))
sa.event.listen(ReportNote.__table__, "after_create", sa.DDL(APPEND_ONLY_FUNCTION))
sa.event.listen(ReportNote.__table__, "after_create", sa.DDL(NOTES_TRIGGER))
