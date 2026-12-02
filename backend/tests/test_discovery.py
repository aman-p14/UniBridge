"""Discovery endpoints: who can be found (eligibility, visibility, blocks), filters, guards.

Scoring itself is covered by ``test_matching.py``; these tests are about privacy: hidden,
blocked, suspended, non-discoverable and out-of-community members must never be listed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    ContentStatus,
    CourseStatus,
    MembershipRelationship,
    ProfileVisibility,
    UserStatus,
    VerificationScope,
    VerificationState,
)
from tests.conftest import ClientFactory
from tests.factories import (
    add_courses,
    add_interests,
    arranged_by_owner,
    create_course,
    create_discoverable_user,
    create_interest,
    create_major,
    create_membership,
    create_university,
    create_user,
    set_status,
)
from tests.helpers_profiles import API, block, card_ids, connect, make_member, send_request


async def ids(client: Any, path: str, **params: Any) -> set[str]:
    response = await client.get(f"{API}{path}", params=params)
    assert response.status_code == 200, response.text
    return set(card_ids(response.json()))


# --- Guards --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/students/search",
        "/students/recommendations",
        f"/universities/{uuid.uuid4()}/students",
        f"/courses/{uuid.uuid4()}/students",
    ],
)
async def test_discovery_requires_sign_in(client: Any, path: str) -> None:
    response = await client.get(f"{API}{path}")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


@pytest.mark.parametrize("path", ["/students/search", "/students/recommendations"])
async def test_discovery_requires_a_verified_account_email(
    db: AsyncSession, make_client: ClientFactory, path: str
) -> None:
    client = await make_client(await create_user(db, verified=False))
    response = await client.get(f"{API}{path}")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_not_verified"


async def test_restricted_accounts_cannot_browse_members(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    viewer = await create_user(db)
    await set_status(db, viewer, UserStatus.RESTRICTED)
    client = await make_client(viewer)
    response = await client.get(f"{API}/students/search")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_restricted"


async def test_unknown_university_or_course_is_404(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    client = await make_client(await create_user(db))
    for path in (f"/universities/{uuid.uuid4()}/students", f"/courses/{uuid.uuid4()}/students"):
        response = await client.get(f"{API}{path}")
        assert response.status_code == 404, path


# --- Eligibility & visibility ----------------------------------------------------------------


async def test_search_lists_only_eligible_members(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    viewer = await create_discoverable_user(db)  # discoverable viewers still never see themselves
    listed = await make_member(db, university)

    not_discoverable = await make_member(db, university, discoverable=False)
    unverified_email = await create_discoverable_user(db, verified=False)
    suspended = await make_member(db, university)
    await set_status(db, suspended, UserStatus.SUSPENDED)
    hidden_profile = await make_member(db, university, profile={"status": ContentStatus.HIDDEN})
    blocked_by_viewer = await make_member(db, university)
    await block(db, viewer, blocked_by_viewer)
    blocks_viewer = await make_member(db, university)
    await block(db, blocks_viewer, viewer)
    connections_only = await make_member(
        db, university, preferences={"profile_visibility": ProfileVisibility.CONNECTIONS}
    )
    connected_private = await make_member(
        db, university, preferences={"profile_visibility": ProfileVisibility.CONNECTIONS}
    )
    await connect(db, viewer, connected_private)

    client = await make_client(viewer)
    found = await ids(client, "/students/search", limit=50)
    assert found == {str(listed.id), str(connected_private.id)}
    excluded = (
        viewer,
        not_discoverable,
        unverified_email,
        suspended,
        hidden_profile,
        blocked_by_viewer,
        blocks_viewer,
        connections_only,
    )
    assert not found & {str(u.id) for u in excluded}
    # The total counts the same eligible set (no hidden members leak through counts).
    total = (await client.get(f"{API}/students/search")).json()["total"]
    assert total == 2


async def test_university_visibility_needs_verified_evidence_at_a_shared_university(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    owner = await make_member(
        db, university, preferences={"profile_visibility": ProfileVisibility.UNIVERSITY}
    )
    viewer = await create_user(db)
    membership = await create_membership(db, viewer, university, verified=False)
    client = await make_client(viewer)

    # A self-reported affiliation doesn't unlock "my university community" profiles...
    assert str(owner.id) not in await ids(client, "/students/search")
    # ...a verified enrolled/alumni one does.
    now = datetime.now(UTC)
    membership.verified_at = now
    membership.verification_expires_at = now + timedelta(days=365)
    membership.verified_domain = "example.edu"
    membership.verification_state = VerificationState.TRUSTED
    membership.verification_scope = VerificationScope.INSTITUTION
    await db.commit()
    assert str(owner.id) in await ids(client, "/students/search")


async def test_membership_filters_match_one_membership_row(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """Enrolled Math at A + prospective CS at B must not match relationship=enrolled&major=CS."""
    a, b = await create_university(db), await create_university(db)
    cs, math = await create_major(db, "Computer Science"), await create_major(db, "Mathematics")
    member = await make_member(db, a, major=math, relationship=MembershipRelationship.ENROLLED)
    await create_membership(
        db, member, b, major=cs, relationship=MembershipRelationship.PROSPECTIVE, is_primary=False
    )
    client = await make_client(await create_user(db))

    enrolled_cs = {"relationship": "enrolled", "major_id": str(cs.id)}
    prospective_cs = {"relationship": "prospective", "major_id": str(cs.id)}
    assert await ids(client, "/students/search", **enrolled_cs) == set()
    assert await ids(client, "/students/search", **prospective_cs) == {str(member.id)}
    assert (
        await ids(client, "/students/search", university_id=str(b.id), relationship="enrolled")
        == set()
    )


async def test_private_memberships_are_never_matched_or_shown(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    member = await make_member(db, university, is_public=False)
    client = await make_client(await create_user(db))

    assert await ids(client, "/students/search", university_id=str(university.id)) == set()
    response = await client.get(f"{API}/students/search")
    card = next(c for c in response.json()["items"] if c["user"]["id"] == str(member.id))
    assert card["affiliation"] is None
    assert card["user"]["affiliation"] is None


async def test_text_search_matches_names(db: AsyncSession, make_client: ClientFactory) -> None:
    zelda = await make_member(db, display_name="Zelda Hyrule")
    await make_member(db, display_name="Link Kokiri")
    client = await make_client(await create_user(db))
    assert await ids(client, "/students/search", q="zelda") == {str(zelda.id)}


async def test_name_search_lists_the_exact_name_first(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """Among similar names, whoever's name *is* the query comes first, even with a lower match
    score; then names containing it; then other matches (here: a bio mention)."""
    university = await create_university(db)
    cs = await create_major(db, "Computer Science")
    viewer = await create_user(db)
    await create_membership(db, viewer, university, major=cs)
    exact = await make_member(db, display_name="Alex Rivera")  # match score 0
    contains = await make_member(db, university, major=cs, display_name="Alex Rivera Jr")
    mentions = await make_member(
        db, university, major=cs, display_name="Sam Other", profile={"bio": "Ask about Alex Rivera"}
    )
    # Distinct join dates (rows created in one transaction would share a timestamp).
    now = datetime.now(UTC)
    async with arranged_by_owner(db):  # backdated accounts (no runtime role edits created_at)
        for days, user in ((3, exact), (2, contains), (1, mentions)):
            user.created_at = now - timedelta(days=days)
    client = await make_client(viewer)

    response = await client.get(f"{API}/students/search", params={"q": "alex rivera"})
    ordered = card_ids(response.json())
    assert ordered == [str(exact.id), str(contains.id), str(mentions.id)]
    scores = {item["user"]["id"]: item["match_score"] for item in response.json()["items"]}
    assert scores[str(exact.id)] < scores[str(contains.id)]
    # An explicit "recent" sort is not reordered by name.
    recent = await client.get(
        f"{API}/students/search", params={"q": "alex rivera", "sort": "recent"}
    )
    assert card_ids(recent.json()) == [str(mentions.id), str(contains.id), str(exact.id)]


async def test_people_search_offset_is_capped(db: AsyncSession, make_client: ClientFactory) -> None:
    client = await make_client(await create_user(db))
    response = await client.get(f"{API}/students/search", params={"offset": 5000})
    assert response.status_code == 200
    assert response.json()["offset"] == get_settings().people_search_max_offset


# --- University & course student lists ------------------------------------------------------


async def test_university_students_default_to_verified_members(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    verified = await make_member(db, university, verified=True)
    self_reported = await make_member(db, university, verified=False)
    client = await make_client(await create_user(db))
    path = f"/universities/{university.id}/students"
    assert await ids(client, path) == {str(verified.id)}
    assert await ids(client, path, verified_only="false") == {
        str(verified.id),
        str(self_reported.id),
    }


async def test_course_students_respect_course_visibility(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    course = await create_course(db, university)
    open_courses = await make_member(
        db, university, preferences={"course_visibility": ProfileVisibility.MEMBERS}
    )
    await add_courses(db, open_courses, course)
    private_courses = await make_member(
        db, university, preferences={"course_visibility": ProfileVisibility.CONNECTIONS}
    )
    await add_courses(db, private_courses, course)
    only_planned = await make_member(
        db, university, preferences={"course_visibility": ProfileVisibility.MEMBERS}
    )
    await add_courses(db, only_planned, course, status=CourseStatus.PLANNED)
    client = await make_client(await create_user(db))
    assert await ids(client, f"/courses/{course.id}/students") == {str(open_courses.id)}


# --- Recommendations ---------------------------------------------------------------------------


async def test_recommendations_skip_connected_pending_and_closed_members(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    viewer = await create_user(db)
    eligible = await make_member(db, university, verified=True)
    connected = await make_member(db, university, verified=True)
    await connect(db, viewer, connected)
    pending_out = await make_member(db, university, verified=True)
    await send_request(db, viewer, pending_out)
    pending_in = await make_member(db, university, verified=True)
    await send_request(db, pending_in, viewer)
    closed = await make_member(
        db, university, verified=True, preferences={"accepts_connection_requests": False}
    )
    self_reported = await make_member(db, university, verified=False)

    client = await make_client(viewer)
    found = await ids(client, "/students/recommendations", limit=50)
    assert get_settings().recommendations_require_verified is True
    assert found == {str(eligible.id)}
    assert not found & {
        str(u.id) for u in (connected, pending_out, pending_in, closed, self_reported)
    }


async def test_recommendations_can_include_self_reported_members_when_configured(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RECOMMENDATIONS_REQUIRE_VERIFIED=false is a local-development convenience (demo data)."""
    monkeypatch.setattr(get_settings(), "recommendations_require_verified", False)
    university = await create_university(db)
    self_reported = await make_member(db, university, verified=False)
    client = await make_client(await create_user(db))
    assert await ids(client, "/students/recommendations") == {str(self_reported.id)}


async def test_recommendation_scope_active_uses_the_active_membership(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    home, other = await create_university(db), await create_university(db)
    at_home = await make_member(db, home, verified=True)
    elsewhere = await make_member(db, other, verified=True)
    viewer = await create_user(db)
    await create_membership(db, viewer, home)
    client = await make_client(viewer)

    assert await ids(client, "/students/recommendations", scope="active") == {str(at_home.id)}
    overall = await ids(client, "/students/recommendations")
    assert overall == {str(at_home.id), str(elsewhere.id)}
    explicit = await ids(client, "/students/recommendations", university_id=str(other.id))
    assert explicit == {str(elsewhere.id)}


# --- Recommendation reasons (hardening batch 3) -------------------------------------------------
# The cards' "why you might connect" evidence comes only from these fields. Members who share
# nothing still arrive with the fields present and empty, so the UI can tell "nothing in common"
# apart from "the data didn't arrive", and never invents a reason.


async def _recommendations(client: Any, **params: Any) -> list[dict[str, Any]]:
    response = await client.get(f"{API}/students/recommendations", params={"limit": 50, **params})
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


async def test_recommendation_cards_carry_reasons_only_from_shared_signals(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    computing = await create_major(db, university=university)
    other_major = await create_major(db, university=university)
    robotics = await create_interest(db)
    course = await create_course(db, university)
    viewer = await create_user(db)
    await create_membership(db, viewer, university, major=computing)
    await add_interests(db, viewer, robotics)
    await add_courses(db, viewer, course, status=CourseStatus.CURRENT)

    shares = await make_member(
        db,
        university,
        major=computing,
        preferences={"course_visibility": ProfileVisibility.MEMBERS},
    )
    await add_interests(db, shares, robotics)
    await add_courses(db, shares, course)
    shares_nothing = await make_member(db, university, major=other_major)

    cards = await _recommendations(await make_client(viewer), university_id=str(university.id))
    by_id = {card["user"]["id"]: card for card in cards}
    # Ranking is unchanged: evidence first, the member who shares nothing last.
    assert [card["user"]["id"] for card in cards] == [str(shares.id), str(shares_nothing.id)]

    match = by_id[str(shares.id)]
    assert {r["type"] for r in match["match_reasons"]} >= {
        "same_major",
        "shared_courses",
        "shared_interests",
    }
    assert [i["id"] for i in match["shared_interests"]] == [str(robotics.id)]
    assert [c["id"] for c in match["shared_courses"]] == [str(course.id)]
    assert match["match_explanation"].startswith("Recommended because you both study")

    none = by_id[str(shares_nothing.id)]
    # Present and empty (not missing): there is genuinely nothing in common.
    assert none["match_reasons"] == []
    assert none["shared_interests"] == []
    assert none["shared_courses"] == []
    assert none["match_explanation"] is None


async def test_recommendation_reasons_never_use_courses_the_viewer_may_not_see(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    course = await create_course(db, university)
    viewer = await create_user(db)
    await create_membership(db, viewer, university)
    await add_courses(db, viewer, course, status=CourseStatus.CURRENT)
    private = await make_member(
        db, university, preferences={"course_visibility": ProfileVisibility.CONNECTIONS}
    )
    await add_courses(db, private, course)

    [card] = await _recommendations(await make_client(viewer), university_id=str(university.id))
    assert card["user"]["id"] == str(private.id)
    assert card["shared_courses"] == []
    assert "shared_courses" not in {r["type"] for r in card["match_reasons"]}
    assert card["match_explanation"] is None


async def test_recommendations_never_include_blocked_or_undiscoverable_members(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    robotics = await create_interest(db)
    viewer = await create_user(db)
    await create_membership(db, viewer, university)
    await add_interests(db, viewer, robotics)

    eligible = await make_member(db, university)
    hidden_from_discovery = await make_member(db, university, discoverable=False)
    blocked_by_viewer = await make_member(db, university)
    await block(db, viewer, blocked_by_viewer)
    blocks_viewer = await make_member(db, university)
    await block(db, blocks_viewer, viewer)
    hidden_profile = await make_member(db, university, profile={"status": ContentStatus.HIDDEN})
    # Shared evidence must not pull anyone excluded back in.
    for member in (
        eligible,
        hidden_from_discovery,
        blocked_by_viewer,
        blocks_viewer,
        hidden_profile,
    ):
        await add_interests(db, member, robotics)

    client = await make_client(viewer)
    for params in ({}, {"university_id": str(university.id)}, {"scope": "considered"}):
        found = {card["user"]["id"] for card in await _recommendations(client, **params)}
        assert found == {str(eligible.id)}, params
