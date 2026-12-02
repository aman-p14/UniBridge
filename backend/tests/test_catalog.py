"""Catalog: majors, interests, skills, course search/detail/submission and the email-domain
hint."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    ContentStatus,
    MembershipRelationship,
    ProfileVisibility,
    QuestionCategory,
)
from app.models.profile import Interest, Skill
from app.models.qa import Question
from app.models.university import Course
from app.services import catalog as catalog_service
from tests.factories import (
    add_courses,
    add_domain,
    add_skills,
    arranged_by_owner,
    create_course,
    create_discoverable_user,
    create_major,
    create_membership,
    create_skill,
    create_university,
    create_user,
)
from tests.helpers_universities import API, ClientFactory, create_utd


async def get_json(client: httpx.AsyncClient, path: str, **params: Any) -> Any:
    response = await client.get(f"{API}{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def item_names(page: dict[str, Any]) -> list[str]:
    return [item["name"] for item in page["items"]]


def codes(page: dict[str, Any]) -> list[str]:
    return [item["code"] for item in page["items"]]


# --- Majors, interests, skills --------------------------------------------------------------


async def test_majors_typeahead(db: AsyncSession, client: httpx.AsyncClient) -> None:
    for name in ("Computer Science", "Computer Engineering", "Biology"):
        await create_major(db, name)
    await db.commit()

    assert set(item_names(await get_json(client, "/majors", q="comp"))) == {
        "Computer Science",
        "Computer Engineering",
    }
    assert item_names(await get_json(client, "/majors", q="sci")) == ["Computer Science"]
    page = await get_json(client, "/majors")
    assert item_names(page) == ["Biology", "Computer Engineering", "Computer Science"]
    page = await get_json(client, "/majors", limit=1, offset=1)
    assert (
        page["total"] == 3 and page["limit"] == 1 and item_names(page) == ["Computer Engineering"]
    )
    assert (await get_json(client, "/majors", q="%"))["total"] == 0
    assert (await client.get(f"{API}/majors", params={"limit": 101})).status_code == 422
    assert (await client.get(f"{API}/majors", params={"q": "x" * 101})).status_code == 422


async def test_interests_grouped_by_category(db: AsyncSession, client: httpx.AsyncClient) -> None:
    db.add_all(
        [
            Interest(slug="robotics", name="Robotics", category="Tech"),
            Interest(slug="ai", name="AI", category="Tech"),
            Interest(slug="chess", name="Chess", category="Games"),
        ]
    )
    await db.commit()

    groups = await get_json(client, "/interests")
    assert [group["category"] for group in groups] == ["Games", "Tech"]
    assert [i["name"] for i in groups[1]["interests"]] == ["AI", "Robotics"]
    assert set(groups[0]["interests"][0]) == {"id", "slug", "name", "category"}


async def test_skills_curated_popular_and_own(db: AsyncSession, make_client: ClientFactory) -> None:
    await create_skill(db, "Python")  # curated
    rare = Skill(slug="rare-skill", name="Rare Skill", is_curated=False)
    popular = Skill(slug="popular-skill", name="Popular Skill", is_curated=False)
    almost = Skill(slug="almost-popular", name="Almost Popular", is_curated=False)
    db.add_all([rare, popular, almost])
    await db.flush()
    owner = await create_user(db)
    await add_skills(db, owner, rare)
    for _ in range(3):
        await add_skills(db, await create_user(db), popular)
    for _ in range(2):
        await add_skills(db, await create_user(db), almost)
    anon = await make_client()
    mine = await make_client(owner)
    stranger = await make_client(await create_user(db))

    assert item_names(await get_json(anon, "/skills")) == ["Popular Skill", "Python"]
    assert item_names(await get_json(stranger, "/skills")) == ["Popular Skill", "Python"]
    assert item_names(await get_json(mine, "/skills")) == ["Popular Skill", "Python", "Rare Skill"]
    assert item_names(await get_json(anon, "/skills", q="pop")) == ["Popular Skill"]
    assert item_names(await get_json(mine, "/skills", q="rare")) == ["Rare Skill"]
    assert (await get_json(anon, "/skills", q="rare"))["total"] == 0


# --- Course search & detail -----------------------------------------------------------------


async def test_course_search_by_code_prefix_and_title(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    other_uni = await create_university(db)
    creator = await create_user(db)
    await create_course(
        db, uni, subject="CS", number="3345", title="Data Structures and Algorithms"
    )
    await create_course(db, uni, subject="CS", number="4349", title="Advanced Algorithms")
    await create_course(db, uni, subject="MATH", number="2418", title="Linear Algebra")
    await create_course(
        db, other_uni, subject="CS", number="3345", title="Intro to Data Structures"
    )
    await create_course(db, other_uni, subject="C S", number="314", title="Data Structures")
    pending = await create_course(db, uni, subject="CS", number="4999", title="Pending Topics")
    pending.status = ContentStatus.HIDDEN
    async with arranged_by_owner(db):  # directory data (stage C)
        pending.created_by_id = creator.id
    removed = await create_course(db, uni, subject="CS", number="4998", title="Removed Topics")
    removed.status = ContentStatus.REMOVED
    async with arranged_by_owner(db):  # directory data (stage C)
        removed.created_by_id = creator.id
    anon = await make_client()
    mine = await make_client(creator)
    stranger = await make_client(await create_user(db))

    scoped = {"university_id": str(uni.id)}
    page = await get_json(anon, "/courses", q="cs 3345", **scoped)
    assert codes(page) == ["CS 3345"]
    assert page["items"][0] == {
        "id": page["items"][0]["id"],
        "university_id": str(uni.id),
        "subject": "CS",
        "number": "3345",
        "title": "Data Structures and Algorithms",
        "code": "CS 3345",
        "data_source": "demo_seed",
        "pending_review": False,
    }
    assert codes(await get_json(anon, "/courses", q="cs33")) == ["CS 3345", "CS 3345"]
    # Title matches anywhere; code-prefix matches rank first.
    assert set(codes(await get_json(anon, "/courses", q="algorithms", **scoped))) == {
        "CS 3345",
        "CS 4349",
    }
    assert codes(await get_json(anon, "/courses", q="CS4", **scoped)) == ["CS 4349"]
    # A course number alone finds the course too (students often type just "3345").
    assert codes(await get_json(anon, "/courses", q="3345", **scoped)) == ["CS 3345"]
    assert codes(await get_json(anon, "/courses", q="24", **scoped)) == ["MATH 2418"]
    assert codes(await get_json(anon, "/courses", **scoped)) == ["CS 3345", "CS 4349", "MATH 2418"]
    assert (await get_json(anon, "/courses", q="%", **scoped))["total"] == 0
    # Spaced subject codes ("C S 314") match however the code is typed.
    for q in ("cs 314", "C S314", "cs3"):
        page = await get_json(anon, "/courses", q=q, university_id=str(other_uni.id))
        assert "C S 314" in codes(page), q

    # Pending submissions are visible to their creator only; removed ones to nobody.
    assert codes(await get_json(stranger, "/courses", q="cs49", **scoped)) == []
    page = await get_json(mine, "/courses", q="cs49", **scoped)
    assert codes(page) == ["CS 4999"]
    assert page["items"][0]["pending_review"] is True


async def test_course_detail_counts_and_visibility(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    creator = await create_user(db)
    ds = await create_course(db, uni, subject="CS", number="3345", title="Data Structures")
    small = await create_course(db, uni, subject="CS", number="1336", title="Programming I")
    pending = await create_course(db, uni, subject="CS", number="4999", title="Pending Topics")
    pending.status = ContentStatus.HIDDEN
    async with arranged_by_owner(db):  # directory data (stage C)
        pending.created_by_id = creator.id
    dormant = await create_university(db)
    async with arranged_by_owner(db):  # directory data (stage C)
        dormant.is_active = False
    dormant_course = await create_course(db, dormant, subject="BIO", number="1000")
    for _ in range(5):
        student = await create_discoverable_user(
            db, preferences={"course_visibility": ProfileVisibility.MEMBERS}
        )
        await add_courses(db, student, ds, small)
    # A member who isn't discoverable is never counted.
    quiet = await create_user(db, preferences={"course_visibility": ProfileVisibility.MEMBERS})
    await add_courses(db, quiet, small)
    for status in (ContentStatus.VISIBLE, ContentStatus.HIDDEN):
        db.add(
            Question(
                author_id=creator.id,
                university_id=uni.id,
                course_id=ds.id,
                category=QuestionCategory.COURSES,
                title="How is the workload?",
                body="Asking before registering.",
                status=status,
            )
        )
    await db.flush()
    anon = await make_client()
    mine = await make_client(creator)

    body = await get_json(anon, f"/courses/{ds.id}")
    assert body["course"]["code"] == "CS 3345"
    assert body["university"] == {
        "id": str(uni.id),
        "slug": "ut-dallas",
        "name": "The University of Texas at Dallas",
        "short_name": "UTD",
    }
    assert body["question_count"] == 1
    assert body["student_count"] == 5
    assert (await get_json(anon, f"/courses/{small.id}"))["student_count"] == 5

    assert (await anon.get(f"{API}/courses/{pending.id}")).status_code == 404
    body = await get_json(mine, f"/courses/{pending.id}")
    assert body["course"]["pending_review"] is True
    assert body["student_count"] is None
    assert (await anon.get(f"{API}/courses/{dormant_course.id}")).status_code == 404
    assert (await anon.get(f"{API}/courses/{uuid.uuid4()}")).status_code == 404
    assert (await anon.get(f"{API}/courses/not-a-uuid")).status_code == 404


async def test_course_student_count_suppressed_below_five(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    uni = await create_utd(db)
    course = await create_course(db, uni)
    for _ in range(4):
        student = await create_discoverable_user(
            db, preferences={"course_visibility": ProfileVisibility.MEMBERS}
        )
        await add_courses(db, student, course)
    strict = await create_discoverable_user(
        db, preferences={"course_visibility": ProfileVisibility.CONNECTIONS}
    )
    await add_courses(db, strict, course)
    await db.commit()
    assert (await get_json(client, f"/courses/{course.id}"))["student_count"] is None


# --- Course submission ----------------------------------------------------------------------


async def test_create_course_normalizes_and_hides_until_approved(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    student = await create_user(db)
    await create_membership(db, student, uni)
    other = await create_user(db)
    mine = await make_client(student)
    theirs = await make_client(other)

    payload = {
        "university_id": str(uni.id),
        "subject": " cs ",
        "number": " 3345 ",
        "title": "  Data   Structures ",
    }
    response = await mine.post(f"{API}/courses", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["subject"] == "CS"
    assert body["number"] == "3345"
    assert body["code"] == "CS 3345"
    assert body["title"] == "Data Structures"
    assert body["data_source"] == "user_submitted"
    assert body["pending_review"] is True
    row = await db.scalar(select(Course).where(Course.id == uuid.UUID(body["id"])))
    assert row is not None
    assert row.status is ContentStatus.HIDDEN
    assert row.created_by_id == student.id
    assert row.code_compact == "CS3345"

    # The same code again returns the existing course (200), never a duplicate.
    response = await mine.post(
        f"{API}/courses", json={**payload, "subject": "CS", "title": "Something else"}
    )
    assert response.status_code == 200
    assert response.json()["id"] == body["id"]

    # Hidden from everyone else until a moderator approves it.
    scoped = {"university_id": str(uni.id)}
    assert (await get_json(theirs, "/courses", **scoped))["total"] == 0
    assert (await theirs.get(f"{API}/courses/{body['id']}")).status_code == 404
    assert codes(await get_json(mine, "/courses", **scoped)) == ["CS 3345"]


async def test_concurrent_course_submission_returns_the_winner(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simulate losing the race: the pre-insert lookup misses, the unique key rejects the
    insert inside the SAVEPOINT, and the existing course is returned instead."""
    uni = await create_utd(db)
    existing = await create_course(db, uni, subject="CS", number="2305", title="Discrete Math")
    student = await create_user(db)
    await create_membership(db, student, uni)
    client = await make_client(student)
    real_find = catalog_service._find_course
    calls = 0

    async def miss_first(*args: Any) -> Course | None:
        nonlocal calls
        calls += 1
        return None if calls == 1 else await real_find(*args)

    monkeypatch.setattr(catalog_service, "_find_course", miss_first)
    response = await client.post(
        f"{API}/courses",
        json={"university_id": str(uni.id), "subject": "CS", "number": "2305", "title": "DM"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["id"] == str(existing.id)
    assert calls == 2


async def test_create_course_returns_existing_course(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    existing = await create_course(db, uni, subject="CS", number="101L", title="Lab")
    removed = await create_course(db, uni, subject="CS", number="666", title="Removed")
    removed.status = ContentStatus.REMOVED
    alum = await create_user(db)
    await create_membership(db, alum, uni, relationship=MembershipRelationship.ALUMNI)
    client = await make_client(alum)

    response = await client.post(
        f"{API}/courses",
        json={"university_id": str(uni.id), "subject": "cs", "number": "101l", "title": "Lab"},
    )
    assert response.status_code == 200
    assert response.json()["id"] == str(existing.id)
    assert response.json()["pending_review"] is False

    response = await client.post(
        f"{API}/courses",
        json={"university_id": str(uni.id), "subject": "CS", "number": "666", "title": "Again"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "course_unavailable"


async def test_create_course_guards_and_validation(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    other_uni = await create_university(db)
    prospective = await create_user(db)
    await create_membership(db, prospective, uni, relationship=MembershipRelationship.PROSPECTIVE)
    unverified = await create_user(db, verified=False)
    await create_membership(db, unverified, uni)
    student = await create_user(db)
    await create_membership(db, student, uni)
    payload = {"university_id": str(uni.id), "subject": "CS", "number": "1200", "title": "Intro"}

    anon = await make_client()
    assert (await anon.post(f"{API}/courses", json=payload)).status_code == 401
    response = await (await make_client(unverified)).post(f"{API}/courses", json=payload)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_not_verified"
    response = await (await make_client(prospective)).post(f"{API}/courses", json=payload)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "membership_required"

    client = await make_client(student)
    response = await client.post(
        f"{API}/courses", json={**payload, "university_id": str(other_uni.id)}
    )
    assert response.status_code == 403  # no membership there
    response = await client.post(
        f"{API}/courses", json={**payload, "university_id": str(uuid.uuid4())}
    )
    assert response.status_code == 404
    for bad in (
        {"subject": "C$"},
        {"subject": ""},
        {"subject": "VERYLONGSUBJECT"},
        {"number": "33 45"},
        {"number": "1" * 13},
        {"title": " "},
        {"title": "x" * 201},
    ):
        response = await client.post(f"{API}/courses", json={**payload, **bad})
        assert response.status_code == 422, bad
    assert (await client.post(f"{API}/courses", json=payload)).status_code == 201


# --- Email-domain hint ----------------------------------------------------------------------


async def test_email_domain_check(db: AsyncSession, client: httpx.AsyncClient) -> None:
    utd = await create_utd(db)
    med = await create_university(db, name="UT Southwestern", domains=())
    await add_domain(db, med, "med.utdallas.edu")
    dormant = await create_university(db, domains=("dormant.edu",))
    async with arranged_by_owner(db):  # directory data (stage C)
        dormant.is_active = False
    await db.commit()

    async def check(email: str) -> dict[str, Any]:
        return await get_json(client, "/email-domains/check", email=email)

    for email in ("netid@utdallas.edu", "NetID@UTDallas.EDU", "x@cs.utdallas.edu"):
        body = await check(email)
        assert body["institutional"] is True, email
        assert body["university"]["id"] == str(utd.id), email
    # Longest accepted domain wins.
    assert (await check("x@med.utdallas.edu"))["university"]["id"] == str(med.id)
    # Look-alike domains never match a university (an unknown .edu is still institutional).
    assert await check("x@evilutdallas.edu") == {"institutional": True, "university": None}
    assert await check("x@utdallas.edu.evil.com") == {"institutional": False, "university": None}
    assert await check("someone@gmail.com") == {"institutional": False, "university": None}
    assert await check("not-an-email") == {"institutional": False, "university": None}
    assert await check("x@dormant.edu") == {"institutional": True, "university": None}
    assert (await client.get(f"{API}/email-domains/check")).status_code == 422
