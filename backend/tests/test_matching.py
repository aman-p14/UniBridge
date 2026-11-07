"""Matching: the reference scorer (formula, privacy, wording) and its parity with the SQL score.

``app.services.matching`` builds reasons and explanations for each returned card, while the
score on the card comes from SQL (``app.repositories.discovery_queries``). The parity test
below runs both over the same candidates and requires identical scores.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    AcademicYear,
    ContentStatus,
    CourseStatus,
    MembershipRelationship,
    MentorshipPreference,
    ProfileVisibility,
)
from app.models.profile import UserCourse, UserIntendedMajor
from app.services import discovery as discovery_service
from app.services import matching
from app.services.matching import (
    CandidateCourse,
    CandidateFacts,
    MatchComponents,
    MembershipFacts,
    ViewerFacts,
)
from tests.conftest import ClientFactory
from tests.factories import (
    add_courses,
    add_interests,
    create_course,
    create_interest,
    create_major,
    create_membership,
    create_university,
    create_user,
)
from tests.helpers_profiles import API, make_member

WEIGHTS = matching.Weights(major=30, courses=30, interests=20, journey=20)
U1, U2 = uuid.uuid4(), uuid.uuid4()
CS, MATH = uuid.uuid4(), uuid.uuid4()


def components(**overrides: Any) -> MatchComponents:
    base: dict[str, Any] = {
        "matched_major_ids": frozenset(),
        "shared_course_ids": frozenset(),
        "shared_interest_ids": frozenset(),
        "both_transfer": False,
        "transferred_from_ids": frozenset(),
        "mentorship": None,
        "same_academic_year": None,
    }
    base.update(overrides)
    return MatchComponents(**base)


def ids(n: int) -> frozenset[uuid.UUID]:
    return frozenset(uuid.uuid4() for _ in range(n))


# --- Formula -------------------------------------------------------------------------------


def test_weights_default_to_the_documented_values() -> None:
    assert matching.Weights.from_settings(get_settings()) == WEIGHTS


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, 0),
        ({"matched_major_ids": frozenset({CS})}, 30),
        ({"shared_course_ids": ids(1)}, 15),
        ({"shared_course_ids": ids(2)}, 30),
        ({"shared_course_ids": ids(5)}, 30),  # saturates at 2 courses
        ({"shared_interest_ids": ids(1)}, 20 / 3),
        ({"shared_interest_ids": ids(3)}, 20),
        ({"shared_interest_ids": ids(9)}, 20),  # saturates at 3 interests
        ({"both_transfer": True}, 10),
        ({"both_transfer": True, "transferred_from_ids": frozenset({U1})}, 15),
        (
            {
                "both_transfer": True,
                "transferred_from_ids": frozenset({U1}),
                "mentorship": matching.MentorshipMatch.OFFERS,
                "same_academic_year": AcademicYear.JUNIOR,
            },
            20,  # 25 journey points, capped at the journey weight
        ),
    ],
)
def test_raw_score_formula(overrides: dict[str, Any], expected: float) -> None:
    assert matching.raw_score(components(**overrides), WEIGHTS) == pytest.approx(expected)


@pytest.mark.parametrize(("raw", "shown"), [(0, 0), (6.49, 6), (6.5, 7), (6.67, 7), (99.6, 100)])
def test_display_score_rounds_half_up(raw: float, shown: int) -> None:
    assert matching.display_score(raw) == shown


# --- Viewer signals --------------------------------------------------------------------------


def test_viewer_courses_are_current_and_planned_only() -> None:
    current, planned, completed = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    viewer = ViewerFacts(
        user_id=uuid.uuid4(),
        courses={
            current: CourseStatus.CURRENT,
            planned: CourseStatus.PLANNED,
            completed: CourseStatus.COMPLETED,
        },
    )
    assert matching.derive_signals(viewer).course_ids == {current, planned}
    # A course filter replaces the viewer's own courses.
    only = uuid.uuid4()
    assert matching.derive_signals(viewer, course_filter=only).course_ids == {only}


def test_context_limits_majors_to_the_context_university() -> None:
    viewer = ViewerFacts(
        user_id=uuid.uuid4(),
        memberships=(
            MembershipFacts(U1, MembershipRelationship.ENROLLED, major_id=CS, is_public=True),
            MembershipFacts(U2, MembershipRelationship.PROSPECTIVE, major_id=MATH, is_public=True),
        ),
    )
    assert matching.derive_signals(viewer).major_ids == {CS, MATH}
    assert matching.derive_signals(viewer, context_university_ids=[U2]).major_ids == {MATH}


# --- Privacy on the candidate side -----------------------------------------------------------


def test_private_memberships_never_count() -> None:
    signals = matching.derive_signals(
        ViewerFacts(
            user_id=uuid.uuid4(),
            memberships=(MembershipFacts(U1, MembershipRelationship.ENROLLED, major_id=CS),),
        )
    )
    hidden = CandidateFacts(
        user_id=uuid.uuid4(),
        public_memberships=(
            MembershipFacts(U1, MembershipRelationship.ENROLLED, major_id=CS, is_public=False),
        ),
    )
    assert matching.evaluate(signals, hidden, WEIGHTS).score == 0


@pytest.mark.parametrize(
    ("visibility", "connected", "in_community", "counts"),
    [
        (ProfileVisibility.MEMBERS, False, False, True),
        (ProfileVisibility.UNIVERSITY, False, False, False),
        (ProfileVisibility.UNIVERSITY, False, True, True),
        (ProfileVisibility.CONNECTIONS, False, True, False),
        (ProfileVisibility.CONNECTIONS, True, False, True),
    ],
)
def test_candidate_courses_count_only_when_visible_to_the_viewer(
    visibility: ProfileVisibility, connected: bool, in_community: bool, counts: bool
) -> None:
    course = uuid.uuid4()
    signals = matching.derive_signals(
        ViewerFacts(user_id=uuid.uuid4(), courses={course: CourseStatus.CURRENT})
    )
    candidate = CandidateFacts(
        user_id=uuid.uuid4(),
        courses={course: CandidateCourse(CourseStatus.COMPLETED, catalog_visible=True)},
        course_visibility=visibility,
        connected=connected,
        in_viewer_community=in_community,
    )
    assert matching.evaluate(signals, candidate, WEIGHTS).score == (15 if counts else 0)


def test_pending_catalog_courses_never_count() -> None:
    course = uuid.uuid4()
    signals = matching.derive_signals(
        ViewerFacts(user_id=uuid.uuid4(), courses={course: CourseStatus.PLANNED})
    )
    candidate = CandidateFacts(
        user_id=uuid.uuid4(),
        courses={course: CandidateCourse(CourseStatus.COMPLETED, catalog_visible=False)},
        course_visibility=ProfileVisibility.MEMBERS,
    )
    assert matching.evaluate(signals, candidate, WEIGHTS).score == 0


# --- Wording -----------------------------------------------------------------------------------


def test_explanation_matches_the_spec_example() -> None:
    ai = uuid.uuid4()
    labels = matching.MatchLabels(major_names={CS: "Computer Science"}, interest_names={ai: "AI"})
    result = components(
        matched_major_ids=frozenset({CS}), shared_interest_ids=frozenset({ai}), both_transfer=True
    )
    assert matching.build_explanation(result, labels) == (
        "Recommended because you both study Computer Science, share an interest in AI, "
        "and this student has transfer experience."
    )
    assert [r.type for r in matching.build_reasons(result, labels)] == [
        matching.MatchReasonType.SAME_MAJOR,
        matching.MatchReasonType.SHARED_INTERESTS,
        matching.MatchReasonType.TRANSFER_EXPERIENCE,
    ]


def test_no_shared_signals_means_no_explanation() -> None:
    assert matching.build_explanation(components(), matching.MatchLabels()) is None
    assert matching.build_reasons(components(), matching.MatchLabels()) == []


# --- Parity: SQL score == reference score ---------------------------------------------------


async def test_sql_scores_match_the_reference_implementation(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    home = await create_university(db)
    other = await create_university(db)
    cs = await create_major(db, "Computer Science")
    math = await create_major(db, "Mathematics")
    c_current, c_planned, c_completed = [await create_course(db, home) for _ in range(3)]
    c_pending = await create_course(db, home)
    c_pending.status = ContentStatus.HIDDEN
    i1, i2, i3, i4 = [await create_interest(db) for _ in range(4)]

    viewer = await create_user(
        db,
        profile={"mentorship": MentorshipPreference.SEEKING, "academic_year": AcademicYear.JUNIOR},
    )
    viewer_membership = await create_membership(db, viewer, home, major=cs, verified=True)
    viewer_membership.is_transfer = True
    db.add(UserIntendedMajor(user_id=viewer.id, major_id=math.id))
    for course, status in (
        (c_current, CourseStatus.CURRENT),
        (c_planned, CourseStatus.PLANNED),
        (c_completed, CourseStatus.COMPLETED),
        (c_pending, CourseStatus.PLANNED),
    ):
        db.add(UserCourse(user_id=viewer.id, course_id=course.id, status=status))
    await add_interests(db, viewer, i1, i2, i3, i4)

    # Everything shared: 30 + 30 + 20 + min(20, 10 + 5 + 5) = 100.
    best = await make_member(
        db,
        home,
        major=cs,
        is_transfer=True,
        profile={"mentorship": MentorshipPreference.OFFERING, "academic_year": AcademicYear.JUNIOR},
    )
    await add_courses(db, best, c_current, c_planned)
    await add_interests(db, best, i1, i2, i3)
    # Same major, but on a private membership (never counts); one shared interest: 20/3 -> 7.
    private_major = await make_member(db, home, major=cs, is_public=False)
    await add_interests(db, private_major, i1)
    # Course hidden by course visibility; complementary mentorship only: 5.
    hidden_courses = await make_member(
        db,
        home,
        preferences={"course_visibility": ProfileVisibility.CONNECTIONS},
        profile={"mentorship": MentorshipPreference.BOTH},
    )
    await add_courses(db, hidden_courses, c_current)
    # Transfer student who came from the viewer's university: 10 + 5 = 15.
    transferred = await make_member(db)
    came_from_home = await create_membership(db, transferred, other, is_transfer=True)
    came_from_home.transferred_from_university_id = home.id
    await db.flush()
    # Two shared interests (13.33 -> 13); the viewer's *completed* course doesn't count.
    interests_only = await make_member(db, other)
    await add_interests(db, interests_only, i1, i4)
    await add_courses(db, interests_only, c_completed)
    # Shares only a course that is still pending review: 0.
    pending_only = await make_member(db, home)
    await add_courses(db, pending_only, c_pending)
    nothing = await make_member(db, other)

    client = await make_client(viewer)
    response = await client.get(f"{API}/students/search", params={"limit": 50})
    assert response.status_code == 200, response.text
    cards = {item["user"]["id"]: item for item in response.json()["items"]}

    expected = {
        best.id: 100,
        transferred.id: 15,
        interests_only.id: 13,
        private_major.id: 7,
        hidden_courses.id: 5,
        pending_only.id: 0,
        nothing.id: 0,
    }
    assert {uuid.UUID(k): v["match_score"] for k, v in cards.items()} == expected

    # The reference implementation computes the same scores from the privacy-filtered facts.
    viewer_data = await discovery_service.load_viewer(db, viewer.id)
    signals = matching.derive_signals(viewer_data.facts)
    page = await discovery_service.load_candidate_facts(db, viewer.id, list(expected), signals)
    weights = matching.Weights.from_settings(get_settings())
    reference = {
        user_id: matching.evaluate(signals, facts, weights).match_score
        for user_id, facts in page.facts.items()
    }
    assert reference == expected

    # Best first, ties broken by id; the top card explains itself.
    order = [uuid.UUID(item["user"]["id"]) for item in response.json()["items"]]
    assert order[:5] == [
        best.id,
        transferred.id,
        interests_only.id,
        private_major.id,
        hidden_courses.id,
    ]
    assert order[5:] == sorted([pending_only.id, nothing.id])
    top = cards[str(best.id)]
    assert {r["type"] for r in top["match_reasons"]} == {
        "same_major",
        "shared_courses",
        "shared_interests",
        "same_academic_year",
        "transfer_experience",
        "mentorship",
    }
    explanation = top["match_explanation"]
    assert explanation.startswith("Recommended because you both study Computer Science")
