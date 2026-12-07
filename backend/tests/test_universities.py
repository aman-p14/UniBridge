"""Universities: typeahead, filters, sorting, contributor counts, detail, suggestions, saving
and per-university course lists."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    ContentStatus,
    DataSource,
    MembershipRelationship,
    ProfileVisibility,
    QuestionCategory,
    UserStatus,
)
from app.models.qa import Question
from app.models.saved import SavedUniversity
from app.models.university import University
from tests.factories import (
    add_courses,
    arranged_by_owner,
    create_course,
    create_discoverable_user,
    create_major,
    create_membership,
    create_university,
    create_user,
    set_status,
)
from tests.helpers_universities import (
    API,
    ClientFactory,
    create_utd,
    create_verified_contributor,
)

UTD_NAME = "The University of Texas at Dallas"


def names(page: dict[str, Any]) -> list[str]:
    return [item["name"] for item in page["items"]]


async def search(client: httpx.AsyncClient, **params: Any) -> dict[str, Any]:
    response = await client.get(f"{API}/universities", params=params)
    assert response.status_code == 200, response.text
    return response.json()


# --- Typeahead & filters --------------------------------------------------------------------


async def test_typeahead_matches_partial_names(db: AsyncSession, client: httpx.AsyncClient) -> None:
    await create_utd(db)
    await create_university(db, name="Dallas College", short_name="DCCCD")
    await create_university(db, name="Rice University", short_name="Rice")
    await db.commit()

    page = await search(client, q="dal")
    assert set(names(page)) == {UTD_NAME, "Dallas College"}
    assert page["total"] == 2
    assert (await search(client, q="UTD"))["items"][0]["name"] == UTD_NAME
    assert names(await search(client, q="rice")) == ["Rice University"]
    # Full-text terms match even when they aren't adjacent in the name.
    assert names(await search(client, q="texas dallas")) == [UTD_NAME]
    # LIKE wildcards in q are literal.
    assert (await search(client, q="%"))["total"] == 0
    assert (await search(client, q="_"))["total"] == 0
    # Blank q lists everything.
    assert (await search(client, q="   "))["total"] == 3


async def test_cards_have_expected_shape_and_label_demo_data(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    demo = await create_utd(db, data_source=DataSource.DEMO_SEED)
    await create_university(db, name="Official University", data_source=DataSource.OFFICIAL)
    await db.commit()

    page = await search(client, sort="name")
    assert page["limit"] == 20 and page["offset"] == 0 and page["total"] == 2
    card = next(item for item in page["items"] if item["id"] == str(demo.id))
    assert card == {
        "id": str(demo.id),
        "slug": "ut-dallas",
        "name": UTD_NAME,
        "short_name": "UTD",
        "city": "Testville",
        "state": "TX",
        "country": "US",
        "data_source": "demo_seed",
        "verified_contributor_count": 0,
        "overview": demo.overview,
        "website_url": demo.website_url,
        "logo_url": None,
        "major_count": 0,
        "course_count": 0,
        "question_count": 0,
        "is_saved": False,
        # D5: official attributes (demo records have none).
        "institution_level": None,
        "control": None,
        "operating_status": "open",
    }
    assert {item["data_source"] for item in page["items"]} == {"demo_seed", "official"}


async def test_inactive_universities_are_not_listed(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await create_utd(db)
    hidden = await create_university(db, name="Dormant Dallas University")
    async with arranged_by_owner(db):  # withdrawn by an administrator
        hidden.is_active = False
    await db.commit()

    assert names(await search(client, q="dallas")) == [UTD_NAME]
    response = await client.get(f"{API}/universities/{hidden.slug}")
    assert response.status_code == 404


async def test_filters(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_utd(db)
    rice = await create_university(db, name="Rice University", state="TX")
    await create_university(db, name="University of Toronto", state="ON", country="CA")
    cs = await create_major(db, "Computer Science", university=utd)
    await create_verified_contributor(db, rice)
    viewer = await create_user(db)
    db.add(SavedUniversity(user_id=viewer.id, university_id=rice.id))
    await db.flush()
    anon = await make_client()
    me = await make_client(viewer)

    assert names(await search(anon, country="ca")) == ["University of Toronto"]
    assert set(names(await search(anon, state="tx"))) == {UTD_NAME, "Rice University"}
    assert names(await search(anon, major_id=str(cs.id))) == [UTD_NAME]
    assert names(await search(anon, has_contributors="true")) == ["Rice University"]
    assert (await search(anon, has_contributors="false"))["total"] == 3

    response = await anon.get(f"{API}/universities", params={"exclude_saved": "true"})
    assert response.status_code == 401
    assert set(names(await search(me, exclude_saved="true"))) == {
        UTD_NAME,
        "University of Toronto",
    }
    saved_flags = {item["name"]: item["is_saved"] for item in (await search(me))["items"]}
    assert saved_flags == {UTD_NAME: False, "Rice University": True, "University of Toronto": False}

    response = await anon.get(f"{API}/universities", params={"country": "USA"})
    assert response.status_code == 422
    response = await anon.get(f"{API}/universities", params={"sort": "popular"})
    assert response.status_code == 422


async def test_sorting_by_name_and_contributors(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await create_university(db, name="Alpha State")
    beta = await create_university(db, name="Beta Tech")
    gamma = await create_university(db, name="Gamma College")
    for _ in range(2):
        await create_verified_contributor(db, gamma)
    await create_verified_contributor(db, beta)
    await db.commit()

    assert names(await search(client, sort="name")) == ["Alpha State", "Beta Tech", "Gamma College"]
    page = await search(client, sort="contributors")
    assert names(page) == ["Gamma College", "Beta Tech", "Alpha State"]
    assert [item["verified_contributor_count"] for item in page["items"]] == [2, 1, 0]
    # Relevance without q falls back to name order; pagination is stable.
    assert names(await search(client, limit=2, offset=1)) == ["Beta Tech", "Gamma College"]


async def test_contributor_count_only_counts_contactable_verified_members(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    uni = await create_utd(db)
    await create_verified_contributor(db, uni)
    await create_verified_contributor(db, uni, relationship=MembershipRelationship.ALUMNI)

    unverified = await create_discoverable_user(db)
    await create_membership(db, unverified, uni)
    not_discoverable = await create_user(db)
    await create_membership(db, not_discoverable, uni, verified=True)
    private = await create_discoverable_user(db)
    await create_membership(db, private, uni, verified=True, is_public=False)
    demo = await create_discoverable_user(db)
    demo.is_demo = True
    await create_membership(db, demo, uni, verified=True)
    prospective = await create_discoverable_user(db)
    await create_membership(
        db, prospective, uni, relationship=MembershipRelationship.PROSPECTIVE, verified=True
    )
    closed = await create_discoverable_user(db, preferences={"accepts_connection_requests": False})
    await create_membership(db, closed, uni, verified=True)
    suspended = await create_discoverable_user(db)
    await set_status(db, suspended, UserStatus.SUSPENDED)
    await create_membership(db, suspended, uni, verified=True)
    hidden_profile = await create_discoverable_user(db, profile={"status": ContentStatus.HIDDEN})
    await create_membership(db, hidden_profile, uni, verified=True)
    await db.commit()

    page = await search(client)
    assert page["items"][0]["verified_contributor_count"] == 2
    detail = (await client.get(f"{API}/universities/ut-dallas")).json()
    assert detail["counts"]["verified_contributors"] == 2


# --- Detail ---------------------------------------------------------------------------------


async def test_detail_with_majors_counts_and_viewer_context(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    cs = await create_major(db, "Computer Science", university=uni)
    await create_major(db, "Biology")  # not offered here
    await create_course(db, uni, number="3345")
    hidden_course = await create_course(db, uni, number="9999")
    hidden_course.status = ContentStatus.HIDDEN
    author = await create_user(db)

    def question(**kwargs: Any) -> Question:
        return Question(
            author_id=author.id,
            university_id=uni.id,
            category=QuestionCategory.GENERAL,
            title="What is campus life like?",
            body="Curious about clubs and housing.",
            **kwargs,
        )

    db.add_all(
        [
            question(),
            question(status=ContentStatus.HIDDEN),
            question(deleted_at=datetime.now(UTC)),
        ]
    )
    viewer = await create_user(db)
    membership = await create_membership(
        db, viewer, uni, relationship=MembershipRelationship.ADMITTED, is_public=False
    )
    db.add(SavedUniversity(user_id=viewer.id, university_id=uni.id))
    await db.flush()
    anon = await make_client()
    me = await make_client(viewer)

    response = await anon.get(f"{API}/universities/ut-dallas")
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == UTD_NAME
    assert body["data_source"] == "demo_seed"
    assert body["is_active"] is True
    assert body["accepted_email_domains"] == ["utdallas.edu"]
    assert [m["id"] for m in body["majors"]] == [str(cs.id)]
    assert body["counts"] == {"verified_contributors": 0, "questions": 1, "courses": 1}
    assert body["is_saved"] is False
    assert body["my_membership"] is None

    body = (await me.get(f"{API}/universities/ut-dallas")).json()
    assert body["is_saved"] is True
    assert body["my_membership"]["id"] == str(membership.id)
    assert body["my_membership"]["relationship"] == "admitted"
    assert body["my_membership"]["is_public"] is False

    response = await anon.get(f"{API}/universities/no-such-university")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# --- Suggestions ----------------------------------------------------------------------------


async def test_suggestion_flow(db: AsyncSession, make_client: ClientFactory) -> None:
    await create_utd(db)
    suggester = await create_user(db)
    other = await create_user(db)
    mine = await make_client(suggester)
    theirs = await make_client(other)
    anon = await make_client()

    response = await mine.post(
        f"{API}/universities/suggestions",
        json={
            "name": "  Northwind   Institute ",
            "city": "Plano",
            "state": "TX",
            "country": "us",
            "website_url": "https://northwind.example.edu",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "Northwind Institute"
    assert body["slug"] == "northwind-institute"
    assert body["country"] == "US"
    assert body["is_active"] is False
    assert body["data_source"] == "user_submitted"
    assert body["website_url"] == "https://northwind.example.edu/"
    row = await db.get(University, uuid.UUID(body["id"]))
    assert row is not None and row.created_by_id == suggester.id and row.is_active is False

    # Pending: hidden from the directory and from everyone but the suggester.
    assert (await search(anon, q="northwind"))["total"] == 0
    assert (await search(mine, q="northwind"))["total"] == 0
    assert (await theirs.get(f"{API}/universities/northwind-institute")).status_code == 404
    assert (await anon.get(f"{API}/universities/northwind-institute")).status_code == 404
    assert (await mine.get(f"{API}/universities/northwind-institute")).status_code == 200

    # The suggester can use it for their own affiliation; nobody else can.
    membership = {"university_id": body["id"], "relationship": "enrolled"}
    assert (await mine.post(f"{API}/memberships", json=membership)).status_code == 201
    assert (await theirs.post(f"{API}/memberships", json=membership)).status_code == 404
    # ...but it can't be saved until approved.
    assert (await mine.post(f"{API}/universities/{body['id']}/save")).status_code == 404

    # Duplicates of listed universities or of the user's own suggestion are rejected.
    for name in ("northwind institute", UTD_NAME.upper()):
        response = await mine.post(
            f"{API}/universities/suggestions", json={"name": name, "country": "US"}
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "university_exists"

    # Another member's similar suggestion gets a unique slug.
    response = await theirs.post(
        f"{API}/universities/suggestions", json={"name": "Northwind Institute!", "country": "US"}
    )
    assert response.status_code == 201
    assert response.json()["slug"] == "northwind-institute-2"


async def test_suggestion_guards_and_validation(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    unverified = await create_user(db, verified=False)
    restricted = await create_user(db)
    await set_status(db, restricted, UserStatus.RESTRICTED)
    user = await create_user(db)
    payload = {"name": "Lakeside University", "country": "US"}

    anon = await make_client()
    assert (await anon.post(f"{API}/universities/suggestions", json=payload)).status_code == 401
    response = await (await make_client(unverified)).post(
        f"{API}/universities/suggestions", json=payload
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_not_verified"
    response = await (await make_client(restricted)).post(
        f"{API}/universities/suggestions", json=payload
    )
    assert response.json()["error"]["code"] == "account_restricted"

    client = await make_client(user)
    for bad in (
        {"name": "Lakeside University", "country": "USA"},
        {"name": "Lakeside University", "country": "U1"},
        {"name": "ab", "country": "US"},
        {"name": "Lakeside University", "country": "US", "website_url": "http://lake.edu"},
        {"name": "Lakeside University", "country": "US", "website_url": "javascript:alert(1)"},
        {
            "name": "Lakeside University",
            "country": "US",
            "website_url": "https://lake.edu/" + "a" * 300,
        },
        {"country": "US"},
    ):
        response = await client.post(f"{API}/universities/suggestions", json=bad)
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "validation_error"

    # Blank optional fields are treated as not provided.
    response = await client.post(
        f"{API}/universities/suggestions",
        json={**payload, "city": "", "state": "  ", "website_url": ""},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["city"], body["state"], body["website_url"]) == (None, None, None)


async def test_suggestions_are_rate_limited(db: AsyncSession, make_client: ClientFactory) -> None:
    client = await make_client(await create_user(db))
    for n in range(5):
        response = await client.post(
            f"{API}/universities/suggestions",
            json={"name": f"Suggested College {n}", "country": "US"},
        )
        assert response.status_code == 201
    response = await client.post(
        f"{API}/universities/suggestions", json={"name": "One Too Many College", "country": "US"}
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"


# --- Saving ---------------------------------------------------------------------------------


async def saved_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(SavedUniversity)
            .where(SavedUniversity.user_id == user_id)
        )
        or 0
    )


async def test_save_and_unsave_are_idempotent(db: AsyncSession, make_client: ClientFactory) -> None:
    uni = await create_utd(db)
    later_inactive = await create_university(db, name="Fading University")
    inactive = await create_university(db, name="Closed University")
    async with arranged_by_owner(db):  # withdrawn by an administrator
        inactive.is_active = False
    user = await create_user(db)
    client = await make_client(user)

    for _ in range(2):
        assert (await client.post(f"{API}/universities/{uni.id}/save")).status_code == 204
    assert (await client.post(f"{API}/universities/{later_inactive.id}/save")).status_code == 204
    assert await saved_count(db, user.id) == 2

    async with arranged_by_owner(db):  # withdrawn by an administrator
        later_inactive.is_active = False
    await db.commit()
    response = await client.get(f"{API}/saved/universities")
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 1
    assert page["items"][0]["id"] == str(uni.id)
    assert page["items"][0]["is_saved"] is True
    assert (await search(client))["items"][0]["is_saved"] is True

    for _ in range(2):
        assert (await client.delete(f"{API}/universities/{uni.id}/save")).status_code == 204
    # A university deactivated after saving can still be removed.
    assert (await client.delete(f"{API}/universities/{later_inactive.id}/save")).status_code == 204
    assert await saved_count(db, user.id) == 0
    assert (await client.get(f"{API}/saved/universities")).json()["total"] == 0

    assert (await client.post(f"{API}/universities/{uuid.uuid4()}/save")).status_code == 404
    assert (await client.delete(f"{API}/universities/{uuid.uuid4()}/save")).status_code == 404
    assert (await client.post(f"{API}/universities/{inactive.id}/save")).status_code == 404

    anon = await make_client()
    assert (await anon.post(f"{API}/universities/{uni.id}/save")).status_code == 401
    assert (await anon.get(f"{API}/saved/universities")).status_code == 401


async def test_saved_lists_are_per_user(db: AsyncSession, make_client: ClientFactory) -> None:
    uni = await create_utd(db)
    owner = await create_user(db)
    other = await create_user(db)
    db.add(SavedUniversity(user_id=owner.id, university_id=uni.id))
    await db.flush()
    other_client = await make_client(other)
    assert (await other_client.get(f"{API}/saved/universities")).json()["total"] == 0
    assert (await search(other_client))["items"][0]["is_saved"] is False


# --- Per-university courses -----------------------------------------------------------------


async def test_university_courses_with_counts_and_pending_visibility(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    creator = await create_user(db)
    ds = await create_course(db, uni, subject="CS", number="3345", title="Data Structures")
    calc = await create_course(db, uni, subject="MATH", number="2414", title="Calculus II")
    pending = await create_course(db, uni, subject="CS", number="4999", title="Special Topics")
    pending.status = ContentStatus.HIDDEN
    pending.created_by_id = creator.id
    pending.data_source = DataSource.USER_SUBMITTED

    for _ in range(5):
        student = await create_discoverable_user(
            db, preferences={"course_visibility": ProfileVisibility.MEMBERS}
        )
        await add_courses(db, student, ds)
    for _ in range(4):
        student = await create_discoverable_user(
            db, preferences={"course_visibility": ProfileVisibility.MEMBERS}
        )
        await add_courses(db, student, calc)
    # Stricter course visibility or not discoverable: never counted.
    strict = await create_discoverable_user(
        db, preferences={"course_visibility": ProfileVisibility.UNIVERSITY}
    )
    hidden = await create_user(db, preferences={"course_visibility": ProfileVisibility.MEMBERS})
    await add_courses(db, strict, calc)
    await add_courses(db, hidden, calc)
    db.add(
        Question(
            author_id=creator.id,
            university_id=uni.id,
            course_id=ds.id,
            category=QuestionCategory.COURSES,
            title="Is CS 3345 hard?",
            body="Wondering about workload.",
        )
    )
    await db.flush()
    anon = await make_client()
    mine = await make_client(creator)

    response = await anon.get(f"{API}/universities/{uni.id}/courses")
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 2
    cards = {card["course"]["code"]: card for card in page["items"]}
    assert list(cards) == ["CS 3345", "MATH 2414"]
    assert cards["CS 3345"]["student_count"] == 5
    assert cards["CS 3345"]["question_count"] == 1
    assert cards["MATH 2414"]["student_count"] is None  # fewer than 5
    assert cards["MATH 2414"]["question_count"] == 0
    assert cards["CS 3345"]["course"]["pending_review"] is False

    page = (await anon.get(f"{API}/universities/{uni.id}/courses", params={"q": "cs"})).json()
    assert [card["course"]["code"] for card in page["items"]] == ["CS 3345"]

    page = (await mine.get(f"{API}/universities/{uni.id}/courses")).json()
    assert page["total"] == 3
    mine_cards = {card["course"]["code"]: card for card in page["items"]}
    assert mine_cards["CS 4999"]["course"]["pending_review"] is True
    assert mine_cards["CS 4999"]["course"]["data_source"] == "user_submitted"

    assert (await anon.get(f"{API}/universities/{uuid.uuid4()}/courses")).status_code == 404


async def test_directory_cards_carry_the_same_facts_as_the_detail_page(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    """Card facts are real counts (hidden courses and hidden or deleted questions excluded),
    identical to the detail page's, and come back for every card on the page."""
    utd = await create_utd(db)
    other = await create_university(db, name="Quiet College")
    await create_major(db, "Computer Science", university=utd)
    await create_major(db, "Biology", university=utd)
    await create_course(db, utd)
    hidden_course = await create_course(db, utd)
    hidden_course.status = ContentStatus.HIDDEN
    author = await create_user(db)
    for index, (status, deleted) in enumerate(
        [
            (ContentStatus.VISIBLE, False),
            (ContentStatus.VISIBLE, False),
            (ContentStatus.HIDDEN, False),
            (ContentStatus.VISIBLE, True),
        ]
    ):
        db.add(
            Question(
                author_id=author.id,
                university_id=utd.id,
                category=QuestionCategory.GENERAL,
                title=f"A question about campus life {index}",
                body="Some details about what I would like to know.",
                status=status,
                deleted_at=datetime.now(UTC) if deleted else None,
            )
        )
    await db.commit()

    cards = {item["slug"]: item for item in (await search(client, sort="name"))["items"]}
    card = cards["ut-dallas"]
    assert (card["major_count"], card["course_count"], card["question_count"]) == (2, 1, 2)
    assert card["overview"] == utd.overview and card["website_url"] == utd.website_url
    quiet = cards[other.slug]
    assert (quiet["major_count"], quiet["course_count"], quiet["question_count"]) == (0, 0, 0)

    detail = (await client.get(f"{API}/universities/ut-dallas")).json()
    assert detail["counts"]["courses"] == card["course_count"]
    assert detail["counts"]["questions"] == card["question_count"]
    assert len(detail["majors"]) == card["major_count"]
