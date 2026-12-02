"""Profiles: own profile, replace-set lists, public profile allow-list, saving, preferences."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import rate_limit
from app.core.enums import (
    AcademicYear,
    ContentStatus,
    CourseStatus,
    DataSource,
    MembershipRelationship,
    ProfileVisibility,
    UserStatus,
)
from app.core.rate_limit import RateLimit
from app.models.profile import Skill, StudentProfile, UserCourse, UserIntendedMajor
from app.models.saved import SavedProfile
from app.models.university import Course
from app.models.user import UserPreferences
from tests.conftest import ClientFactory
from tests.factories import (
    add_courses,
    add_interests,
    add_skills,
    create_course,
    create_discoverable_user,
    create_interest,
    create_major,
    create_membership,
    create_skill,
    create_university,
    create_user,
    set_status,
)
from tests.helpers_profiles import API, block, connect, open_conversation, send_request

# --- Own profile ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/profiles/me"),
        ("PATCH", "/profiles/me"),
        ("PUT", "/profiles/me/interests"),
        ("GET", "/profiles/me/courses"),
        ("GET", f"/profiles/{uuid.uuid4()}"),
        ("POST", f"/profiles/{uuid.uuid4()}/save"),
        ("GET", "/saved/profiles"),
        ("GET", "/preferences"),
        ("PATCH", "/preferences"),
        ("POST", "/onboarding/complete"),
    ],
)
async def test_endpoints_require_sign_in(client: Any, method: str, path: str) -> None:
    body = None if method == "GET" else {}
    response = await client.request(method, API + path, json=body)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


async def test_get_own_profile_returns_everything(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    major = await create_major(db, "Computer Science")
    user = await create_user(
        db,
        profile={
            "headline": "CS junior",
            "bio": "Hello there",
            "academic_year": AcademicYear.JUNIOR,
            "connection_goals": ["study_partners"],
        },
    )
    membership = await create_membership(db, user, university, major=major, verified=True)
    interests = [await create_interest(db) for _ in range(3)]
    await add_interests(db, user, *interests)
    skill = await create_skill(db)
    await add_skills(db, user, skill)
    current = await create_course(db, university)
    planned = await create_course(db, university)
    await add_courses(db, user, current, status=CourseStatus.CURRENT)
    db.add(
        UserCourse(
            user_id=user.id, course_id=planned.id, status=CourseStatus.PLANNED, term="Fall 2027"
        )
    )
    db.add(UserIntendedMajor(user_id=user.id, major_id=major.id))
    await db.flush()
    client = await make_client(user)

    response = await client.get(f"{API}/profiles/me")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user_id"] == str(user.id)
    assert body["headline"] == "CS junior"
    assert {i["id"] for i in body["interests"]} == {str(i.id) for i in interests}
    assert [s["id"] for s in body["skills"]] == [str(skill.id)]
    planned_entry = next(c for c in body["courses"] if c["course"]["id"] == str(planned.id))
    assert planned_entry["status"] == "planned"
    assert planned_entry["term"] == "Fall 2027"
    assert [m["name"] for m in body["intended_majors"]] == ["Computer Science"]
    assert [m["id"] for m in body["memberships"]] == [str(membership.id)]
    assert body["preferences"]["discoverable"] is False
    assert body["onboarding_completed"] is True
    assert body["completion"] == {"percent": 100, "missing": []}


async def test_completion_lists_missing_items(db: AsyncSession, make_client: ClientFactory) -> None:
    user = await create_user(db, onboarded=False)
    client = await make_client(user)
    completion = (await client.get(f"{API}/profiles/me")).json()["completion"]
    keys = [item["key"] for item in completion["missing"]]
    assert keys == [
        "headline",
        "bio",
        "membership",
        "major",
        "interests",
        "skills",
        "connection_goals",
        "discovery",
    ]
    assert completion["percent"] == 11  # 1 of 9 applicable items (the name)
    assert all(item["label"] and item["hint"] for item in completion["missing"])

    # Enrolled members are also asked for a year, courses and verification.
    await create_membership(db, user, await create_university(db))
    await db.commit()
    completion = (await client.get(f"{API}/profiles/me")).json()["completion"]
    keys = {item["key"] for item in completion["missing"]}
    assert {"academic_year", "courses", "verification"} <= keys
    assert "membership" not in keys


async def test_patch_profile_updates_and_clears(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    client = await make_client(user)
    response = await client.patch(
        f"{API}/profiles/me",
        json={
            "display_name": "  Ada   Lovelace ",
            "headline": "Math and CS",
            "bio": "Line one\nLine two",
            "pronouns": "she/her",
            "academic_year": "senior",
            "is_international": True,
            "mentorship": "offering",
            "available_to_help": True,
            "availability_note": "Evenings",
            "connection_goals": ["study_partners", "study_partners", "offer_mentorship"],
            "clubs": ["Robotics", "Chess"],
            "career_goals": "Research",
            "projects": [
                {
                    "name": "Compiler",
                    "description": "A toy compiler",
                    "url": "https://example.com/compiler",
                }
            ],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["display_name"] == "Ada Lovelace"
    assert body["bio"] == "Line one\nLine two"
    assert body["connection_goals"] == ["study_partners", "offer_mentorship"]
    assert body["projects"] == [
        {"name": "Compiler", "description": "A toy compiler", "url": "https://example.com/compiler"}
    ]
    assert body["mentorship"] == "offering"

    response = await client.patch(
        f"{API}/profiles/me", json={"headline": "", "bio": None, "pronouns": ""}
    )
    body = response.json()
    assert (body["headline"], body["bio"], body["pronouns"]) == (None, None, None)
    assert body["display_name"] == "Ada Lovelace"
    user_id = user.id
    db.expire_all()
    profile = (
        await db.execute(select(StudentProfile).where(StudentProfile.user_id == user_id))
    ).scalar_one()
    assert profile.clubs == ["Robotics", "Chess"]
    assert profile.career_goals == "Research"


@pytest.mark.parametrize(
    "payload",
    [
        {"display_name": "Official Admin"},
        {"display_name": None},
        {"display_name": "   "},
        {"mentorship": None},
        {"headline": "Verified ✓ student"},
        {"clubs": ["Chess"] * 11},
        {"clubs": ["x" * 61]},
        {"projects": [{"name": f"P{i}"} for i in range(6)]},
        {"projects": [{"name": "P", "url": "http://example.com"}]},
        {"projects": [{"name": "P", "url": "https://user:pw@example.com"}]},
        {"connection_goals": ["world_domination"]},
        {"bio": "x" * 1001},
        {"academic_year": "postdoc"},
    ],
)
async def test_patch_profile_validation(
    db: AsyncSession, make_client: ClientFactory, payload: dict[str, Any]
) -> None:
    client = await make_client(await create_user(db))
    response = await client.patch(f"{API}/profiles/me", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


# --- Replace-set lists -------------------------------------------------------------------


async def test_replace_interests_is_idempotent(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    a, b, c = [await create_interest(db) for _ in range(3)]
    client = await make_client(user)
    url = f"{API}/profiles/me/interests"

    response = await client.put(url, json={"interest_ids": [str(a.id), str(b.id)]})
    assert response.status_code == 200
    assert {i["id"] for i in response.json()} == {str(a.id), str(b.id)}
    payload = {"interest_ids": [str(b.id), str(c.id), str(c.id)]}
    first = await client.put(url, json=payload)
    second = await client.put(url, json=payload)  # double submit
    assert first.json() == second.json()
    assert {i["id"] for i in second.json()} == {str(b.id), str(c.id)}

    response = await client.put(url, json={"interest_ids": [str(uuid.uuid4())]})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unknown_interest"
    assert {i["id"] for i in (await client.get(f"{API}/profiles/me")).json()["interests"]} == {
        str(b.id),
        str(c.id),
    }
    too_many = {"interest_ids": [str(uuid.uuid4()) for _ in range(21)]}
    assert (await client.put(url, json=too_many)).status_code == 422
    assert (await client.put(url, json={"interest_ids": []})).json() == []


async def test_replace_skills_reuses_and_creates(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    db.add(Skill(name="Python", slug="python", is_curated=True))
    await create_skill(db, "SQL")  # slug has a suffix: matched by name
    await db.flush()
    client = await make_client(user)
    url = f"{API}/profiles/me/skills"

    response = await client.put(
        url, json={"skills": ["python", "sql", "Quantum Weaving", "quantum  weaving"]}
    )
    assert response.status_code == 200, response.text
    assert sorted(s["name"] for s in response.json()) == ["Python", "Quantum Weaving", "SQL"]
    db.expire_all()
    created = (await db.execute(select(Skill).where(Skill.slug == "quantum-weaving"))).scalar_one()
    assert created.is_curated is False

    response = await client.put(url, json={"skills": ["Python"]})
    assert [s["name"] for s in response.json()] == ["Python"]
    response = await client.put(url, json={"skills": ["Node.js", "ASP.NET", "Socket.io", "C#"]})
    assert response.status_code == 200
    assert len(response.json()) == 4


@pytest.mark.parametrize(
    "name", ["https://spam.example", "visit spam.com", "www.example.org", "a@b.co", "x" * 41]
)
async def test_skill_names_reject_links(
    db: AsyncSession, make_client: ClientFactory, name: str
) -> None:
    client = await make_client(await create_user(db))
    response = await client.put(f"{API}/profiles/me/skills", json={"skills": [name]})
    assert response.status_code == 422


async def test_only_new_skills_are_rate_limited(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(rate_limit.LIMITS, "skill_create_user", RateLimit(2, 3600))
    user = await create_user(db)
    await create_skill(db, "Go")
    client = await make_client(user)
    url = f"{API}/profiles/me/skills"
    for _ in range(3):  # existing skills never count
        assert (await client.put(url, json={"skills": ["Go"]})).status_code == 200
    assert (
        await client.put(url, json={"skills": ["Alpha Thing", "Beta Thing"]})
    ).status_code == 200
    response = await client.put(url, json={"skills": ["Gamma Thing"]})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"


async def test_replace_courses_validates_and_updates(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    user = await create_user(db)
    other = await create_user(db)
    visible = await create_course(db, university)
    own_hidden = Course(
        university_id=university.id,
        subject="CS",
        number="9001",
        title="My submission",
        data_source=DataSource.USER_SUBMITTED,
        status=ContentStatus.HIDDEN,
        created_by_id=user.id,
    )
    foreign_hidden = Course(
        university_id=university.id,
        subject="CS",
        number="9002",
        title="Someone else's submission",
        data_source=DataSource.USER_SUBMITTED,
        status=ContentStatus.HIDDEN,
        created_by_id=other.id,
    )
    db.add_all([own_hidden, foreign_hidden])
    await db.flush()
    client = await make_client(user)
    url = f"{API}/profiles/me/courses"

    response = await client.put(
        url,
        json={
            "courses": [
                {"course_id": str(visible.id), "status": "current", "term": "Fall 2026"},
                {"course_id": str(own_hidden.id), "status": "planned"},
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert len(response.json()) == 2
    response = await client.put(
        url, json={"courses": [{"course_id": str(foreign_hidden.id), "status": "completed"}]}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unknown_course"

    response = await client.put(
        url, json={"courses": [{"course_id": str(visible.id), "status": "completed"}]}
    )
    assert [(c["course"]["id"], c["status"], c["term"]) for c in response.json()] == [
        (str(visible.id), "completed", None)
    ]
    too_many = {"courses": [{"course_id": str(visible.id), "status": "current"}] * 61}
    assert (await client.put(url, json=too_many)).status_code == 422


async def test_replace_intended_majors(db: AsyncSession, make_client: ClientFactory) -> None:
    user = await create_user(db)
    majors = [await create_major(db) for _ in range(2)]
    client = await make_client(user)
    url = f"{API}/profiles/me/intended-majors"
    response = await client.put(url, json={"major_ids": [str(m.id) for m in majors]})
    assert response.status_code == 200
    assert {m["id"] for m in response.json()} == {str(m.id) for m in majors}
    response = await client.put(url, json={"major_ids": [str(uuid.uuid4())]})
    assert response.json()["error"]["code"] == "unknown_major"
    six = {"major_ids": [str(uuid.uuid4()) for _ in range(6)]}
    assert (await client.put(url, json=six)).status_code == 422


async def test_my_courses_peer_count_is_suppressed_below_five(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    popular = await create_course(db, university)
    quiet = await create_course(db, university)
    user = await create_user(db)
    await add_courses(db, user, popular, quiet, status=CourseStatus.CURRENT)
    open_courses = {"course_visibility": ProfileVisibility.MEMBERS}
    for _ in range(5):
        await add_courses(db, await create_discoverable_user(db, preferences=open_courses), popular)
    for _ in range(4):
        await add_courses(db, await create_discoverable_user(db, preferences=open_courses), quiet)
    # Not counted: not discoverable, or courses shown to their university only.
    await add_courses(db, await create_user(db, preferences=open_courses), quiet)
    await add_courses(db, await create_discoverable_user(db), quiet)
    client = await make_client(user)

    body = (await client.get(f"{API}/profiles/me/courses")).json()
    assert {entry["course"]["id"]: entry["peer_count"] for entry in body} == {
        str(popular.id): 5,
        str(quiet.id): None,
    }


# --- Someone else's profile ----------------------------------------------------------------


async def test_public_profile_field_allow_list(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    secret = await create_university(db)
    owner = await create_discoverable_user(
        db,
        preferences={"course_visibility": ProfileVisibility.MEMBERS},
        profile={"pronouns": "they/them", "is_international": False, "headline": "Hello"},
    )
    await create_membership(db, owner, university, verified=True)
    await create_membership(
        db,
        owner,
        secret,
        relationship=MembershipRelationship.PROSPECTIVE,
        is_primary=False,
        is_public=False,
    )
    course = await create_course(db, university)
    db.add(
        UserCourse(
            user_id=owner.id, course_id=course.id, status=CourseStatus.COMPLETED, term="Spring 2026"
        )
    )
    await db.flush()
    client = await make_client(await create_user(db))

    response = await client.get(f"{API}/profiles/{owner.id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert '"term"' not in response.text and "Spring 2026" not in response.text
    assert body["courses"] == [
        {
            "id": str(course.id),
            "university_id": str(university.id),
            "code": course.code,
            "title": course.title,
            "status": "completed",
        }
    ]
    assert [a["university_id"] for a in body["affiliations"]] == [str(university.id)]
    assert str(secret.id) not in response.text
    assert body["is_international"] is None
    assert "email" not in body and owner.email not in response.text
    assert body["pronouns"] == "they/them"

    profile = await db.get(StudentProfile, owner.id)
    assert profile is not None
    profile.is_international = True
    await db.commit()
    assert (await client.get(f"{API}/profiles/{owner.id}")).json()["is_international"] is True


async def test_public_profile_requires_verified_active_viewer(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    owner = await create_discoverable_user(db)
    unverified = await make_client(await create_user(db, verified=False))
    response = await unverified.get(f"{API}/profiles/{owner.id}")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_not_verified"
    restricted_user = await create_user(db)
    await set_status(db, restricted_user, UserStatus.RESTRICTED)
    restricted = await make_client(restricted_user)
    response = await restricted.get(f"{API}/profiles/{owner.id}")
    assert response.json()["error"]["code"] == "account_restricted"


async def test_invisible_profiles_all_return_the_same_404(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    viewer = await create_user(db)
    blocked = await create_discoverable_user(db)
    await block(db, viewer, blocked)
    blocker = await create_discoverable_user(db)
    await block(db, blocker, viewer)
    hidden = await create_discoverable_user(db, profile={"status": ContentStatus.HIDDEN})
    suspended = await create_discoverable_user(db)
    await set_status(db, suspended, UserStatus.SUSPENDED)
    private = await create_user(
        db, preferences={"profile_visibility": ProfileVisibility.CONNECTIONS}
    )
    community_only = await create_user(
        db, preferences={"profile_visibility": ProfileVisibility.UNIVERSITY}
    )
    await db.flush()
    client = await make_client(viewer)

    errors = set()
    for target in (blocked, blocker, hidden, suspended, private, community_only, None):
        target_id = target.id if target else uuid.uuid4()
        response = await client.get(f"{API}/profiles/{target_id}")
        assert response.status_code == 404
        errors.add((response.json()["error"]["code"], response.json()["error"]["message"]))
    assert len(errors) == 1


async def test_course_visibility_levels(db: AsyncSession, make_client: ClientFactory) -> None:
    university = await create_university(db)
    course = await create_course(db, university)
    pending_course = Course(
        university_id=university.id,
        subject="CS",
        number="9100",
        title="Pending",
        data_source=DataSource.USER_SUBMITTED,
        status=ContentStatus.HIDDEN,
    )
    db.add(pending_course)
    await db.flush()
    university_level = await create_discoverable_user(db)  # default: university
    await create_membership(db, university_level, university)
    await add_courses(db, university_level, course, pending_course)
    connections_level = await create_discoverable_user(
        db, preferences={"course_visibility": ProfileVisibility.CONNECTIONS}
    )
    await add_courses(db, connections_level, course)
    classmate = await create_user(db)
    await create_membership(db, classmate, university, verified=True)
    friend = await create_user(db)
    await connect(db, friend, connections_level)
    outsider = await create_user(db)

    def course_ids(response: Any) -> list[str] | None:
        courses = response.json()["courses"]
        return None if courses is None else [c["id"] for c in courses]

    as_outsider = await make_client(outsider)
    assert course_ids(await as_outsider.get(f"{API}/profiles/{university_level.id}")) is None
    assert course_ids(await as_outsider.get(f"{API}/profiles/{connections_level.id}")) is None
    as_classmate = await make_client(classmate)
    assert course_ids(await as_classmate.get(f"{API}/profiles/{university_level.id}")) == [
        str(course.id)
    ]
    assert course_ids(await as_classmate.get(f"{API}/profiles/{connections_level.id}")) is None
    as_friend = await make_client(friend)
    assert course_ids(await as_friend.get(f"{API}/profiles/{connections_level.id}")) == [
        str(course.id)
    ]
    as_owner = await make_client(university_level)
    own = course_ids(await as_owner.get(f"{API}/profiles/{university_level.id}"))
    assert own is not None and str(pending_course.id) in own


async def test_viewer_context_states(db: AsyncSession, make_client: ClientFactory) -> None:
    viewer = await create_user(db)
    stranger = await create_discoverable_user(db)
    outgoing = await create_discoverable_user(db)
    outgoing_request = await send_request(db, viewer, outgoing)
    incoming = await create_discoverable_user(db)
    incoming_request = await send_request(db, incoming, viewer)
    friend = await create_discoverable_user(db)
    connection = await connect(db, viewer, friend)
    conversation = await open_conversation(db, viewer, friend)
    db.add(SavedProfile(user_id=viewer.id, saved_user_id=stranger.id))
    await db.flush()
    client = await make_client(viewer)

    async def context(user_id: uuid.UUID) -> dict[str, Any]:
        response = await client.get(f"{API}/profiles/{user_id}")
        assert response.status_code == 200, response.text
        return response.json()["viewer_context"]

    assert await context(stranger.id) == {
        "connection_status": "none",
        "connection_id": None,
        "pending_request_id": None,
        "request_direction": None,
        "is_saved": True,
        "can_request": True,
        "cannot_request_reason": None,
        "can_ask_question": True,
        "can_message": False,
        "conversation_id": None,
    }
    out = await context(outgoing.id)
    assert out["connection_status"] == "pending_outgoing"
    assert out["pending_request_id"] == str(outgoing_request.id)
    assert out["request_direction"] == "outgoing"
    assert (out["can_request"], out["cannot_request_reason"]) == (False, "request_pending")
    inc = await context(incoming.id)
    assert inc["connection_status"] == "pending_incoming"
    assert inc["pending_request_id"] == str(incoming_request.id)
    assert inc["request_direction"] == "incoming"
    assert inc["cannot_request_reason"] == "reverse_request_pending"
    conn = await context(friend.id)
    assert conn["connection_status"] == "connected"
    assert conn["connection_id"] == str(connection.id)
    assert conn["can_message"] is True
    assert conn["conversation_id"] == str(conversation.id)
    assert conn["cannot_request_reason"] == "already_connected"
    own = await context(viewer.id)
    assert (own["connection_status"], own["can_request"]) == ("none", False)
    assert own["cannot_request_reason"] == "self"


async def test_profile_views_are_rate_limited(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Limit 1: in tests a GET's counter rolls back with the request's SAVEPOINT unless the
    # request commits, so only the first hit is guaranteed to persist.
    monkeypatch.setitem(rate_limit.LIMITS, "profile_view_user", RateLimit(1, 86400))
    owner = await create_discoverable_user(db)
    client = await make_client(await create_user(db))
    assert (await client.get(f"{API}/profiles/{owner.id}")).status_code == 200
    response = await client.get(f"{API}/profiles/{owner.id}")
    assert response.status_code == 429
    assert "retry-after" in response.headers


# --- Saved profiles -----------------------------------------------------------------------


async def _saved_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    stmt = select(func.count()).select_from(SavedProfile).where(SavedProfile.user_id == user_id)
    return int((await db.execute(stmt)).scalar_one())


async def test_save_requires_a_visible_profile_and_is_idempotent(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    viewer = await create_user(db)
    owner = await create_discoverable_user(db)
    private = await create_user(
        db, preferences={"profile_visibility": ProfileVisibility.CONNECTIONS}
    )
    client = await make_client(viewer)
    url = f"{API}/profiles/{owner.id}/save"

    assert (await client.post(url)).status_code == 204
    assert (await client.post(url)).status_code == 204
    assert await _saved_count(db, viewer.id) == 1
    assert (await client.post(f"{API}/profiles/{private.id}/save")).status_code == 404
    assert (await client.post(f"{API}/profiles/{uuid.uuid4()}/save")).status_code == 404
    response = await client.post(f"{API}/profiles/{viewer.id}/save")
    assert response.json()["error"]["code"] == "cannot_save_self"
    assert (await client.delete(url)).status_code == 204
    assert (await client.delete(url)).status_code == 204
    assert await _saved_count(db, viewer.id) == 0
    unverified = await make_client(await create_user(db, verified=False))
    assert (await unverified.post(url)).status_code == 403


async def test_saved_profiles_list_reapplies_visibility(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    viewer = await create_user(db)
    members = [await create_discoverable_user(db) for _ in range(3)]
    for member in members:
        db.add(SavedProfile(user_id=viewer.id, saved_user_id=member.id))
    await db.flush()
    client = await make_client(viewer)
    expected = sorted(str(m.id) for m in members)  # same created_at: ordered by id

    body = (await client.get(f"{API}/saved/profiles")).json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == expected
    page = (await client.get(f"{API}/saved/profiles", params={"limit": 1, "offset": 1})).json()
    assert [item["id"] for item in page["items"]] == expected[1:2]

    keep, hide, blocker = members
    await block(db, blocker, viewer)
    profile = await db.get(StudentProfile, hide.id)
    assert profile is not None
    profile.status = ContentStatus.HIDDEN
    await db.commit()
    body = (await client.get(f"{API}/saved/profiles")).json()
    assert body["total"] == 1
    assert [item["id"] for item in body["items"]] == [str(keep.id)]
    assert body["items"][0]["masked"] is False


# --- Preferences --------------------------------------------------------------------------


async def test_preferences_get_and_patch(db: AsyncSession, make_client: ClientFactory) -> None:
    user = await create_user(db)
    membership = await create_membership(db, user, await create_university(db))
    stranger = await create_user(db)
    foreign = await create_membership(db, stranger, await create_university(db))
    client = await make_client(user)
    url = f"{API}/preferences"

    body = (await client.get(url)).json()
    assert set(body) == {
        "discoverable",
        "profile_visibility",
        "course_visibility",
        "accepts_connection_requests",
        "accepts_prospective_questions",
        "show_academic_context",
        "email_connection_requests",
        "email_connection_accepted",
        "email_messages",
        "email_answers",
        "active_membership_id",
    }
    response = await client.patch(
        url,
        json={
            "discoverable": True,
            "course_visibility": "members",
            "email_messages": False,
            "active_membership_id": str(membership.id),
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["discoverable"] is True and body["course_visibility"] == "members"
    assert body["email_messages"] is False
    assert body["active_membership_id"] == str(membership.id)

    response = await client.patch(url, json={"active_membership_id": str(foreign.id)})
    assert response.status_code == 404
    assert (await client.patch(url, json={"discoverable": None})).status_code == 422
    assert (await client.patch(url, json={"profile_visibility": "everyone"})).status_code == 422
    response = await client.patch(url, json={"active_membership_id": None})
    assert response.json()["active_membership_id"] is None
    user_id = user.id
    db.expire_all()
    prefs = (
        await db.execute(select(UserPreferences).where(UserPreferences.user_id == user_id))
    ).scalar_one()
    assert prefs.discoverable is True
    assert prefs.active_membership_id is None
