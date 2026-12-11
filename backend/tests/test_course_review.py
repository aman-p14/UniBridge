"""Moderators approve or reject member-submitted courses (they stay hidden until then).

Fictional university, accounts and course."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ContentStatus, UserRole
from app.models.safety import AuditLog
from app.models.university import Course
from tests.factories import create_membership, create_user
from tests.helpers_universities import API, ClientFactory, create_utd


async def _submitted(db: AsyncSession, make_client: ClientFactory, number: str = "3345"):
    uni = await create_utd(db)
    student = await create_user(db)
    await create_membership(db, student, uni)
    mine = await make_client(student)
    response = await mine.post(
        f"{API}/courses",
        json={
            "university_id": str(uni.id),
            "subject": "CS",
            "number": number,
            "title": "Data Structures",
        },
    )
    assert response.status_code == 201, response.text
    return uni, mine, response.json()["id"]


async def _codes(client, uni_id) -> list[str]:
    response = await client.get(f"{API}/universities/{uni_id}/courses")
    return [c["course"]["code"] for c in response.json()["items"]]


async def test_a_moderator_approves_a_submitted_course(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni, _mine, course_id = await _submitted(db, make_client)
    other = await make_client(await create_user(db))
    assert await _codes(other, uni.id) == []  # pending: only its submitter sees it
    moderator = await make_client(await create_user(db, role=UserRole.MODERATOR))

    queue = (await moderator.get(f"{API}/admin/courses/pending")).json()
    assert queue["total"] == 1
    item = queue["items"][0]
    assert (item["code"], item["university_name"], item["members_listing"]) == (
        "CS 3345",
        uni.name,
        0,
    )

    assert (await moderator.post(f"{API}/admin/courses/{course_id}/approve")).status_code == 204
    assert await _codes(other, uni.id) == ["CS 3345"]
    listed = (await other.get(f"{API}/universities/{uni.id}/courses")).json()["items"][0]
    assert listed["course"]["data_source"] == "user_submitted"  # never presented as official
    assert listed["course"]["pending_review"] is False
    assert (await moderator.get(f"{API}/admin/courses/pending")).json()["total"] == 0
    again = await moderator.post(f"{API}/admin/courses/{course_id}/approve")
    assert again.status_code == 409 and again.json()["error"]["code"] == "no_change"
    assert (await db.scalar(select(func.count()).where(AuditLog.action == "course.approved"))) == 1


async def test_a_rejected_course_is_hidden_from_everyone_and_needs_a_reason(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni, mine, course_id = await _submitted(db, make_client)
    moderator = await make_client(await create_user(db, role=UserRole.MODERATOR))
    refused = await moderator.post(f"{API}/admin/courses/{course_id}/reject", json={"reason": ""})
    assert refused.status_code == 422
    done = await moderator.post(
        f"{API}/admin/courses/{course_id}/reject",
        json={"reason": "Not a course at this university"},
    )
    assert done.status_code == 204, done.text
    row = await db.scalar(
        select(Course)
        .where(Course.id == uuid.UUID(course_id))
        .execution_options(populate_existing=True)
    )
    assert row is not None and row.status is ContentStatus.REMOVED
    assert await _codes(mine, uni.id) == []


async def test_members_cant_review_courses(db: AsyncSession, make_client: ClientFactory) -> None:
    _, mine, course_id = await _submitted(db, make_client)
    assert (await mine.get(f"{API}/admin/courses/pending")).status_code in (401, 403, 404)
    assert (await mine.post(f"{API}/admin/courses/{course_id}/approve")).status_code in (
        401,
        403,
        404,
    )
