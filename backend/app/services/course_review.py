"""Moderators' review of member-submitted courses.

A member who can't find a course at their university submits it (``catalog.create_course``); it
is stored hidden (``ContentStatus.HIDDEN``), visible only to the member who submitted it, and
labelled "pending review". A moderator then approves it (visible to everyone at that university,
still labelled as member-submitted, never as the university's official catalog) or rejects it
(``REMOVED``: hidden from everyone; members who already listed it keep it on their own profile).
Both are audited. Nothing here creates a course.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ContentStatus, DataSource, UserRole
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.models.profile import UserCourse
from app.models.university import Course, University
from app.models.user import User
from app.services.audit import record_audit
from app.services.staff_context import staff_action
from app.utilities.pagination import PageParams

PENDING = (Course.data_source == DataSource.USER_SUBMITTED, Course.status == ContentStatus.HIDDEN)


def _require_moderator(actor: User) -> None:
    if actor.role not in (UserRole.MODERATOR, UserRole.ADMIN):
        raise ForbiddenError("Only UniBridge moderators review courses.")


async def pending(db: AsyncSession, params: PageParams) -> tuple[list[dict[str, Any]], int]:
    """Submitted courses waiting for review, oldest first, with how many members list each."""
    listed = (
        select(UserCourse.course_id, func.count().label("members"))
        .group_by(UserCourse.course_id)
        .subquery()
    )
    total = await db.scalar(select(func.count()).select_from(Course).where(*PENDING)) or 0
    rows = (
        await db.execute(
            select(Course, University.name, University.slug, func.coalesce(listed.c.members, 0))
            .join(University, University.id == Course.university_id)
            .outerjoin(listed, listed.c.course_id == Course.id)
            .where(*PENDING)
            .order_by(Course.created_at, Course.id)
            .limit(params.limit)
            .offset(params.offset)
        )
    ).all()
    items = [
        {
            "id": course.id,
            "code": course.code,
            "title": course.title,
            "university_id": course.university_id,
            "university_name": name,
            "university_slug": slug,
            "members_listing": int(members),
            "submitted_at": course.created_at,
        }
        for course, name, slug, members in rows
    ]
    return items, int(total)


@staff_action()
async def decide(
    db: AsyncSession, actor: User, course_id: uuid.UUID, *, approve: bool, reason: str | None
) -> Course:
    _require_moderator(actor)
    course = await db.get(Course, course_id, with_for_update=True)
    if course is None or course.data_source is not DataSource.USER_SUBMITTED:
        raise NotFoundError("This submitted course doesn't exist.")
    if course.status is not ContentStatus.HIDDEN:
        raise ConflictError("This course was already reviewed.", code="no_change")
    if not approve and not (reason or "").strip():
        raise ConflictError("Say why the course is rejected.", code="reason_required")
    course.status = ContentStatus.VISIBLE if approve else ContentStatus.REMOVED
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="course.approved" if approve else "course.rejected",
        target_type="course",
        target_id=course.id,
        details={
            "university_id": str(course.university_id),
            "code": course.code,
            "reason": (reason or "").strip()[:500] or None,
        },
    )
    return course
