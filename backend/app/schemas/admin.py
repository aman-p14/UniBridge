"""Moderation and admin (``/admin/*``): staff-only shapes. Never returned to members."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from app.core.enums import (
    ContentStatus,
    ModerationActionType,
    ReportReason,
    ReportStatus,
    ReportTargetType,
    UserRole,
    UserStatus,
)
from app.schemas.common import APIModel, MultiLine

ModerationReason = MultiLine(1000, min_length=3)
NoteBody = MultiLine(2000)


class StaffActor(APIModel):
    """Who performed a staff action (role snapshot at the time; survives account deletion)."""

    id: uuid.UUID | None = None
    display_name: str | None = None  # None once the account is deleted
    role: str | None = None


class StaffUserRef(APIModel):
    """A member as staff see them: real name (never masked), masked email, current status."""

    id: uuid.UUID
    display_name: str | None = None
    email_masked: str | None = None
    role: UserRole | None = None
    status: UserStatus | None = None  # effective status (timed sanctions that ended read active)
    status_until: datetime | None = None
    is_demo: bool = False
    deleted: bool = False  # the account no longer exists (attribution kept by id)


class ModerationActionOut(APIModel):
    id: uuid.UUID
    action: ModerationActionType
    moderator: StaffActor | None = None
    target_type: str
    target_id: uuid.UUID
    target_user: StaffUserRef | None = None
    report_id: uuid.UUID | None = None
    reason: str | None = None
    expires_at: datetime | None = None
    created_at: datetime


class ReportNoteOut(APIModel):
    id: uuid.UUID
    author: StaffActor
    body: str
    created_at: datetime


class ReportCard(APIModel):
    id: uuid.UUID
    target_type: ReportTargetType
    target_id: uuid.UUID
    reason: ReportReason
    status: ReportStatus
    reporter: StaffUserRef | None = None  # None after the reporter deleted their account
    target_user: StaffUserRef | None = None
    note_count: int = 0
    created_at: datetime
    updated_at: datetime


class ReportedContent(APIModel):
    """Current state of a reported question or answer (the evidence is the snapshot)."""

    content_type: Literal["question", "answer"]
    id: uuid.UUID
    question_id: uuid.UUID
    status: ContentStatus
    deleted: bool = False  # deleted by its author (can't be moderated or restored)
    is_accepted: bool = False


class ContentActionType(StrEnum):
    HIDE = "hide"  # hidden from everyone but the author; restorable
    REMOVE = "remove"  # removed for a serious violation; restorable by staff
    RESTORE = "restore"  # visible again


class ContentActionCreate(APIModel):
    action: ContentActionType
    reason: ModerationReason
    report_id: uuid.UUID | None = None  # the report this acts on, if any


class ReportDetail(ReportCard):
    details: str | None = None
    # Server-made snapshot of the reported content when the report was filed (for accounts:
    # display name, headline and bio). Staff only; every detail view is audited. For message
    # reports only ``{kind: "messages", message_count, captured_at}``: the text itself needs
    # ``POST /admin/reports/{id}/evidence`` (admins, with a stated reason).
    evidence: dict[str, Any] = Field(default_factory=dict)
    content: ReportedContent | None = None  # question and answer reports
    resolution_note: str | None = None
    resolved_at: datetime | None = None
    resolved_by: StaffActor | None = None
    notes: list[ReportNoteOut] = Field(default_factory=list)
    actions: list[ModerationActionOut] = Field(default_factory=list)  # taken on this report
    target_history: list[ModerationActionOut] = Field(default_factory=list)  # on the account
    target_open_reports: int = 0
    target_total_reports: int = 0


class EvidenceAccess(APIModel):
    """Why you need to read the reported messages (kept in the audit log)."""

    reason: ModerationReason


class EvidenceMessage(APIModel):
    id: uuid.UUID
    seq: int
    body: str  # plain text
    sent_at: datetime


class MessageEvidence(APIModel):
    """Exactly the messages the reporter chose to share, as they were when reported."""

    conversation_id: uuid.UUID
    reported_member_name: str | None = None  # name when reported
    messages: list[EvidenceMessage]
    captured_at: datetime | None = None


class ReportStatusUpdate(APIModel):
    """Start reviewing (``in_review``) or release a report back to the queue (``open``)."""

    status: Literal[ReportStatus.IN_REVIEW, ReportStatus.OPEN]


class ReportNoteCreate(APIModel):
    body: NoteBody


class ReportDecisionType(StrEnum):
    DISMISS = "dismiss"  # unfounded -> dismissed
    NO_ACTION = "no_action"  # fair, nothing to do -> resolved_no_action
    WARN = "warn"  # -> resolved, plus a warning
    RESTRICT = "restrict"  # -> resolved, timed restriction (can't post, request or browse)
    SUSPEND = "suspend"  # -> resolved, timed suspension (can't sign in)
    DISABLE = "disable"  # -> resolved, indefinite suspension (admins only)
    HIDE_CONTENT = "hide_content"  # question/answer reports: -> resolved, the post is hidden
    REMOVE_CONTENT = "remove_content"  # question/answer reports: -> resolved, the post is removed


class ReportDecision(APIModel):
    decision: ReportDecisionType
    reason: ModerationReason
    duration_days: int | None = Field(default=None, ge=1, le=365)


class UserActionType(StrEnum):
    WARN = "warn"
    RESTRICT = "restrict"
    SUSPEND = "suspend"
    DISABLE = "disable"
    REINSTATE = "reinstate"


class UserActionCreate(APIModel):
    action: UserActionType
    reason: ModerationReason
    duration_days: int | None = Field(default=None, ge=1, le=365)
    report_id: uuid.UUID | None = None


class RoleUpdate(APIModel):
    role: UserRole


class StaffUserDetail(StaffUserRef):
    created_at: datetime | None = None
    email_verified: bool = False
    reports_against_open: int = 0
    reports_against_total: int = 0
    reports_filed: int = 0
    history: list[ModerationActionOut] = Field(default_factory=list)


class ModerationOverview(APIModel):
    open_reports: int
    in_review_reports: int
    resolved_last_7_days: int
    actions_last_7_days: int
    recent_actions: list[ModerationActionOut]


class AuditLogOut(APIModel):
    id: uuid.UUID
    actor: StaffActor | None = None
    action: str
    target_type: str | None = None
    target_id: uuid.UUID | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str | None = None
    created_at: datetime


class PendingCourseOut(APIModel):
    """A member-submitted course waiting for a moderator."""

    id: uuid.UUID
    code: str
    title: str
    university_id: uuid.UUID
    university_name: str
    university_slug: str
    members_listing: int
    submitted_at: datetime


class CourseRejection(APIModel):
    reason: ModerationReason
