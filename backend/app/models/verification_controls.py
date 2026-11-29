"""The school-email verification switch (D4c-2).

``verification_control_events`` is an append-only history; the newest row is the current state
(no row yet means verification is on, as it has always been). Administrators change it through
``app.services.verification_controls`` only (step-up, reason, audit). ``actor_id`` has no FK, as
for ``audit_logs``: the history outlives the account and is never rewritten.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin
from app.models.safety import APPEND_ONLY_FUNCTION


class VerificationControlEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "verification_control_events"
    __table_args__ = (
        sa.CheckConstraint("length(btrim(reason)) >= 3", name="reason_required"),
        sa.Index("ix_verification_control_events_created_at", "created_at"),
    )

    paused: Mapped[bool]
    reason: Mapped[str] = mapped_column(sa.String(1000))
    actor_id: Mapped[uuid.UUID | None]  # no FK (see module doc)
    actor_role: Mapped[str | None] = mapped_column(sa.String(20))
    request_id: Mapped[str | None] = mapped_column(sa.String(64))


CONTROL_EVENTS_TRIGGER = (
    "CREATE TRIGGER verification_control_events_append_only BEFORE UPDATE OR DELETE "
    "ON verification_control_events FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
)
sa.event.listen(VerificationControlEvent.__table__, "after_create", sa.DDL(APPEND_ONLY_FUNCTION))
sa.event.listen(VerificationControlEvent.__table__, "after_create", sa.DDL(CONTROL_EVENTS_TRIGGER))
