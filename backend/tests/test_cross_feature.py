"""Events in one feature must reach every other feature (master audit, phase 5): a moderator's
suspension, a member's privacy change and an expired university verification are checked in
Q&A, discovery, profiles, contributions and messaging together."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import MembershipRelationship, UserRole
from app.models.membership import UniversityMembership
from app.models.university import University
from app.models.user import User
from app.services.user_summaries import MASKED_NAME
from tests.conftest import ClientFactory
from tests.factories import create_university, create_user
from tests.helpers_profiles import API, card_ids, make_member
from tests.test_messaging import connected, send

QUESTIONS = f"{API}/questions"
BODY = "I'm comparing programs and want to hear from current students about this."


async def setup_thread(
    db: AsyncSession, make_client: ClientFactory, **author_kwargs: Any
) -> tuple[University, User, User, httpx.AsyncClient, httpx.AsyncClient, str, str]:
    """An asker's question with an answer by an enrolled, verified member who shared context."""
    university = await create_university(db, slug=f"x-{uuid.uuid4().hex[:6]}")
    asker = await make_member(db, university, relationship=MembershipRelationship.PROSPECTIVE)
    author = await make_member(db, university, display_name="Taylor Crossfeature", **author_kwargs)
    asker_client, author_client = await make_client(asker), await make_client(author)
    question = await asker_client.post(
        QUESTIONS,
        json={
            "university_id": str(university.id),
            "category": "academics",
            "title": "How hard is the Computer Science curriculum?",
            "body": BODY,
        },
    )
    assert question.status_code == 201, question.text
    answer = await author_client.post(
        f"{QUESTIONS}/{question.json()['id']}/answers",
        json={"body": "Tough but fair. Start early.", "share_academic_context": True},
    )
    assert answer.status_code == 201, answer.text
    return (
        university,
        asker,
        author,
        asker_client,
        author_client,
        question.json()["id"],
        answer.json()["id"],
    )


async def answer_author(client: httpx.AsyncClient, question_id: str) -> dict[str, Any]:
    response = await client.get(f"{QUESTIONS}/{question_id}")
    assert response.status_code == 200, response.text
    return response.json()["answers"][0]["author"]


async def search_ids(client: httpx.AsyncClient, name: str) -> list[str]:
    response = await client.get(f"{API}/students/search", params={"q": name})
    assert response.status_code == 200, response.text
    return card_ids(response.json())


async def test_a_moderators_suspension_reaches_qa_discovery_profiles_and_messaging(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    _, asker, author, asker_client, author_client, question_id, _ = await setup_thread(
        db, make_client
    )
    _, _, conversation_id = await connected(db, asker, author)
    viewer_client = await make_client(await create_user(db))
    moderator_client = await make_client(await create_user(db, role=UserRole.MODERATOR))

    before = await answer_author(viewer_client, question_id)
    assert before["id"] == str(author.id) and before["academic_context"]["verified"]
    assert str(author.id) in await search_ids(viewer_client, "Taylor Crossfeature")

    suspended = await moderator_client.post(
        f"{API}/admin/users/{author.id}/actions",
        json={"action": "suspend", "duration_days": 3, "reason": "Harassment in answers"},
    )
    assert suspended.status_code == 201, suspended.text

    # The member's existing session stops working everywhere.
    for response in (
        await author_client.get(f"{API}/auth/me"),
        await author_client.post(f"{QUESTIONS}/{question_id}/answers", json={"body": "Again?"}),
    ):
        assert response.status_code in (401, 403), response.text
    # Others: the posts stay, but the author is masked, unsearchable and unreachable.
    masked = await answer_author(viewer_client, question_id)
    assert masked["masked"] and masked["display_name"] == MASKED_NAME
    assert masked.get("id") is None and masked.get("academic_context") is None
    assert str(author.id) not in await search_ids(viewer_client, "Taylor Crossfeature")
    assert (await viewer_client.get(f"{API}/profiles/{author.id}")).status_code == 404
    contributions = await viewer_client.get(f"{API}/profiles/{author.id}/contributions")
    assert contributions.status_code == 404
    refused = await send(asker_client, conversation_id, "Are you there?", expect=409)
    assert refused["error"]["code"] == "unavailable"

    reinstated = await moderator_client.post(
        f"{API}/admin/users/{author.id}/actions",
        json={"action": "reinstate", "reason": "Appeal accepted"},
    )
    assert reinstated.status_code == 201, reinstated.text
    after = await answer_author(viewer_client, question_id)
    assert after["id"] == str(author.id) and not after["masked"]
    assert str(author.id) in await search_ids(viewer_client, "Taylor Crossfeature")
    assert (await send(asker_client, conversation_id, "Welcome back"))["seq"] >= 1


async def test_privacy_changes_take_effect_in_discovery_profiles_and_qa(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    _, _, author, _, author_client, question_id, _ = await setup_thread(db, make_client)
    viewer_client = await make_client(await create_user(db))
    assert (await answer_author(viewer_client, question_id))["profile_visible"]
    assert (await viewer_client.get(f"{API}/profiles/{author.id}")).status_code == 200

    changed = await author_client.patch(
        f"{API}/preferences",
        json={"discoverable": False, "profile_visibility": "connections"},
    )
    assert changed.status_code == 200, changed.text

    author_view = await answer_author(viewer_client, question_id)
    assert author_view.get("id") is None and not author_view["profile_visible"]
    assert author_view["display_name"] == "Taylor Crossfeature"  # public posts keep the name
    assert str(author.id) not in await search_ids(viewer_client, "Taylor Crossfeature")
    assert (await viewer_client.get(f"{API}/profiles/{author.id}")).status_code == 404
    contributions = await viewer_client.get(f"{API}/profiles/{author.id}/contributions")
    assert contributions.status_code == 404

    await author_client.patch(
        f"{API}/preferences", json={"discoverable": True, "profile_visibility": "members"}
    )
    assert (await answer_author(viewer_client, question_id))["id"] == str(author.id)
    assert str(author.id) in await search_ids(viewer_client, "Taylor Crossfeature")


async def test_an_expired_verification_turns_the_qa_badge_back_to_self_reported(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    _, _, author, _, _, question_id, _ = await setup_thread(db, make_client)
    viewer_client = await make_client(await create_user(db))
    assert (await answer_author(viewer_client, question_id))["academic_context"]["verified"]

    await db.execute(
        update(UniversityMembership)
        .where(UniversityMembership.user_id == author.id)
        .values(verification_expires_at=datetime.now(UTC) - timedelta(days=1))
    )
    await db.commit()

    context = (await answer_author(viewer_client, question_id))["academic_context"]
    assert context["relationship"] == "enrolled"
    assert not context["verified"]  # an enrolled student's lapsed verification no longer counts
    profile = (await viewer_client.get(f"{API}/profiles/{author.id}")).json()
    assert profile["affiliations"] and not any(a["verified"] for a in profile["affiliations"])
