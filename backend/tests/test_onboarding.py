"""POST /onboarding/complete: one transaction for every onboarding step."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import rate_limit
from app.core.enums import ContentStatus, DataSource, MembershipRelationship
from app.core.rate_limit import RateLimit
from app.models.membership import UniversityMembership
from app.models.saved import SavedUniversity
from app.models.university import Course
from app.models.user import User
from tests.conftest import ClientFactory
from tests.factories import (
    arranged_by_owner,
    create_course,
    create_interest,
    create_major,
    create_membership,
    create_university,
    create_user,
)
from tests.helpers_profiles import API

URL = f"{API}/onboarding/complete"


async def _membership_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    stmt = select(func.count()).where(UniversityMembership.user_id == user_id)
    return int((await db.execute(stmt)).scalar_one())


async def test_onboarding_applies_every_step(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_university(db)
    collin = await create_university(db)
    dream = await create_university(db)
    cs = await create_major(db)
    math = await create_major(db)
    course = await create_course(db, utd)
    interests = [await create_interest(db) for _ in range(3)]
    user = await create_user(db, onboarded=False)
    user_id, utd_id, dream_id = user.id, utd.id, dream.id
    client = await make_client(user)
    payload: dict[str, Any] = {
        "goals": ["attending", "exploring", "attending"],
        "memberships": [
            {
                "university_id": str(dream.id),
                "relationship": "prospective",
                "major_id": str(math.id),
            },
            {
                "university_id": str(utd.id),
                "relationship": "enrolled",
                "major_id": str(cs.id),
                "start_year": 2024,
                "graduation_year": 2027,
                "is_transfer": True,
                "transferred_from_university_id": str(collin.id),
            },
        ],
        "intended_major_ids": [str(math.id)],
        "academic_year": "junior",
        "courses": [{"course_id": str(course.id), "status": "current", "term": "Fall 2026"}],
        "new_courses": [
            {"university_id": str(utd.id), "subject": " cs ", "number": "4999", "title": "Topics"}
        ],
        "interest_ids": [str(i.id) for i in interests],
        "skills": ["Python", "Leadership"],
        "connection_goals": ["study_partners", "advise_prospective"],
        "mentorship": "offering",
        "available_to_help": True,
        "preferences": {
            "discoverable": True,
            "course_visibility": "members",
            "accepts_prospective_questions": False,
        },
    }

    response = await client.post(URL, json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["onboarding_completed"] is True
    assert body["onboarding_goals"] == ["attending", "exploring"]
    memberships = {m["university"]["id"]: m for m in body["memberships"]}
    enrolled, considered = memberships[str(utd.id)], memberships[str(dream.id)]
    assert (enrolled["is_primary"], enrolled["is_public"]) == (True, True)
    assert (considered["is_primary"], considered["is_public"]) == (False, False)
    assert enrolled["transferred_from"]["id"] == str(collin.id)
    assert enrolled["major"]["id"] == str(cs.id)
    prefs = body["preferences"]
    assert prefs["active_membership_id"] == enrolled["id"]
    assert prefs["discoverable"] is True and prefs["course_visibility"] == "members"
    assert prefs["accepts_prospective_questions"] is False
    assert body["academic_year"] == "junior"
    assert body["mentorship"] == "offering" and body["available_to_help"] is True
    assert body["connection_goals"] == ["study_partners", "advise_prospective"]
    assert {i["id"] for i in body["interests"]} == {str(i.id) for i in interests}
    assert sorted(s["name"] for s in body["skills"]) == ["Leadership", "Python"]
    assert [m["id"] for m in body["intended_majors"]] == [str(math.id)]
    courses = {c["course"]["code"]: c for c in body["courses"]}
    assert courses[course.code]["term"] == "Fall 2026"
    assert courses["CS 4999"]["status"] == "completed"

    db.expire_all()
    new_course = (
        await db.execute(
            select(Course).where(Course.university_id == utd_id, Course.number == "4999")
        )
    ).scalar_one()
    assert new_course.subject == "CS"
    assert new_course.status is ContentStatus.HIDDEN
    assert new_course.data_source is DataSource.USER_SUBMITTED
    assert new_course.created_by_id == user_id
    saved = (
        await db.execute(
            select(SavedUniversity.university_id).where(SavedUniversity.user_id == user_id)
        )
    ).scalars()
    assert set(saved) == {dream_id}
    completed_at = (
        await db.execute(select(User.onboarding_completed_at).where(User.id == user_id))
    ).scalar_one()
    assert completed_at is not None


async def test_onboarding_upserts_existing_membership(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_university(db)
    other = await create_university(db)
    user = await create_user(db, onboarded=False)
    existing = await create_membership(
        db, user, utd, relationship=MembershipRelationship.PROSPECTIVE, is_public=False
    )
    existing_id, user_id = existing.id, user.id
    client = await make_client(user)

    response = await client.post(
        URL,
        json={
            "memberships": [
                {"university_id": str(utd.id), "relationship": "enrolled"},
                {
                    "university_id": str(other.id),
                    "relationship": "alumni",
                    "is_primary": True,
                    "is_public": True,
                },
            ]
        },
    )
    assert response.status_code == 200, response.text
    memberships = {m["university"]["id"]: m for m in response.json()["memberships"]}
    updated = memberships[str(utd.id)]
    assert updated["id"] == str(existing_id)
    assert updated["relationship"] == "enrolled"
    assert (updated["is_primary"], updated["is_public"]) == (False, False)
    assert memberships[str(other.id)]["is_primary"] is True
    assert (
        response.json()["preferences"]["active_membership_id"] == memberships[str(other.id)]["id"]
    )
    assert await _membership_count(db, user_id) == 2
    # Running it again doesn't duplicate anything.
    assert (await client.post(URL, json={"memberships": []})).status_code == 200
    assert await _membership_count(db, user_id) == 2


async def test_onboarding_primary_defaults_to_first_enrolled_or_alumni(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    first = await create_university(db)
    second = await create_university(db)
    client = await make_client(await create_user(db, onboarded=False))
    response = await client.post(
        URL,
        json={
            "memberships": [
                {"university_id": str(first.id), "relationship": "admitted"},
                {"university_id": str(second.id), "relationship": "alumni"},
            ]
        },
    )
    assert response.status_code == 200, response.text
    memberships = {m["university"]["id"]: m for m in response.json()["memberships"]}
    assert (
        memberships[str(second.id)]["is_primary"],
        memberships[str(second.id)]["is_public"],
    ) == (
        True,
        True,
    )
    assert memberships[str(first.id)]["is_public"] is False
    prefs = response.json()["preferences"]
    assert prefs["active_membership_id"] == memberships[str(second.id)]["id"]


async def test_onboarding_is_atomic(db: AsyncSession, make_client: ClientFactory) -> None:
    university = await create_university(db)
    user = await create_user(db, onboarded=False)
    user_id = user.id
    client = await make_client(user)
    response = await client.post(
        URL,
        json={
            "goals": ["exploring"],
            "memberships": [{"university_id": str(university.id), "relationship": "enrolled"}],
            "interest_ids": [str(uuid.uuid4())],
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unknown_interest"
    assert await _membership_count(db, user_id) == 0
    completed_at = (
        await db.execute(select(User.onboarding_completed_at).where(User.id == user_id))
    ).scalar_one()
    assert completed_at is None


async def test_new_courses_need_an_enrolled_or_alumni_membership(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    user = await create_user(db, onboarded=False)
    user_id = user.id
    client = await make_client(user)
    response = await client.post(
        URL,
        json={
            "memberships": [{"university_id": str(university.id), "relationship": "prospective"}],
            "new_courses": [
                {"university_id": str(university.id), "subject": "CS", "number": "1", "title": "X1"}
            ],
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "course_university_not_allowed"
    assert await _membership_count(db, user_id) == 0


async def test_existing_course_is_reused(db: AsyncSession, make_client: ClientFactory) -> None:
    university = await create_university(db)
    course = await create_course(db, university, subject="MATH", number="2414")
    user = await create_user(db, onboarded=False)
    await create_membership(db, user, university)
    client = await make_client(user)
    response = await client.post(
        URL,
        json={
            "new_courses": [
                {
                    "university_id": str(university.id),
                    "subject": "math",
                    "number": "2414",
                    "title": "Calculus II",
                    "status": "current",
                }
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert [(c["course"]["id"], c["status"]) for c in response.json()["courses"]] == [
        (str(course.id), "current")
    ]


async def test_new_courses_are_rate_limited(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(rate_limit.LIMITS, "course_create_user", RateLimit(1, 86400))
    university = await create_university(db)
    user = await create_user(db, onboarded=False)
    await create_membership(db, user, university)
    client = await make_client(user)
    new_courses = [
        {"university_id": str(university.id), "subject": "CS", "number": n, "title": "Topics"}
        for n in ("7001", "7002")
    ]
    response = await client.post(URL, json={"new_courses": new_courses})
    assert response.status_code == 429


@pytest.mark.parametrize(
    "payload",
    [
        {"memberships": [{"university_id": "U1", "relationship": "enrolled"}] * 2},
        {
            "memberships": [
                {"university_id": "U1", "relationship": "enrolled", "is_primary": True},
                {"university_id": "U2", "relationship": "alumni", "is_primary": True},
            ]
        },
        {"memberships": [{"university_id": "U1", "relationship": "enrolled"}] * 7},
        {
            "memberships": [
                {
                    "university_id": "U1",
                    "relationship": "enrolled",
                    "transferred_from_university_id": "U2",
                }
            ]
        },
        {
            "memberships": [
                {
                    "university_id": "U1",
                    "relationship": "enrolled",
                    "start_year": 2025,
                    "graduation_year": 2024,
                }
            ]
        },
        {"memberships": [{"university_id": "U1", "relationship": "student"}]},
        {"goals": ["sightseeing"]},
        {"intended_major_ids": ["U1"] * 6},
        {"new_courses": [{"university_id": "U1", "subject": "C$", "number": "1", "title": "Ab"}]},
    ],
)
async def test_onboarding_validation(
    db: AsyncSession, make_client: ClientFactory, payload: dict[str, Any]
) -> None:
    ids = {"U1": str(uuid.uuid4()), "U2": str(uuid.uuid4())}

    def resolve(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: resolve(v) for k, v in value.items()}
        if isinstance(value, list):
            return [resolve(v) for v in value]
        return ids.get(value, value) if isinstance(value, str) else value

    client = await make_client(await create_user(db, onboarded=False))
    response = await client.post(URL, json=resolve(payload))
    assert response.status_code == 422, response.text


async def test_unknown_or_inactive_university_is_rejected(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    inactive = await create_university(db)
    async with arranged_by_owner(db):  # directory data (stage C)
        inactive.is_active = False
    await db.flush()
    client = await make_client(await create_user(db, onboarded=False))
    for university_id in (uuid.uuid4(), inactive.id):
        response = await client.post(
            URL,
            json={
                "memberships": [{"university_id": str(university_id), "relationship": "enrolled"}]
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "unknown_university"
