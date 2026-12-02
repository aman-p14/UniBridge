"""Moderation: the report queue, review, decisions, account sanctions, roles and history.

Permissions (docs/architecture.md D32), enforced here and not just in the UI:

* Moderators and admins review reports, add notes, dismiss or resolve them, warn members and
  restrict or suspend them for up to ``moderator_max_suspension_days`` (admins: up to
  ``max_suspension_days``). Only admins disable accounts (indefinite suspension) or change roles
  (after re-authenticating).
* Nobody acts on their own account. Moderators can't act on staff accounts, and don't see
  reports about staff (those are for admins). A sanction set by an admin can only be changed or
  lifted by an admin.
* Reports never sanction anyone automatically: every decision is a staff action.
* Every action writes a ``moderation_actions`` row and an append-only ``audit_logs`` entry
  (actor, role snapshot, target, previous and new state; never secrets). Viewing a report's
  evidence is audited too.
* Public posts (D52): moderators hide, remove or restore questions and answers (not their own,
  and only admins act on staff members' posts). Hiding or removing an accepted answer clears the
  acceptance in the same write; restoring doesn't bring it back. Each action is audited and the
  author gets a generic in-app notice.
* Private messages (D30, D44): a message report's detail never includes the message text.
  Only admins can read it, one report at a time, after stating why; each reading is audited
  with that reason. No staff endpoint lists or opens conversations themselves.
* Suspension (timed or indefinite) revokes the member's sessions; any session that slipped
  through is refused anyway (``dependencies._resolve``). Restricted members can sign in but can't
  post, request, message or browse members. Affected members get a generic notice by email and
  in-app, with the support address; reporters are never named.

Nothing here commits; the route does.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import get_settings
from app.core.enums import (
    ACTIVE_REPORT_STATUSES,
    ContentStatus,
    ModerationActionType,
    NotificationType,
    ReportReason,
    ReportStatus,
    ReportTargetType,
    UserRole,
    UserStatus,
)
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.profile import StudentProfile
from app.models.qa import Answer, Question
from app.models.safety import AuditLog, ModerationAction, Report, ReportNote
from app.models.user import User
from app.schemas.admin import (
    AuditLogOut,
    ContentActionCreate,
    ContentActionType,
    EvidenceMessage,
    MessageEvidence,
    ModerationActionOut,
    ModerationOverview,
    ReportCard,
    ReportDecision,
    ReportDecisionType,
    ReportDetail,
    ReportedContent,
    ReportNoteOut,
    StaffActor,
    StaffUserDetail,
    StaffUserRef,
    UserActionCreate,
    UserActionType,
)
from app.services.accounts import normalize_email
from app.services.audit import record_audit
from app.services.email import mask_email, moderation_notice_email
from app.services.notifications import notify
from app.services.sessions import revoke_all_sessions
from app.services.staff_context import staff_action
from app.services.universities import contains_pattern
from app.utilities.pagination import PageParams, paginate_scalars

STAFF_ROLES = (UserRole.MODERATOR, UserRole.ADMIN)
REPORT_NOT_FOUND = "We couldn't find that report."
MEMBER_NOT_FOUND = "We couldn't find that member."
SANCTIONS = (
    ModerationActionType.RESTRICT_USER,
    ModerationActionType.SUSPEND_USER,
    ModerationActionType.DISABLE_USER,
)
_USER_ACTION_TYPES = {
    UserActionType.WARN: ModerationActionType.WARN_USER,
    UserActionType.RESTRICT: ModerationActionType.RESTRICT_USER,
    UserActionType.SUSPEND: ModerationActionType.SUSPEND_USER,
    UserActionType.DISABLE: ModerationActionType.DISABLE_USER,
    UserActionType.REINSTATE: ModerationActionType.REINSTATE_USER,
}
_DECISION_ACTIONS = {
    ReportDecisionType.WARN: UserActionType.WARN,
    ReportDecisionType.RESTRICT: UserActionType.RESTRICT,
    ReportDecisionType.SUSPEND: UserActionType.SUSPEND,
    ReportDecisionType.DISABLE: UserActionType.DISABLE,
}


def is_admin(user: User) -> bool:
    return user.role is UserRole.ADMIN


def _now() -> datetime:
    return datetime.now(UTC)


def _effective(status: UserStatus, until: datetime | None, now: datetime) -> UserStatus:
    if status is not UserStatus.ACTIVE and until is not None and until <= now:
        return UserStatus.ACTIVE
    return status


async def _audit(
    db: AsyncSession,
    staff: User,
    action: str,
    *,
    target_type: str,
    target_id: uuid.UUID,
    details: dict[str, Any] | None = None,
) -> None:
    await record_audit(
        db,
        actor_id=staff.id,
        actor_role=staff.role.value,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )


# --- Lookups --------------------------------------------------------------------------------


async def staff_user_refs(
    db: AsyncSession, ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID, StaffUserRef]:
    """Real names (never masked) for staff screens; deleted accounts come back as ``deleted``."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    now = _now()
    rows = await db.execute(
        select(
            User.id,
            User.email,
            User.role,
            User.status,
            User.status_until,
            User.is_demo,
            StudentProfile.display_name,
        )
        .outerjoin(StudentProfile, StudentProfile.user_id == User.id)
        .where(User.id.in_(wanted))
    )
    refs: dict[uuid.UUID, StaffUserRef] = {}
    for user_id, email, role, status, until, is_demo, name in rows.all():
        effective = _effective(status, until, now)
        refs[user_id] = StaffUserRef(
            id=user_id,
            display_name=name,
            email_masked=mask_email(email),
            role=role,
            status=effective,
            status_until=until if effective is not UserStatus.ACTIVE else None,
            is_demo=is_demo,
        )
    for missing in wanted - refs.keys():
        refs[missing] = StaffUserRef(id=missing, deleted=True)
    return refs


async def _actors(
    db: AsyncSession, pairs: Iterable[tuple[uuid.UUID | None, str | None]]
) -> dict[tuple[uuid.UUID | None, str | None], StaffActor]:
    pairs = list(dict.fromkeys(pairs))
    ids = [actor_id for actor_id, _ in pairs if actor_id is not None]
    names = (
        dict(
            (
                await db.execute(
                    select(StudentProfile.user_id, StudentProfile.display_name).where(
                        StudentProfile.user_id.in_(ids)
                    )
                )
            ).all()
        )
        if ids
        else {}
    )
    return {
        (actor_id, role): StaffActor(id=actor_id, display_name=names.get(actor_id), role=role)
        for actor_id, role in pairs
    }


async def _action_outs(
    db: AsyncSession, rows: Sequence[ModerationAction]
) -> list[ModerationActionOut]:
    actors = await _actors(db, [(r.moderator_id, r.moderator_role) for r in rows])
    users = await staff_user_refs(db, [r.target_user_id for r in rows])
    return [
        ModerationActionOut(
            id=r.id,
            action=r.action,
            moderator=actors.get((r.moderator_id, r.moderator_role)),
            target_type=r.target_type,
            target_id=r.target_id,
            target_user=users.get(r.target_user_id) if r.target_user_id else None,
            report_id=r.report_id,
            reason=r.reason,
            expires_at=r.expires_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


def _staff_target_clause() -> ColumnElement[bool]:
    """The report is about a staff account (visible to admins only)."""
    return exists().where(User.id == Report.target_user_id, User.role.in_(STAFF_ROLES))


async def _visible_report(
    db: AsyncSession, staff: User, report_id: uuid.UUID, *, for_update: bool = False
) -> Report:
    stmt = select(Report).where(Report.id == report_id)
    if not is_admin(staff):
        stmt = stmt.where(~_staff_target_clause())
    if for_update:
        stmt = stmt.with_for_update(of=Report)
    report = (await db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()
    if report is None:
        raise NotFoundError(REPORT_NOT_FOUND)
    return report


# --- Report queue ---------------------------------------------------------------------------


async def _note_counts(db: AsyncSession, report_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not report_ids:
        return {}
    rows = await db.execute(
        select(ReportNote.report_id, func.count())
        .where(ReportNote.report_id.in_(report_ids))
        .group_by(ReportNote.report_id)
    )
    return {report_id: int(count) for report_id, count in rows.all()}


async def _cards(db: AsyncSession, reports: Sequence[Report]) -> list[ReportCard]:
    users = await staff_user_refs(
        db, [r.reporter_id for r in reports] + [r.target_user_id for r in reports]
    )
    notes = await _note_counts(db, [r.id for r in reports])
    return [
        ReportCard(
            id=r.id,
            target_type=r.target_type,
            target_id=r.target_id,
            reason=r.reason,
            status=r.status,
            reporter=users.get(r.reporter_id) if r.reporter_id else None,
            target_user=users.get(r.target_user_id) if r.target_user_id else None,
            note_count=notes.get(r.id, 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in reports
    ]


@staff_action("staff")
async def list_reports(
    db: AsyncSession,
    staff: User,
    *,
    statuses: Sequence[ReportStatus],
    reasons: Sequence[ReportReason],
    target_user_id: uuid.UUID | None,
    oldest_first: bool,
    params: PageParams,
) -> tuple[list[ReportCard], int]:
    stmt = select(Report)
    if statuses:
        stmt = stmt.where(Report.status.in_(statuses))
    if reasons:
        stmt = stmt.where(Report.reason.in_(reasons))
    if target_user_id is not None:
        stmt = stmt.where(Report.target_user_id == target_user_id)
    if not is_admin(staff):
        stmt = stmt.where(~_staff_target_clause())
    order = Report.created_at.asc() if oldest_first else Report.created_at.desc()
    stmt = stmt.order_by(order, Report.id)
    rows, total = await paginate_scalars(db, stmt, params)
    return await _cards(db, rows), total


@staff_action("staff")
async def get_report(db: AsyncSession, staff: User, report_id: uuid.UUID) -> ReportDetail:
    """Full report for staff. Each view is audited (it shows the reporter and the evidence)."""
    report = await _visible_report(db, staff, report_id)
    [card] = await _cards(db, [report])
    notes = list(
        (
            await db.execute(
                select(ReportNote)
                .where(ReportNote.report_id == report.id)
                .order_by(ReportNote.created_at, ReportNote.id)
            )
        ).scalars()
    )
    note_authors = await _actors(db, [(n.author_id, n.author_role) for n in notes])
    linked = list(
        (
            await db.execute(
                select(ModerationAction)
                .where(ModerationAction.report_id == report.id)
                .order_by(ModerationAction.created_at, ModerationAction.id)
            )
        ).scalars()
    )
    history: list[ModerationAction] = []
    open_reports = total_reports = 0
    if report.target_user_id is not None:
        history = list(
            (
                await db.execute(
                    select(ModerationAction)
                    .where(
                        ModerationAction.target_user_id == report.target_user_id,
                        ModerationAction.target_type == "user",
                    )
                    .order_by(ModerationAction.created_at.desc(), ModerationAction.id.desc())
                    .limit(20)
                )
            ).scalars()
        )
        open_reports, total_reports = (
            await db.execute(
                select(
                    func.count().filter(Report.status.in_(ACTIVE_REPORT_STATUSES)),
                    func.count(),
                ).where(Report.target_user_id == report.target_user_id)
            )
        ).one()
    resolver = (
        (await _actors(db, [(report.resolved_by_id, None)]))[(report.resolved_by_id, None)]
        if report.resolved_by_id
        else None
    )
    await _audit(db, staff, "report.viewed", target_type="report", target_id=report.id)
    return ReportDetail(
        **card.model_dump(),
        details=report.details,
        evidence=_staff_evidence(report),
        content=await _reported_content(db, report),
        resolution_note=report.resolution_note,
        resolved_at=report.resolved_at,
        resolved_by=resolver,
        notes=[
            ReportNoteOut(
                id=n.id,
                author=note_authors[(n.author_id, n.author_role)],
                body=n.body,
                created_at=n.created_at,
            )
            for n in notes
        ],
        actions=await _action_outs(db, linked),
        target_history=await _action_outs(db, history),
        target_open_reports=int(open_reports),
        target_total_reports=int(total_reports),
    )


_POST_TYPES = (ReportTargetType.QUESTION, ReportTargetType.ANSWER)
_CONTENT_DECISIONS = {
    ReportDecisionType.HIDE_CONTENT: ContentActionType.HIDE,
    ReportDecisionType.REMOVE_CONTENT: ContentActionType.REMOVE,
}
_CONTENT_ACTIONS = {
    ContentActionType.HIDE: (ModerationActionType.HIDE_CONTENT, ContentStatus.HIDDEN),
    ContentActionType.REMOVE: (ModerationActionType.REMOVE_CONTENT, ContentStatus.REMOVED),
    ContentActionType.RESTORE: (ModerationActionType.RESTORE_CONTENT, ContentStatus.VISIBLE),
}
POST_NOT_FOUND = "We couldn't find that post."


async def _reported_content(db: AsyncSession, report: Report) -> ReportedContent | None:
    if report.target_type is ReportTargetType.QUESTION:
        question = await db.get(Question, report.target_id, populate_existing=True)
        if question is None:
            return None
        return ReportedContent(
            content_type="question",
            id=question.id,
            question_id=question.id,
            status=question.status,
            deleted=question.deleted_at is not None,
        )
    if report.target_type is ReportTargetType.ANSWER:
        answer = await db.get(Answer, report.target_id, populate_existing=True)
        if answer is None:
            return None
        return ReportedContent(
            content_type="answer",
            id=answer.id,
            question_id=answer.question_id,
            status=answer.status,
            deleted=answer.deleted_at is not None,
            is_accepted=answer.is_accepted,
        )
    return None


@staff_action("staff")
async def apply_content_action(
    db: AsyncSession,
    staff: User,
    content_type: ReportTargetType,
    content_id: uuid.UUID,
    data: ContentActionCreate,
    *,
    already_done_ok: bool = False,
) -> ModerationActionOut | None:
    """Hide, remove or restore a question or answer. Returns the recorded action, or None when
    ``already_done_ok`` and the post was already in that state (e.g. a second report)."""
    model = Question if content_type is ReportTargetType.QUESTION else Answer
    post = (
        await db.execute(
            select(model)
            .where(model.id == content_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if post is None or post.deleted_at is not None:
        raise NotFoundError(POST_NOT_FOUND)
    author_id = post.author_id
    if author_id == staff.id:
        raise ForbiddenError("You can't moderate your own post.", code="own_content")
    if author_id is not None and not is_admin(staff):
        role = await db.scalar(select(User.role).where(User.id == author_id))
        if role in STAFF_ROLES:
            raise ForbiddenError("Only an administrator can moderate a staff member's post.")
    if data.report_id is not None:
        linked = await db.scalar(
            select(Report.id).where(
                Report.id == data.report_id,
                Report.target_type == content_type,
                Report.target_id == content_id,
            )
        )
        if linked is None:
            raise BadRequestError("That report isn't about this post.", code="invalid_report")
    action_type, new_status = _CONTENT_ACTIONS[data.action]
    previous = post.status
    if previous is new_status:
        if already_done_ok:
            return None
        raise ConflictError(
            "This post is already visible."
            if new_status is ContentStatus.VISIBLE
            else f"This post is already {new_status.value}.",
            code="no_change",
        )
    values: dict[str, Any] = {"status": new_status, "updated_at": func.now()}
    accepted_cleared = False
    if model is Answer and new_status is not ContentStatus.VISIBLE and post.is_accepted:
        values.update(is_accepted=False, accepted_at=None)
        accepted_cleared = True
    await db.execute(
        update(model)
        .where(model.id == content_id)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    details = {
        "previous_status": previous.value,
        "new_status": new_status.value,
        "accepted_cleared": accepted_cleared,
    }
    if model is Answer:
        details["question_id"] = str(post.question_id)
    action = ModerationAction(
        moderator_id=staff.id,
        moderator_role=staff.role.value,
        action=action_type,
        target_type=content_type.value,
        target_id=content_id,
        target_user_id=author_id,
        report_id=data.report_id,
        reason=data.reason,
        details=details,
    )
    db.add(action)
    await db.flush()
    await _audit(
        db,
        staff,
        f"content.{data.action.value}",
        target_type=content_type.value,
        target_id=content_id,
        details={**details, "report_id": str(data.report_id) if data.report_id else None},
    )
    if author_id is not None:
        # Generic, in-app only: never the reason, the reporter or the text.
        await notify(
            db,
            user_id=author_id,
            type_=NotificationType.MODERATION_NOTICE,
            entity_type="moderation_action",
            entity_id=action.id,
            data={"kind": f"content_{data.action.value}", "content_type": content_type.value},
        )
    [out] = await _action_outs(db, [action])
    return out


def _staff_evidence(report: Report) -> dict[str, Any]:
    """The evidence shown in a report's detail: message text is left out (see
    ``view_message_evidence``)."""
    evidence = report.evidence or {}
    if report.target_type is not ReportTargetType.CONVERSATION:
        return evidence
    messages = evidence.get("messages")
    return {
        "kind": "messages",
        # After a retention purge only the count is left (app/services/retention.py).
        "message_count": len(messages) if messages else evidence.get("message_count", 0),
        "captured_at": evidence.get("captured_at"),
        "purged": report.evidence_purged_at is not None,
    }


@staff_action("admin")
async def view_message_evidence(
    db: AsyncSession, admin: User, report_id: uuid.UUID, reason: str
) -> MessageEvidence:
    """The reported messages, for an admin who stated why. Audited with that reason."""
    if not is_admin(admin):  # the route requires an admin too
        raise ForbiddenError("Only admins can read reported messages.")
    report = await _visible_report(db, admin, report_id)
    if report.target_type is not ReportTargetType.CONVERSATION:
        raise BadRequestError("This report has no message evidence.", code="no_message_evidence")
    evidence = report.evidence or {}
    if report.evidence_purged_at is not None or not evidence.get("messages"):
        raise ConflictError(
            "This report's message evidence is no longer stored.", code="evidence_purged"
        )
    messages = [EvidenceMessage.model_validate(m) for m in evidence["messages"]]
    await _audit(
        db,
        admin,
        "report.message_evidence_viewed",
        target_type="report",
        target_id=report.id,
        details={"reason": reason, "message_count": len(messages)},
    )
    captured = evidence.get("captured_at")
    return MessageEvidence(
        conversation_id=report.target_id,
        reported_member_name=(evidence.get("reported_member") or {}).get("display_name"),
        messages=messages,
        captured_at=datetime.fromisoformat(captured) if isinstance(captured, str) else None,
    )


@staff_action("staff")
async def set_review_status(
    db: AsyncSession, staff: User, report_id: uuid.UUID, status: ReportStatus
) -> None:
    """``in_review`` (start reviewing) or ``open`` (release). Closed reports can't move."""
    report = await _visible_report(db, staff, report_id, for_update=True)
    if report.status not in ACTIVE_REPORT_STATUSES:
        raise ConflictError("This report is already closed.", code="report_closed")
    if report.status is status:
        return
    previous = report.status
    report.status = status
    await _audit(
        db,
        staff,
        "report.review_started" if status is ReportStatus.IN_REVIEW else "report.review_released",
        target_type="report",
        target_id=report.id,
        details={"previous_status": previous.value, "new_status": status.value},
    )


@staff_action("staff")
async def add_note(db: AsyncSession, staff: User, report_id: uuid.UUID, body: str) -> ReportNoteOut:
    report = await _visible_report(db, staff, report_id)
    note = ReportNote(
        report_id=report.id, author_id=staff.id, author_role=staff.role.value, body=body
    )
    db.add(note)
    await db.flush()
    await db.refresh(note)
    await _audit(
        db,
        staff,
        "report.note_added",
        target_type="report",
        target_id=report.id,
        details={"note_id": str(note.id)},
    )
    actor = (await _actors(db, [(staff.id, staff.role.value)]))[(staff.id, staff.role.value)]
    return ReportNoteOut(id=note.id, author=actor, body=note.body, created_at=note.created_at)


@staff_action("staff")
async def decide_report(
    db: AsyncSession, staff: User, report_id: uuid.UUID, decision: ReportDecision
) -> ReportStatus:
    """Close a report: dismiss, resolve without action, or resolve with an account action.

    The report row is locked, so two staff deciding at once can't both act (the second gets
    409 ``report_closed``). The account action and the report update commit together.
    """
    report = await _visible_report(db, staff, report_id, for_update=True)
    if report.status not in ACTIVE_REPORT_STATUSES:
        raise ConflictError("This report is already closed.", code="report_closed")
    content_action = _CONTENT_DECISIONS.get(decision.decision)
    if content_action is not None:
        if report.target_type not in _POST_TYPES:
            raise BadRequestError(
                "Only reports about questions or answers can hide or remove a post.",
                code="not_a_post",
            )
        await apply_content_action(
            db,
            staff,
            report.target_type,
            report.target_id,
            ContentActionCreate(action=content_action, reason=decision.reason, report_id=report.id),
            already_done_ok=True,
        )
    user_action = _DECISION_ACTIONS.get(decision.decision)
    if user_action is not None:
        if report.target_user_id is None:
            raise ConflictError(
                "The reported account no longer exists. Resolve or dismiss the report instead.",
                code="target_unavailable",
            )
        await apply_user_action(
            db,
            staff,
            report.target_user_id,
            UserActionCreate(
                action=user_action,
                reason=decision.reason,
                duration_days=decision.duration_days,
                report_id=report.id,
            ),
        )
    new_status = {
        ReportDecisionType.DISMISS: ReportStatus.DISMISSED,
        ReportDecisionType.NO_ACTION: ReportStatus.RESOLVED_NO_ACTION,
    }.get(decision.decision, ReportStatus.RESOLVED)
    previous = report.status
    report.status = new_status
    report.resolution_note = decision.reason
    report.resolved_by_id = staff.id
    report.resolved_at = _now()
    action_type = (
        ModerationActionType.DISMISS_REPORT
        if new_status is ReportStatus.DISMISSED
        else ModerationActionType.RESOLVE_REPORT
    )
    db.add(
        ModerationAction(
            moderator_id=staff.id,
            moderator_role=staff.role.value,
            action=action_type,
            target_type="report",
            target_id=report.id,
            target_user_id=report.target_user_id,
            report_id=report.id,
            reason=decision.reason,
            details={"decision": decision.decision.value, "status": new_status.value},
        )
    )
    await _audit(
        db,
        staff,
        f"report.{new_status.value}",
        target_type="report",
        target_id=report.id,
        details={
            "decision": decision.decision.value,
            "previous_status": previous.value,
            "new_status": new_status.value,
        },
    )
    return new_status


# --- Account actions ------------------------------------------------------------------------


async def _last_sanction_by(db: AsyncSession, user_id: uuid.UUID) -> str | None:
    """Role of whoever applied the member's most recent sanction (None if never sanctioned)."""
    return (
        await db.execute(
            select(ModerationAction.moderator_role)
            .where(
                ModerationAction.target_user_id == user_id,
                ModerationAction.action.in_(SANCTIONS),
            )
            .order_by(ModerationAction.created_at.desc(), ModerationAction.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _check_user_action(
    db: AsyncSession, staff: User, target: User, data: UserActionCreate, now: datetime
) -> None:
    settings = get_settings()
    if target.id == staff.id:
        raise ForbiddenError("You can't moderate your own account.")
    if target.role in STAFF_ROLES and not is_admin(staff):
        raise ForbiddenError("Moderators can't act on staff accounts. Ask an administrator.")
    if data.action is UserActionType.DISABLE and not is_admin(staff):
        raise ForbiddenError("Only administrators can disable an account.")
    if data.action in (UserActionType.RESTRICT, UserActionType.SUSPEND):
        if data.duration_days is None:
            raise BadRequestError("Choose how many days this lasts.", code="duration_required")
        limit = (
            settings.max_suspension_days
            if is_admin(staff)
            else settings.moderator_max_suspension_days
        )
        if data.duration_days > limit:
            raise ForbiddenError(
                f"You can set at most {limit} days. Ask an administrator for longer.",
                code="duration_not_allowed",
            )
    sanctioned = target.effective_status(now) is not UserStatus.ACTIVE
    if (
        sanctioned
        and not is_admin(staff)
        and data.action is not UserActionType.WARN
        and await _last_sanction_by(db, target.id) == UserRole.ADMIN.value
    ):
        raise ForbiddenError(
            "An administrator set this account's current restriction. Ask an administrator to "
            "change it.",
            code="admin_sanction",
        )
    if data.action is UserActionType.REINSTATE and not sanctioned:
        raise ConflictError("This account isn't restricted or suspended.", code="not_sanctioned")


@staff_action("staff")
async def apply_user_action(
    db: AsyncSession, staff: User, user_id: uuid.UUID, data: UserActionCreate
) -> ModerationActionOut:
    """Warn, restrict, suspend, disable or reinstate a member (row-locked, audited, notified)."""
    target = (
        await db.execute(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if target is None:
        raise NotFoundError(MEMBER_NOT_FOUND)
    now = _now()
    await _check_user_action(db, staff, target, data, now)
    if data.report_id is not None:
        await _visible_report(db, staff, data.report_id)  # must exist and be visible to you

    previous_status = target.effective_status(now)
    previous = {
        "status": previous_status.value,
        "until": (
            target.status_until.isoformat()
            if target.status_until and previous_status is not UserStatus.ACTIVE
            else None
        ),
    }
    until: datetime | None = None
    match data.action:
        case UserActionType.RESTRICT:
            until = now + timedelta(days=data.duration_days or 0)
            target.status, target.status_until = UserStatus.RESTRICTED, until
        case UserActionType.SUSPEND:
            until = now + timedelta(days=data.duration_days or 0)
            target.status, target.status_until = UserStatus.SUSPENDED, until
        case UserActionType.DISABLE:
            target.status, target.status_until = UserStatus.SUSPENDED, None
        case UserActionType.REINSTATE:
            target.status, target.status_until = UserStatus.ACTIVE, None
        case UserActionType.WARN:
            pass
    if data.action in (UserActionType.SUSPEND, UserActionType.DISABLE):
        await revoke_all_sessions(db, target.id)
    new = {"status": target.status.value, "until": until.isoformat() if until else None}

    row = ModerationAction(
        moderator_id=staff.id,
        moderator_role=staff.role.value,
        action=_USER_ACTION_TYPES[data.action],
        target_type="user",
        target_id=target.id,
        target_user_id=target.id,
        report_id=data.report_id,
        reason=data.reason,
        details={"previous": previous, "new": new},
        expires_at=until,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    await _audit(
        db,
        staff,
        f"user.{data.action.value}",
        target_type="user",
        target_id=target.id,
        details={
            "previous": previous,
            "new": new,
            "report_id": str(data.report_id) if data.report_id else None,
            "moderation_action_id": str(row.id),
        },
    )
    name = (
        await db.execute(
            select(StudentProfile.display_name).where(StudentProfile.user_id == target.id)
        )
    ).scalar_one_or_none()
    # Generic notice: what happened and until when, never who reported or reviewed. The reason
    # text stays with staff (it may quote reports).
    await notify(
        db,
        user_id=target.id,
        type_=NotificationType.MODERATION_NOTICE,
        entity_type="moderation_action",
        entity_id=row.id,
        data={"kind": data.action.value, "until": until.isoformat() if until else None},
        email=moderation_notice_email(name or "", data.action.value, until),
        email_dedupe_key=f"moderation_notice:{row.id}",
    )
    return (await _action_outs(db, [row]))[0]


async def count_admins_locked(db: AsyncSession) -> int:
    """Admin count with every admin row locked: two concurrent demotions can't both pass the
    last-admin check."""
    rows = await db.execute(select(User.id).where(User.role == UserRole.ADMIN).with_for_update())
    return len(rows.all())


@staff_action("admin")
async def change_role(
    db: AsyncSession, admin: User, user_id: uuid.UUID, role: UserRole
) -> StaffUserRef:
    """Admins only, after re-authenticating (route). Never your own role; the last admin stays."""
    if user_id == admin.id:
        raise ForbiddenError("You can't change your own role.", code="cannot_change_own_role")
    target = (
        await db.execute(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if target is None:
        raise NotFoundError(MEMBER_NOT_FOUND)
    if target.role is not role:
        if role in STAFF_ROLES and not target.is_email_verified:
            raise ConflictError("Staff accounts need a verified email.", code="email_not_verified")
        if target.role is UserRole.ADMIN:
            admins = await count_admins_locked(db)
            if admins <= 1:
                raise ConflictError("The last administrator can't be demoted.", code="last_admin")
        previous = target.role
        # The only way a runtime role changes a role: the database checks for an administrator
        # with a fresh step-up and keeps the staff grant in step.
        await db.execute(
            text("SELECT unibridge_set_staff_role(:user, :role)"),
            {"user": target.id, "role": role.value},
        )
        await db.refresh(target)
        details = {"previous_role": previous.value, "new_role": role.value}
        db.add(
            ModerationAction(
                moderator_id=admin.id,
                moderator_role=admin.role.value,
                action=ModerationActionType.CHANGE_ROLE,
                target_type="user",
                target_id=target.id,
                target_user_id=target.id,
                reason=f"Role changed from {previous.value} to {role.value}",
                details=details,
            )
        )
        await _audit(
            db, admin, "user.role_changed", target_type="user", target_id=target.id, details=details
        )
    return (await staff_user_refs(db, [target.id]))[target.id]


# --- Members, history and overview ----------------------------------------------------------


def _status_clause(status: UserStatus) -> ColumnElement[bool]:
    """Effective status in SQL (timed sanctions that ended count as active)."""
    lapsed = and_(User.status_until.is_not(None), User.status_until <= func.now())
    if status is UserStatus.ACTIVE:
        return or_(User.status == UserStatus.ACTIVE, lapsed)
    return and_(User.status == status, ~lapsed)


@staff_action("staff")
async def list_users(
    db: AsyncSession,
    staff: User,
    *,
    q: str | None,
    status: UserStatus | None,
    role: UserRole | None,
    params: PageParams,
) -> tuple[list[StaffUserRef], int]:
    """Moderators search by name; admins can also find an account by its exact email."""
    stmt = select(User.id).outerjoin(StudentProfile, StudentProfile.user_id == User.id)
    if q:
        by_name = StudentProfile.display_name.ilike(contains_pattern(q), escape="\\")
        if is_admin(staff) and "@" in q:
            stmt = stmt.where(or_(by_name, User.email == normalize_email(q)))
        else:
            stmt = stmt.where(by_name)
    if status is not None:
        stmt = stmt.where(_status_clause(status))
    if role is not None:
        stmt = stmt.where(User.role == role)
    stmt = stmt.order_by(User.created_at.desc(), User.id)
    ids, total = await paginate_scalars(db, stmt, params)
    refs = await staff_user_refs(db, ids)
    return [refs[i] for i in ids], total


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> StaffUserDetail:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise NotFoundError(MEMBER_NOT_FOUND)
    ref = (await staff_user_refs(db, [user.id]))[user.id]
    open_against, total_against = (
        await db.execute(
            select(
                func.count().filter(Report.status.in_(ACTIVE_REPORT_STATUSES)), func.count()
            ).where(Report.target_user_id == user.id)
        )
    ).one()
    filed = (
        await db.execute(select(func.count()).where(Report.reporter_id == user.id))
    ).scalar_one()
    history = list(
        (
            await db.execute(
                select(ModerationAction)
                .where(ModerationAction.target_user_id == user.id)
                .order_by(ModerationAction.created_at.desc(), ModerationAction.id.desc())
                .limit(50)
            )
        ).scalars()
    )
    return StaffUserDetail(
        **ref.model_dump(),
        created_at=user.created_at,
        email_verified=user.is_email_verified,
        reports_against_open=int(open_against),
        reports_against_total=int(total_against),
        reports_filed=int(filed),
        history=await _action_outs(db, history),
    )


async def list_actions(
    db: AsyncSession,
    *,
    target_user_id: uuid.UUID | None,
    action: ModerationActionType | None,
    params: PageParams,
) -> tuple[list[ModerationActionOut], int]:
    stmt = select(ModerationAction)
    if target_user_id is not None:
        stmt = stmt.where(ModerationAction.target_user_id == target_user_id)
    if action is not None:
        stmt = stmt.where(ModerationAction.action == action)
    stmt = stmt.order_by(ModerationAction.created_at.desc(), ModerationAction.id.desc())
    rows, total = await paginate_scalars(db, stmt, params)
    return await _action_outs(db, rows), total


async def list_audit_logs(
    db: AsyncSession,
    *,
    action: str | None,
    actor_id: uuid.UUID | None,
    params: PageParams,
) -> tuple[list[AuditLogOut], int]:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action, autoescape=True))
    if actor_id is not None:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    stmt = stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    rows, total = await paginate_scalars(db, stmt, params)
    actors = await _actors(db, [(r.actor_id, r.actor_role) for r in rows])
    items = [
        AuditLogOut(
            id=r.id,
            actor=actors.get((r.actor_id, r.actor_role)) if r.actor_id else None,
            action=r.action,
            target_type=r.target_type,
            target_id=r.target_id,
            details=r.details or {},
            request_id=r.request_id,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return items, total


@staff_action("staff")
async def overview(db: AsyncSession, staff: User) -> ModerationOverview:
    week_ago = _now() - timedelta(days=7)
    visible = [] if is_admin(staff) else [~_staff_target_clause()]
    counts = (
        await db.execute(
            select(
                func.count().filter(Report.status == ReportStatus.OPEN),
                func.count().filter(Report.status == ReportStatus.IN_REVIEW),
                func.count().filter(
                    Report.status.not_in(ACTIVE_REPORT_STATUSES), Report.resolved_at >= week_ago
                ),
            ).where(*visible)
        )
    ).one()
    actions_week = (
        await db.execute(select(func.count()).where(ModerationAction.created_at >= week_ago))
    ).scalar_one()
    recent = list(
        (
            await db.execute(
                select(ModerationAction)
                .order_by(ModerationAction.created_at.desc(), ModerationAction.id.desc())
                .limit(8)
            )
        ).scalars()
    )
    return ModerationOverview(
        open_reports=int(counts[0]),
        in_review_reports=int(counts[1]),
        resolved_last_7_days=int(counts[2]),
        actions_last_7_days=int(actions_week),
        recent_actions=await _action_outs(db, recent),
    )
