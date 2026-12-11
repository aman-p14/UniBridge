"""Moderation and administration (``/admin/*``). Every route checks the staff role itself:
the frontend hiding buttons is never what keeps members out."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response, status

from app.api.dependencies import (
    AdminUser,
    CurrentAuth,
    DbSession,
    ModeratorUser,
    require_recent_reauth,
)
from app.core.enums import (
    ModerationActionType,
    ReportReason,
    ReportStatus,
    ReportTargetType,
    UserRole,
    UserStatus,
)
from app.core.text import clean_single_line
from app.schemas.admin import (
    AuditLogOut,
    ContentActionCreate,
    CourseRejection,
    EvidenceAccess,
    MessageEvidence,
    ModerationActionOut,
    ModerationOverview,
    PendingCourseOut,
    ReportCard,
    ReportDecision,
    ReportDetail,
    ReportNoteCreate,
    ReportNoteOut,
    ReportStatusUpdate,
    RoleUpdate,
    StaffUserDetail,
    StaffUserRef,
    UserActionCreate,
)
from app.schemas.common import APIModel, Page
from app.services import course_review
from app.services import moderation as moderation_service
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["admin"])


class ReportDecisionResult(APIModel):
    status: ReportStatus


@router.get("/admin/overview", response_model=ModerationOverview, summary="Moderation overview")
async def get_overview(db: DbSession, staff: ModeratorUser) -> ModerationOverview:
    return await moderation_service.overview(db, staff)


@router.get("/admin/reports", response_model=Page[ReportCard], summary="List reports")
async def list_reports(
    db: DbSession,
    staff: ModeratorUser,
    params: PageParamsDep,
    status_: Annotated[
        list[ReportStatus] | None, Query(alias="status", max_length=5, description="Any of these")
    ] = None,
    reason: Annotated[
        list[ReportReason] | None, Query(max_length=9, description="Any of these")
    ] = None,
    target_user_id: uuid.UUID | None = None,
    order: Literal["newest", "oldest"] = "newest",
) -> Page[ReportCard]:
    """Moderators don't see reports about staff accounts (admins do)."""
    items, total = await moderation_service.list_reports(
        db,
        staff,
        statuses=list(dict.fromkeys(status_ or [])),
        reasons=list(dict.fromkeys(reason or [])),
        target_user_id=target_user_id,
        oldest_first=order == "oldest",
        params=params,
    )
    return Page[ReportCard](items=items, total=total, limit=params.limit, offset=params.offset)


@router.get("/admin/reports/{report_id:uuid}", response_model=ReportDetail, summary="Get a report")
async def get_report(report_id: uuid.UUID, db: DbSession, staff: ModeratorUser) -> ReportDetail:
    """Reporter, evidence snapshot, notes and the account's history. Every view is audited."""
    report = await moderation_service.get_report(db, staff, report_id)
    await db.commit()  # the audit entry for this view
    return report


@router.post(
    "/admin/reports/{report_id:uuid}/evidence",
    response_model=MessageEvidence,
    summary="Read a message report's messages",
)
async def view_message_evidence(
    report_id: uuid.UUID, data: EvidenceAccess, db: DbSession, admin: AdminUser
) -> MessageEvidence:
    """Admins only, with a stated reason that goes into the audit log (D30). Only the messages
    the reporter chose to share; never the rest of the conversation."""
    evidence = await moderation_service.view_message_evidence(db, admin, report_id, data.reason)
    await db.commit()  # the audit entry for this reading
    return evidence


@router.post(
    "/admin/content/{content_type}/{content_id:uuid}/actions",
    response_model=ModerationActionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Hide, remove or restore a question or answer",
)
async def moderate_content(
    content_type: Literal["question", "answer"],
    content_id: uuid.UUID,
    data: ContentActionCreate,
    db: DbSession,
    staff: ModeratorUser,
) -> ModerationActionOut:
    """Not your own posts; only admins act on staff members' posts. ``no_change`` 409 when the
    post is already in that state. Hiding or removing an accepted answer clears the acceptance.
    Audited (``content.hide`` / ``content.remove`` / ``content.restore``); the author gets a
    generic in-app notice."""
    action = await moderation_service.apply_content_action(
        db, staff, ReportTargetType(content_type), content_id, data
    )
    assert action is not None
    await db.commit()
    return action


@router.get(
    "/admin/courses/pending",
    response_model=Page[PendingCourseOut],
    summary="Member-submitted courses waiting for review",
)
async def list_pending_courses(
    db: DbSession, staff: ModeratorUser, params: PageParamsDep
) -> Page[PendingCourseOut]:
    items, total = await course_review.pending(db, params)
    return Page[PendingCourseOut](
        items=[PendingCourseOut(**item) for item in items],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


@router.post(
    "/admin/courses/{course_id:uuid}/approve",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Approve a member-submitted course",
)
async def approve_course(course_id: uuid.UUID, db: DbSession, staff: ModeratorUser) -> Response:
    """Visible to everyone at that university, still labelled member-submitted. Audited."""
    await course_review.decide(db, staff, course_id, approve=True, reason=None)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/admin/courses/{course_id:uuid}/reject",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Reject a member-submitted course",
)
async def reject_course(
    course_id: uuid.UUID, data: CourseRejection, db: DbSession, staff: ModeratorUser
) -> Response:
    """Hidden from everyone (members who listed it keep it on their own profile). Audited."""
    await course_review.decide(db, staff, course_id, approve=False, reason=data.reason)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/admin/reports/{report_id:uuid}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Start or stop reviewing a report",
)
async def update_report_status(
    report_id: uuid.UUID, data: ReportStatusUpdate, db: DbSession, staff: ModeratorUser
) -> Response:
    await moderation_service.set_review_status(db, staff, report_id, data.status)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/admin/reports/{report_id:uuid}/notes",
    response_model=ReportNoteOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a note to a report",
)
async def add_report_note(
    report_id: uuid.UUID, data: ReportNoteCreate, db: DbSession, staff: ModeratorUser
) -> ReportNoteOut:
    """Notes are staff-only and can't be edited or deleted."""
    note = await moderation_service.add_note(db, staff, report_id, data.body)
    await db.commit()
    return note


@router.post(
    "/admin/reports/{report_id:uuid}/decision",
    response_model=ReportDecisionResult,
    summary="Close a report with a decision",
)
async def decide_report(
    report_id: uuid.UUID, data: ReportDecision, db: DbSession, staff: ModeratorUser
) -> ReportDecisionResult:
    """``dismiss`` | ``no_action`` | ``warn`` | ``restrict`` | ``suspend`` (with
    ``duration_days``) | ``disable`` (admins). 409 ``report_closed`` if already decided."""
    new_status = await moderation_service.decide_report(db, staff, report_id, data)
    await db.commit()
    return ReportDecisionResult(status=new_status)


@router.get("/admin/users", response_model=Page[StaffUserRef], summary="Find member accounts")
async def list_users(
    db: DbSession,
    staff: ModeratorUser,
    params: PageParamsDep,
    q: Annotated[str | None, Query(max_length=320)] = None,
    status_: Annotated[UserStatus | None, Query(alias="status")] = None,
    role: UserRole | None = None,
) -> Page[StaffUserRef]:
    """By name; admins can also look up an exact email. Emails are always shown masked."""
    cleaned = clean_single_line(q) if q else ""
    items, total = await moderation_service.list_users(
        db, staff, q=cleaned or None, status=status_, role=role, params=params
    )
    return Page[StaffUserRef](items=items, total=total, limit=params.limit, offset=params.offset)


@router.get(
    "/admin/users/{user_id:uuid}", response_model=StaffUserDetail, summary="Get a member account"
)
async def get_user(user_id: uuid.UUID, db: DbSession, staff: ModeratorUser) -> StaffUserDetail:
    return await moderation_service.get_user(db, user_id)


@router.post(
    "/admin/users/{user_id:uuid}/actions",
    response_model=ModerationActionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Warn, restrict, suspend, disable or reinstate a member",
)
async def act_on_user(
    user_id: uuid.UUID, data: UserActionCreate, db: DbSession, staff: ModeratorUser
) -> ModerationActionOut:
    action = await moderation_service.apply_user_action(db, staff, user_id, data)
    await db.commit()
    return action


@router.patch(
    "/admin/users/{user_id:uuid}/role",
    response_model=StaffUserRef,
    summary="Change a member's role",
)
async def change_role(
    user_id: uuid.UUID, data: RoleUpdate, db: DbSession, admin: AdminUser, ctx: CurrentAuth
) -> StaffUserRef:
    """Admins only, with a password confirmed in the last few minutes (``POST /auth/reauth``).
    Nobody changes their own role; the last admin can't be demoted."""
    require_recent_reauth(ctx)
    ref = await moderation_service.change_role(db, admin, user_id, data.role)
    await db.commit()
    return ref


@router.get(
    "/admin/moderation/actions",
    response_model=Page[ModerationActionOut],
    summary="Moderation history",
)
async def list_actions(
    db: DbSession,
    staff: ModeratorUser,
    params: PageParamsDep,
    target_user_id: uuid.UUID | None = None,
    action: ModerationActionType | None = None,
) -> Page[ModerationActionOut]:
    items, total = await moderation_service.list_actions(
        db, target_user_id=target_user_id, action=action, params=params
    )
    return Page[ModerationActionOut](
        items=items, total=total, limit=params.limit, offset=params.offset
    )


@router.get("/admin/audit-logs", response_model=Page[AuditLogOut], summary="Audit log")
async def list_audit_logs(
    db: DbSession,
    admin: AdminUser,
    params: PageParamsDep,
    action: Annotated[str | None, Query(max_length=80, description="Prefix, e.g. user.")] = None,
    actor_id: uuid.UUID | None = None,
) -> Page[AuditLogOut]:
    """Admins only. Append-only: no endpoint edits these rows, and the database rejects
    UPDATE and DELETE on them."""
    items, total = await moderation_service.list_audit_logs(
        db, action=action, actor_id=actor_id, params=params
    )
    return Page[AuditLogOut](items=items, total=total, limit=params.limit, offset=params.offset)


# --- Email delivery health (D4e-6): counts, ages and rates only ------------------------------


class EmailDeliveryHealth(APIModel):
    queued: int
    oldest_queued_seconds: int
    retrying: int
    repeated_temporary: int
    provider_authentication_failures: int
    last_hour: dict[str, int]
    sent_last_15_minutes: int
    latency_p50_seconds: float | None
    latency_p95_seconds: float | None
    sent_7_days: int
    hard_bounces_7_days: int
    soft_bounces_7_days: int
    complaints_7_days: int
    stale_events_7_days: int
    foreign_events_7_days: int
    undecryptable_last_day: int
    queued_under_missing_key: int
    suppressions_under_missing_key: int
    complaint_rate: float | None
    hard_bounce_rate: float | None
    alerts: list[str]
    verification_paused: bool


@router.get(
    "/admin/email-delivery",
    response_model=EmailDeliveryHealth,
    summary="Email delivery health (no addresses or content)",
)
async def email_delivery_health(db: DbSession, admin: AdminUser) -> EmailDeliveryHealth:
    from app.services import email_monitoring, verification_controls

    snap = await email_monitoring.snapshot(db)
    data = snap.as_log()
    data.pop("at")
    return EmailDeliveryHealth(
        **data, verification_paused=await verification_controls.is_paused(db)
    )
