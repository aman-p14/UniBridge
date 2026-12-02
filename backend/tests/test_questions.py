"""University Q&A: asking, reading, editing and deleting; search, filters, sorting and paging;
answers; helpful votes and accepted answers (including real concurrent transactions); saved
questions; badges and privacy; the blocking policy; reports and moderation; notifications;
account deletion; contributions; rollback."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core import rate_limit
from app.core.enums import (
    ContentStatus,
    MembershipRelationship,
    NotificationType,
    QuestionCategory,
    UserRole,
    UserStatus,
)
from app.core.exceptions import AppError
from app.models.notification import Notification
from app.models.qa import Answer, AnswerVote, Question
from app.models.safety import AuditLog, ModerationAction, Report
from app.models.university import University
from app.models.user import User, UserPreferences
from app.services import questions as qa_service
from tests.conftest import ClientFactory
from tests.factories import (
    DEFAULT_PASSWORD,
    arranged_by_owner,
    create_course,
    create_discoverable_user,
    create_membership,
    create_university,
    create_user,
    set_status,
)
from tests.helpers_auth import outbox
from tests.helpers_profiles import API, block

QUESTIONS = f"{API}/questions"
ADMIN = f"{API}/admin"
BODY = "I'm comparing programs and want to hear from current students about this."


def code(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


async def ask(
    client: httpx.AsyncClient,
    university: University,
    *,
    title: str = "How hard is the Computer Science curriculum?",
    expect: int = 201,
    **extra: Any,
) -> dict[str, Any]:
    payload = {
        "university_id": str(university.id),
        "category": "academics",
        "title": title,
        "body": BODY,
        **extra,
    }
    response = await client.post(QUESTIONS, json=payload)
    assert response.status_code == expect, response.text
    return response.json()


async def answer(
    client: httpx.AsyncClient,
    question_id: str,
    body: str = "Tough but fair. Start early.",
    expect: int = 201,
    **extra: Any,
) -> dict[str, Any]:
    response = await client.post(f"{QUESTIONS}/{question_id}/answers", json={"body": body, **extra})
    assert response.status_code == expect, response.text
    return response.json()


async def get(client: httpx.AsyncClient, url: str, expect: int = 200, **params: Any) -> Any:
    response = await client.get(url, params=params)
    assert response.status_code == expect, response.text
    return response.json()


async def notifications(
    db: AsyncSession, user: User, type_: NotificationType
) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == user.id, Notification.type == type_)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


@pytest.fixture
async def utd(db: AsyncSession) -> University:
    return await create_university(db, name="UT Dallas Test", slug=f"utd-{uuid.uuid4().hex[:6]}")


# --- Asking -----------------------------------------------------------------------------------


async def test_asking_needs_a_verified_unrestricted_account(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    anonymous = await make_client()
    response = await anonymous.post(
        QUESTIONS,
        json={"university_id": str(utd.id), "category": "general", "title": "x" * 20, "body": BODY},
    )
    assert (response.status_code, code(response)) == (401, "not_authenticated")
    unverified = await make_client(await create_discoverable_user(db, verified=False))
    assert (
        code(
            await unverified.post(
                QUESTIONS,
                json={
                    "university_id": str(utd.id),
                    "category": "general",
                    "title": "x" * 20,
                    "body": BODY,
                },
            )
        )
        == "email_not_verified"
    )
    restricted = await create_discoverable_user(db)
    await set_status(
        db, restricted, UserStatus.RESTRICTED, until=datetime.now(UTC) + timedelta(days=3)
    )
    await db.flush()
    client = await make_client(restricted)
    body = await ask(client, utd, expect=403)
    assert body["error"]["code"] == "account_restricted"
    suspended = await create_discoverable_user(db)
    suspended_client = await make_client(suspended)
    await set_status(db, suspended, UserStatus.SUSPENDED)
    await db.commit()
    assert code(await suspended_client.post(QUESTIONS, json={})) == "account_suspended"
    assert (
        await db.execute(
            select(func.count()).select_from(Question).where(Question.university_id == utd.id)
        )
    ).scalar_one() == 0


async def test_ask_validates_and_persists_with_the_session_author(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    author = await create_discoverable_user(db, display_name="Asha Asker")
    client = await make_client(author)
    other_university = await create_university(db)
    for payload, expected in (
        ({"title": "too short"}, 422),
        ({"title": "x" * 201}, 422),
        ({"body": "short"}, 422),
        ({"body": "x" * 5001}, 422),
        ({"category": "astrology"}, 422),
        ({"university_id": "nope"}, 422),
    ):
        await ask(client, utd, expect=expected, **payload)
    assert (
        code(
            await client.post(
                QUESTIONS,
                json={
                    "university_id": str(uuid.uuid4()),
                    "category": "general",
                    "title": "x" * 20,
                    "body": BODY,
                },
            )
        )
        == "invalid_university"
    )
    utd_inactive = await create_university(db)
    async with arranged_by_owner(db):  # directory data (stage C)
        utd_inactive.is_active = False
    await db.flush()
    assert (await ask(client, utd_inactive, expect=400))["error"]["code"] == "invalid_university"
    foreign_course = await create_course(db, other_university)
    assert (await ask(client, utd, expect=400, course_id=str(foreign_course.id)))["error"][
        "code"
    ] == "invalid_course"

    forged = await create_discoverable_user(db)
    html = "<script>alert(1)</script> '; DROP TABLE questions; --"
    created = await ask(client, utd, body=f"{BODY} {html}", author_id=str(forged.id))
    row = await db.get(Question, uuid.UUID(created["id"]), populate_existing=True)
    assert row is not None and row.author_id == author.id  # forged author ignored
    assert row.body.endswith(html) and row.category is QuestionCategory.ACADEMICS
    assert created["author"]["display_name"] == "Asha Asker"
    assert created["university"]["id"] == str(utd.id) and created["viewer"]["is_author"]
    assert created["viewer"]["can_edit"] and created["answer_count"] == 0

    duplicate = await ask(client, utd, expect=409)
    assert duplicate["error"]["code"] == "duplicate_question"
    assert duplicate["error"]["details"]["question_id"] == created["id"]


async def test_reading_is_public_and_never_leaks_private_details(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    author = await create_discoverable_user(
        db, display_name="Pat Public", profile={"headline": "CS junior"}
    )
    await create_membership(
        db, author, utd, relationship=MembershipRelationship.ENROLLED, verified=True, is_public=True
    )
    created = await ask(await make_client(author), utd, share_academic_context=True)
    anonymous = await make_client()
    detail = await get(anonymous, f"{QUESTIONS}/{created['id']}")
    assert detail["title"] == "How hard is the Computer Science curriculum?"
    assert (
        detail["author"]["id"] is None and detail["author"]["headline"] is None
    )  # anonymous viewer
    assert detail["author"]["display_name"] == "Pat Public"
    context = detail["author"]["academic_context"]
    assert (
        context["verified"] is True
        and context["relationship"] == "enrolled"
        and context["university_id"] == str(utd.id)
    )
    assert author.email not in str(detail)
    assert detail["viewer"] == {
        "is_author": False,
        "is_saved": False,
        "can_answer": False,
        "can_edit": False,
    }
    listed = await get(anonymous, QUESTIONS, university_id=str(utd.id))
    assert [q["id"] for q in listed["items"]] == [created["id"]]
    assert author.email not in str(listed)


async def test_badges_come_only_from_institutional_verification_and_consent(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    self_reported = await create_discoverable_user(db)
    await create_membership(
        db,
        self_reported,
        utd,
        relationship=MembershipRelationship.ENROLLED,
        verified=False,
        is_public=True,
    )
    private = await create_discoverable_user(db)
    await create_membership(db, private, utd, verified=True, is_public=False)
    asker = await create_discoverable_user(db)
    q = await ask(await make_client(asker), utd)
    a1 = await answer(await make_client(self_reported), q["id"], share_academic_context=True)
    a2 = await answer(
        await make_client(private), q["id"], "Hidden affiliation here", share_academic_context=True
    )
    no_consent = await create_discoverable_user(db)
    await create_membership(db, no_consent, utd, verified=True, is_public=True)
    a3 = await answer(
        await make_client(no_consent), q["id"], "No context shared", share_academic_context=False
    )
    detail = await get(await make_client(), f"{QUESTIONS}/{q['id']}")
    by_id = {a["id"]: a for a in detail["answers"]}
    assert (
        by_id[a1["id"]]["author"]["academic_context"]["verified"] is False
    )  # "self-reported", not verified
    assert (
        by_id[a2["id"]]["author"]["academic_context"] is None
    )  # private affiliation never exposed
    assert by_id[a3["id"]]["author"]["academic_context"] is None  # no consent on this post


# --- Editing and deleting ---------------------------------------------------------------------


async def test_only_authors_edit_or_delete_and_deletion_is_soft(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    author, other = await create_discoverable_user(db), await create_discoverable_user(db)
    client, other_client = await make_client(author), await make_client(other)
    q = await ask(client, utd)
    url = f"{QUESTIONS}/{q['id']}"
    response = await other_client.patch(url, json={"title": "A title someone else wrote"})
    assert (response.status_code, code(response)) == (403, "not_author")
    assert (
        await (await make_client()).patch(url, json={"title": "Anonymous edit attempt"})
    ).status_code == 401
    edited = (
        await client.patch(
            url,
            json={
                "title": "How demanding is the CS curriculum?",
                "university_id": str(uuid.uuid4()),
            },
        )
    ).json()
    assert edited["title"] == "How demanding is the CS curriculum?" and edited["edited_at"]
    assert edited["university"]["id"] == str(utd.id)  # university can't change

    a = await answer(other_client, q["id"])
    response = await client.patch(
        f"{API}/answers/{a['id']}", json={"body": "Rewriting someone else's answer"}
    )
    assert (response.status_code, code(response)) == (403, "not_author")
    assert (await client.delete(f"{API}/answers/{a['id']}")).status_code == 403
    assert (
        await other_client.patch(f"{API}/answers/{a['id']}", json={"body": "Updated: start early"})
    ).json()["edited_at"]

    assert (await other_client.delete(url)).status_code == 403
    assert (await client.delete(url)).status_code == 204
    row = await db.get(Question, uuid.UUID(q["id"]), populate_existing=True)
    assert row is not None and row.deleted_at is not None  # soft delete
    for viewer in (client, other_client, await make_client()):
        assert (await viewer.get(url)).status_code == 404
        assert (await viewer.get(f"{url}/answers")).status_code == 404
    assert q["id"] not in {x["id"] for x in (await get(client, QUESTIONS, mine="true"))["items"]}


# --- Search, filters, sorting, paging ---------------------------------------------------------


async def test_search_filters_sorting_and_stable_paging(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    other_university = await create_university(db)
    author = await create_discoverable_user(db)
    client = await make_client(author)
    algorithms = await ask(
        client, utd, title="Which professors teach Algorithms well?", category="professors"
    )
    housing = await ask(
        client, utd, title="Is on-campus housing worth the price?", category="housing"
    )
    elsewhere = await ask(
        client,
        other_university,
        title="How competitive are internships here?",
        category="internships",
    )
    responders = [await make_client(await create_discoverable_user(db)) for _ in range(3)]
    for r in responders:
        await answer(r, housing["id"], f"Housing answer {uuid.uuid4().hex[:6]}")
    top = await answer(responders[0], algorithms["id"], "Take the honors section")
    for r in responders[1:]:
        await r.post(f"{API}/answers/{top['id']}/vote")
    anon = await make_client()

    def ids(page: dict[str, Any]) -> list[str]:
        return [q["id"] for q in page["items"]]

    assert ids(await get(anon, QUESTIONS, q="algorithm")) == [algorithms["id"]]  # stemmed full text
    assert ids(await get(anon, QUESTIONS, q="algo")) == [algorithms["id"]]  # partial title
    assert ids(await get(anon, QUESTIONS, q="worth price")) == [housing["id"]]
    assert ids(await get(anon, QUESTIONS, q="%")) == []  # wildcards are literal
    assert set(ids(await get(anon, QUESTIONS, university_id=str(utd.id)))) == {
        algorithms["id"],
        housing["id"],
    }
    assert set(ids(await get(anon, QUESTIONS, university=utd.slug))) == {
        algorithms["id"],
        housing["id"],
    }
    assert ids(await get(anon, QUESTIONS, university_id=str(utd.id), category="housing")) == [
        housing["id"]
    ]
    assert set(ids(await get(anon, QUESTIONS, category=["housing", "internships"]))) >= {
        housing["id"],
        elsewhere["id"],
    }
    scoped = {"university_id": str(utd.id)}
    assert ids(await get(anon, QUESTIONS, sort="answers", **scoped)) == [
        housing["id"],
        algorithms["id"],
    ]
    assert ids(await get(anon, QUESTIONS, sort="helpful", **scoped)) == [
        algorithms["id"],
        housing["id"],
    ]
    assert ids(
        await get(anon, QUESTIONS, unanswered="true", university_id=str(other_university.id))
    ) == [elsewhere["id"]]
    card = next(
        c for c in (await get(anon, QUESTIONS, **scoped))["items"] if c["id"] == housing["id"]
    )
    assert card["answer_count"] == 3 and card["last_activity_at"] >= card["created_at"]

    for i in range(5):
        await ask(client, utd, title=f"Paging question number {i} about campus")
    first = await get(anon, QUESTIONS, limit=3, offset=0, **scoped)
    second = await get(anon, QUESTIONS, limit=3, offset=3, **scoped)
    third = await get(anon, QUESTIONS, limit=3, offset=6, **scoped)
    seen = ids(first) + ids(second) + ids(third)
    assert first["total"] == 7 and len(seen) == len(set(seen)) == 7
    for params in ({"limit": 51}, {"offset": 1001}, {"limit": 0}, {"sort": "random"}):
        assert (await anon.get(QUESTIONS, params=params)).status_code == 422
    assert (await anon.get(QUESTIONS, params={"mine": "true"})).status_code == 401


# --- Answers, votes, accepted answers ---------------------------------------------------------


async def test_votes_are_one_per_member_and_never_on_your_own_answer(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    asker, answerer, voter = [await create_discoverable_user(db) for _ in range(3)]
    q = await ask(await make_client(asker), utd)
    a = await answer(await make_client(answerer), q["id"])
    url = f"{API}/answers/{a['id']}/vote"
    client = await make_client(voter)
    assert (await client.post(url)).json() == {
        "answer_id": a["id"],
        "helpful_count": 1,
        "voted": True,
    }
    assert (await client.post(url)).json()["helpful_count"] == 1  # duplicate request: no change
    assert (await (await make_client(asker)).post(url)).json()["helpful_count"] == 2
    own = await (await make_client(answerer)).post(url)
    assert (own.status_code, code(own)) == (400, "cannot_vote_own_answer")
    assert (await (await make_client()).post(url)).status_code == 401
    unverified = await make_client(await create_discoverable_user(db, verified=False))
    assert (await unverified.post(url)).status_code == 403
    assert (await client.delete(url)).json() == {
        "answer_id": a["id"],
        "helpful_count": 1,
        "voted": False,
    }
    assert (await client.delete(url)).json()["helpful_count"] == 1  # idempotent
    with pytest.raises(IntegrityError):  # the primary key backs the rule
        async with db.begin_nested():
            db.add_all([AnswerVote(answer_id=uuid.UUID(a["id"]), user_id=asker.id)])
            await db.flush()


async def test_the_asker_accepts_one_answer_at_a_time(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    asker = await create_discoverable_user(db)
    first_author, second_author = (
        await create_discoverable_user(db),
        await create_discoverable_user(db),
    )
    asker_client = await make_client(asker)
    q = await ask(asker_client, utd)
    first = await answer(await make_client(first_author), q["id"], "First answer here")
    second = await answer(await make_client(second_author), q["id"], "Second answer here")
    own = await answer(asker_client, q["id"], "Answering myself")

    stranger = await make_client(first_author)
    response = await stranger.post(f"{API}/answers/{second['id']}/accept")
    assert (response.status_code, code(response)) == (403, "not_question_author")
    response = await asker_client.post(f"{API}/answers/{own['id']}/accept")
    assert (response.status_code, code(response)) == (400, "cannot_accept_own_answer")
    assert (await asker_client.post(f"{API}/answers/{first['id']}/accept")).json()[
        "accepted_answer_id"
    ] == first["id"]
    assert (await asker_client.post(f"{API}/answers/{second['id']}/accept")).json()[
        "accepted_answer_id"
    ] == second["id"]
    accepted = (
        (
            await db.execute(
                select(Answer.id)
                .where(Answer.question_id == uuid.UUID(q["id"]), Answer.is_accepted)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    assert [str(i) for i in accepted] == [second["id"]]  # exactly one
    detail = await get(asker_client, f"{QUESTIONS}/{q['id']}")
    assert (
        detail["accepted_answer_id"] == second["id"] and detail["answers"][0]["id"] == second["id"]
    )
    card = (await get(asker_client, QUESTIONS, university_id=str(utd.id)))["items"][0]
    assert card["has_accepted_answer"] is True
    assert (await asker_client.delete(f"{API}/answers/{second['id']}/accept")).json()[
        "accepted_answer_id"
    ] is None

    await asker_client.post(f"{API}/answers/{first['id']}/accept")
    assert (
        await (await make_client(first_author)).delete(f"{API}/answers/{first['id']}")
    ).status_code == 204
    row = await db.get(Answer, uuid.UUID(first["id"]), populate_existing=True)
    assert (
        row is not None and row.is_accepted is False and row.deleted_at is not None
    )  # cleared with the delete

    # The database refuses two accepted answers, and an accepted hidden answer.
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                update(Answer)
                .where(Answer.question_id == uuid.UUID(q["id"]), Answer.deleted_at.is_(None))
                .values(is_accepted=True, accepted_at=func.now())
            )
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                update(Answer)
                .where(Answer.id == uuid.UUID(second["id"]))
                .values(is_accepted=True, accepted_at=func.now(), status=ContentStatus.HIDDEN)
            )


# --- Saved questions --------------------------------------------------------------------------


async def test_saving_questions(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    author, reader = await create_discoverable_user(db), await create_discoverable_user(db)
    q = await ask(await make_client(author), utd)
    client = await make_client(reader)
    for _ in range(2):  # idempotent
        assert (await client.post(f"{QUESTIONS}/{q['id']}/save")).status_code == 204
    saved = await get(client, f"{API}/saved/questions")
    assert [x["id"] for x in saved["items"]] == [q["id"]] and saved["items"][0]["is_saved"]
    assert (await get(client, f"{QUESTIONS}/{q['id']}"))["viewer"]["is_saved"] is True
    assert (await client.delete(f"{QUESTIONS}/{q['id']}/save")).status_code == 204
    assert (await get(client, f"{API}/saved/questions"))["total"] == 0
    assert (await client.post(f"{QUESTIONS}/{uuid.uuid4()}/save")).status_code == 404


# --- Blocking policy --------------------------------------------------------------------------


async def test_blocked_members_dont_see_or_reach_each_others_posts(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    blocker = await create_discoverable_user(db, display_name="Bea Blocker")
    blocked = await create_discoverable_user(db, display_name="Bo Blocked")
    bystander = await create_discoverable_user(db)
    blocker_q = await ask(await make_client(blocker), utd, title="Blocker's question about majors")
    bystander_q = await ask(
        await make_client(bystander), utd, title="Bystander's question about housing"
    )
    blocked_answer = await answer(
        await make_client(blocked), bystander_q["id"], "Blocked member's answer"
    )
    await block(db, blocker, blocked)
    await db.commit()
    blocked_client, blocker_client = await make_client(blocked), await make_client(blocker)

    assert blocker_q["id"] not in {
        q["id"] for q in (await get(blocked_client, QUESTIONS, university_id=str(utd.id)))["items"]
    }
    for response in (
        await blocked_client.get(f"{QUESTIONS}/{blocker_q['id']}"),
        await blocked_client.post(
            f"{QUESTIONS}/{blocker_q['id']}/answers", json={"body": "Can I still answer?"}
        ),
        await blocked_client.post(f"{QUESTIONS}/{blocker_q['id']}/save"),
        await blocked_client.post(
            f"{API}/reports",
            json={"target_type": "question", "target_id": blocker_q["id"], "reason": "spam"},
        ),
    ):
        assert response.status_code == 404, response.text
    seen_by_blocker = await get(blocker_client, f"{QUESTIONS}/{bystander_q['id']}")
    assert (
        blocked_answer["id"] not in {a["id"] for a in seen_by_blocker["answers"]}
        and seen_by_blocker["answer_count"] == 0
    )
    assert (
        await blocker_client.post(f"{API}/answers/{blocked_answer['id']}/vote")
    ).status_code == 404
    # Signed out, public posts stay public (the block stops contact, not public reading).
    public = await get(await make_client(), f"{QUESTIONS}/{bystander_q['id']}")
    assert public["answer_count"] == 1
    assert (await (await make_client()).get(f"{QUESTIONS}/{blocker_q['id']}")).status_code == 200


# --- Reports and moderation -------------------------------------------------------------------


async def test_posts_can_be_reported_with_a_snapshot(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    author, reporter = await create_discoverable_user(db), await create_discoverable_user(db)
    q = await ask(await make_client(author), utd, title="Selling exam answers, DM me now please")
    a = await answer(await make_client(author), q["id"], "Spam answer with a sketchy link")
    client = await make_client(reporter)
    r = await client.post(
        f"{API}/reports", json={"target_type": "question", "target_id": q["id"], "reason": "spam"}
    )
    assert r.status_code == 201 and set(r.json()) == {"id", "created_at"}
    row = await db.get(Report, uuid.UUID(r.json()["id"]))
    assert row is not None and row.target_user_id == author.id
    assert row.evidence["question"]["title"] == "Selling exam answers, DM me now please"
    r2 = await client.post(
        f"{API}/reports", json={"target_type": "answer", "target_id": a["id"], "reason": "spam"}
    )
    assert r2.status_code == 201
    assert (await db.get(Report, uuid.UUID(r2.json()["id"]))).evidence["answer"][
        "body"
    ] == "Spam answer with a sketchy link"  # type: ignore[union-attr]
    dup = await client.post(
        f"{API}/reports", json={"target_type": "answer", "target_id": a["id"], "reason": "hate"}
    )
    assert code(dup) == "report_already_open"
    own = await (await make_client(author)).post(
        f"{API}/reports", json={"target_type": "answer", "target_id": a["id"], "reason": "spam"}
    )
    assert code(own) == "cannot_report_self"
    assert (
        await client.post(
            f"{API}/reports",
            json={"target_type": "answer", "target_id": str(uuid.uuid4()), "reason": "spam"},
        )
    ).status_code == 404


async def test_moderators_hide_and_restore_posts_with_an_audit_trail(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    asker, author, reporter = [await create_discoverable_user(db) for _ in range(3)]
    moderator = await create_user(db, role=UserRole.MODERATOR)
    asker_client = await make_client(asker)
    q = await ask(asker_client, utd)
    a = await answer(await make_client(author), q["id"], "An inappropriate test answer")
    await asker_client.post(f"{API}/answers/{a['id']}/accept")
    report = (
        await (await make_client(reporter)).post(
            f"{API}/reports",
            json={"target_type": "answer", "target_id": a["id"], "reason": "inappropriate"},
        )
    ).json()
    mod = await make_client(moderator)
    detail = await get(mod, f"{ADMIN}/reports/{report['id']}")
    assert detail["content"] == {
        "content_type": "answer",
        "id": a["id"],
        "question_id": q["id"],
        "status": "visible",
        "deleted": False,
        "is_accepted": True,
    }
    assert detail["evidence"]["answer"]["body"] == "An inappropriate test answer"
    decided = await mod.post(
        f"{ADMIN}/reports/{report['id']}/decision",
        json={"decision": "hide_content", "reason": "Breaks the guidelines."},
    )
    assert decided.json() == {"status": "resolved"}

    row = await db.get(Answer, uuid.UUID(a["id"]), populate_existing=True)
    assert (
        row is not None and row.status is ContentStatus.HIDDEN and row.is_accepted is False
    )  # acceptance cleared
    public = await get(await make_client(), f"{QUESTIONS}/{q['id']}")
    assert public["answers"] == [] and public["accepted_answer_id"] is None
    assert (await asker_client.post(f"{API}/answers/{a['id']}/vote")).status_code == 404
    mine = await get(await make_client(author), f"{QUESTIONS}/{q['id']}")
    assert [x["status"] for x in mine["answers"]] == ["hidden"]  # the author sees why
    edit = await (await make_client(author)).patch(
        f"{API}/answers/{a['id']}", json={"body": "Trying to edit it back"}
    )
    assert code(edit) == "content_moderated"

    restored = await mod.post(
        f"{ADMIN}/content/answer/{a['id']}/actions",
        json={"action": "restore", "reason": "Reviewed on appeal."},
    )
    assert restored.status_code == 201 and restored.json()["action"] == "restore_content"
    again = await mod.post(
        f"{ADMIN}/content/answer/{a['id']}/actions", json={"action": "restore", "reason": "Again."}
    )
    assert code(again) == "no_change"
    assert [
        x["id"] for x in (await get(await make_client(), f"{QUESTIONS}/{q['id']}"))["answers"]
    ] == [a["id"]]

    audit = (
        (
            await db.execute(
                select(AuditLog.action)
                .where(AuditLog.target_id == uuid.UUID(a["id"]))
                .order_by(AuditLog.created_at)
            )
        )
        .scalars()
        .all()
    )
    assert list(audit) == ["content.hide", "content.restore"]
    actions = (
        (
            await db.execute(
                select(ModerationAction.action).where(
                    ModerationAction.target_id == uuid.UUID(a["id"])
                )
            )
        )
        .scalars()
        .all()
    )
    assert {str(x) for x in actions} == {"hide_content", "restore_content"}
    kinds = [
        n.data.get("kind")
        for n in await notifications(db, author, NotificationType.MODERATION_NOTICE)
    ]
    assert sorted(kinds) == ["content_hide", "content_restore"]


async def test_moderation_permissions_on_posts(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    moderator = await create_user(db, role=UserRole.MODERATOR)
    admin = await create_user(db, role=UserRole.ADMIN)
    staff_q = await ask(await make_client(moderator), utd, title="A moderator's own question here")
    member = await create_discoverable_user(db)
    other_staff = await create_user(db, role=UserRole.MODERATOR)
    other_q = await ask(
        await make_client(other_staff), utd, title="Another moderator asks something"
    )
    member_q = await ask(await make_client(member), utd, title="A member's ordinary question")
    mod = await make_client(moderator)
    body = {"action": "hide", "reason": "Testing permissions."}
    assert (
        code(await mod.post(f"{ADMIN}/content/question/{staff_q['id']}/actions", json=body))
        == "own_content"
    )
    assert (
        await mod.post(f"{ADMIN}/content/question/{other_q['id']}/actions", json=body)
    ).status_code == 403
    assert (
        await (await make_client(admin)).post(
            f"{ADMIN}/content/question/{other_q['id']}/actions", json=body
        )
    ).status_code == 201
    assert (
        await (await make_client(member)).post(
            f"{ADMIN}/content/question/{member_q['id']}/actions", json=body
        )
    ).status_code == 401  # stage C: no staff session
    assert (
        await mod.post(f"{ADMIN}/content/question/{uuid.uuid4()}/actions", json=body)
    ).status_code == 404
    assert (
        await mod.post(f"{ADMIN}/content/galaxy/{member_q['id']}/actions", json=body)
    ).status_code == 422


# --- Notifications ----------------------------------------------------------------------------


async def test_answers_and_acceptance_notify_once_and_respect_preferences(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    asker = await create_discoverable_user(db, display_name="Asha Asker")
    answerers = [await create_discoverable_user(db, display_name=f"Answerer {i}") for i in range(2)]
    asker_client = await make_client(asker)
    q = await ask(asker_client, utd)
    a1 = await answer(await make_client(answerers[0]), q["id"], "First helpful answer")
    await answer(await make_client(answerers[1]), q["id"], "Second helpful answer")
    [note] = await notifications(db, asker, NotificationType.QUESTION_ANSWERED)
    assert note.data["count"] == 2 and note.entity_id == uuid.UUID(q["id"])  # coalesced
    feed = await get(asker_client, f"{API}/notifications")
    assert feed["items"][0]["title"] == "2 new answers to your question"
    assert feed["items"][0]["link"] == f"/questions/{q['id']}"
    emails = await outbox(db, to_email=asker.email, category="notification.question_answered")
    assert len(emails) == 1 and "First helpful answer" not in emails[0].text  # one email, no text
    await answer(asker_client, q["id"], "My own follow-up")  # answering yourself: no notification
    [note] = await notifications(db, asker, NotificationType.QUESTION_ANSWERED)
    assert note.data["count"] == 2

    await asker_client.post(f"{API}/answers/{a1['id']}/accept")
    await asker_client.post(f"{API}/answers/{a1['id']}/accept")  # again: still one
    [accepted] = await notifications(db, answerers[0], NotificationType.ANSWER_MARKED_HELPFUL)
    answerer_feed = await get(await make_client(answerers[0]), f"{API}/notifications")
    item = next(n for n in answerer_feed["items"] if n["type"] == "answer_marked_helpful")
    assert (
        item["link"] == f"/questions/{q['id']}#answer-{a1['id']}"
        and accepted.data["question_id"] == q["id"]
    )

    quiet = await create_discoverable_user(db)
    prefs = await db.get(UserPreferences, quiet.id)
    assert prefs is not None
    prefs.email_answers = False
    await db.flush()
    quiet_q = await ask(
        await make_client(quiet), utd, title="A question from someone who prefers no email"
    )
    await answer(await make_client(answerers[0]), quiet_q["id"], "Answer without an email")
    assert await outbox(db, to_email=quiet.email, category="notification.question_answered") == []
    assert len(await notifications(db, quiet, NotificationType.QUESTION_ANSWERED)) == 1


async def test_a_failure_while_answering_rolls_everything_back(
    db: AsyncSession, make_client: ClientFactory, utd: University, monkeypatch: pytest.MonkeyPatch
) -> None:
    asker, answerer = await create_discoverable_user(db), await create_discoverable_user(db)
    q = await ask(await make_client(asker), utd)

    async def broken(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("notification store down")

    monkeypatch.setattr(qa_service, "notify_question_answered", broken)
    with pytest.raises(RuntimeError):
        await (await make_client(answerer)).post(
            f"{QUESTIONS}/{q['id']}/answers", json={"body": "Lost answer"}
        )
    count = (
        await db.execute(
            select(func.count()).select_from(Answer).where(Answer.question_id == uuid.UUID(q["id"]))
        )
    ).scalar_one()
    assert count == 0


async def test_rate_limits_apply_to_posting_and_voting(
    db: AsyncSession, make_client: ClientFactory, utd: University, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(rate_limit.LIMITS, "question_user", rate_limit.RateLimit(1, 3600))
    monkeypatch.setitem(rate_limit.LIMITS, "vote_user", rate_limit.RateLimit(1, 3600))
    client = await make_client(await create_discoverable_user(db))
    q = await ask(client, utd)
    assert (
        code(
            await client.post(
                QUESTIONS,
                json={
                    "university_id": str(utd.id),
                    "category": "general",
                    "title": "Second question in a row",
                    "body": BODY,
                },
            )
        )
        == "rate_limited"
    )
    a = await answer(await make_client(await create_discoverable_user(db)), q["id"])
    voter = await make_client(await create_discoverable_user(db))
    await voter.post(f"{API}/answers/{a['id']}/vote")
    assert code(await voter.post(f"{API}/answers/{a['id']}/vote")) == "rate_limited"


# --- Account deletion and contributions -------------------------------------------------------


async def test_account_deletion_detaches_posts_and_drops_votes(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    asker, answerer = await create_discoverable_user(db), await create_discoverable_user(db)
    q = await ask(await make_client(asker), utd)
    a = await answer(await make_client(answerer), q["id"])
    asker_client = await make_client(asker)
    await asker_client.post(f"{API}/answers/{a['id']}/vote")
    response = await asker_client.post(
        f"{API}/users/me/delete", json={"password": DEFAULT_PASSWORD}
    )
    assert response.status_code in (200, 202, 204), response.text
    detail = await get(await make_client(), f"{QUESTIONS}/{q['id']}")
    assert detail["author"] is None  # shown as a former member
    assert detail["answers"][0]["helpful_count"] == 0  # the deleted member's vote went with them


async def test_contributions_respect_profile_privacy(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    member = await create_discoverable_user(db)
    viewer = await create_discoverable_user(db)
    other = await create_discoverable_user(db)
    member_client = await make_client(member)
    q = await ask(member_client, utd)
    other_q = await ask(await make_client(other), utd, title="Someone else's question here")
    a = await answer(member_client, other_q["id"], "My contribution")
    await (await make_client(other)).post(f"{API}/answers/{a['id']}/accept")
    await (await make_client(viewer)).post(f"{API}/answers/{a['id']}/vote")
    data = await get(await make_client(viewer), f"{API}/profiles/{member.id}/contributions")
    assert (
        data["questions"],
        data["answers"],
        data["accepted_answers"],
        data["helpful_votes"],
    ) == (1, 1, 1, 1)
    assert [x["id"] for x in data["recent_questions"]] == [q["id"]]
    assert data["recent_answers"][0]["question_title"] == "Someone else's question here"
    await block(db, member, viewer)
    await db.commit()
    assert (
        await (await make_client(viewer)).get(f"{API}/profiles/{member.id}/contributions")
    ).status_code == 404
    assert (
        await (await make_client()).get(f"{API}/profiles/{member.id}/contributions")
    ).status_code == 401


async def test_university_page_counts_visible_questions(
    db: AsyncSession, make_client: ClientFactory, utd: University
) -> None:
    client = await make_client(await create_discoverable_user(db))
    await ask(client, utd)
    gone = await ask(client, utd, title="A question I will delete shortly")
    await client.delete(f"{QUESTIONS}/{gone['id']}")
    assert (await get(await make_client(), f"{API}/universities/{utd.slug}"))["counts"][
        "questions"
    ] == 1


# --- Real concurrency ---------------------------------------------------------------------------


@pytest.fixture
async def committed_answer(engine: AsyncEngine) -> AsyncIterator[dict[str, Any]]:
    """A committed question with two answers and five voters; removed afterwards."""
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        university = await create_university(setup)
        asker = await create_discoverable_user(setup)
        authors = [await create_discoverable_user(setup) for _ in range(2)]
        voters = [await create_discoverable_user(setup) for _ in range(5)]
        question = Question(
            author_id=asker.id,
            university_id=university.id,
            category=QuestionCategory.GENERAL,
            title="Concurrency question here",
            body=BODY,
        )
        setup.add(question)
        await setup.flush()
        answers = [
            Answer(question_id=question.id, author_id=a.id, body=f"Answer {i}")
            for i, a in enumerate(authors)
        ]
        setup.add_all(answers)
        await setup.commit()
    users = [asker, *authors, *voters]
    try:
        yield {
            "asker": asker.id,
            "answers": [x.id for x in answers],
            "voters": [v.id for v in voters],
            "question": question.id,
        }
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(Question).where(Question.id == question.id))
            await cleanup.execute(delete(User).where(User.id.in_([u.id for u in users])))
            # Institutions are directory data: removed as the owner (stage C).
            await cleanup.execute(text("SET LOCAL ROLE unibridge_owner"))
            await cleanup.execute(delete(University).where(University.id == university.id))
            await cleanup.commit()


async def _as(
    engine: AsyncEngine, user_id: uuid.UUID, work: Callable[[AsyncSession, User], Awaitable[Any]]
) -> Any:
    async with AsyncSession(engine, expire_on_commit=False) as session:
        user = await session.get(User, user_id)
        assert user is not None
        try:
            result = await work(session, user)
            await session.commit()
        except AppError as exc:
            await session.rollback()
            return exc.code
        return result


async def test_concurrent_votes_count_each_member_once(
    engine: AsyncEngine, committed_answer: dict[str, Any]
) -> None:
    target = committed_answer["answers"][0]

    def voting(session: AsyncSession, user: User) -> Awaitable[Any]:
        return qa_service.vote(session, user, target)

    voter = committed_answer["voters"][0]
    same_member = [_as(engine, voter, voting) for _ in range(4)]
    others = [_as(engine, v, voting) for v in committed_answer["voters"][1:]]
    await asyncio.wait_for(asyncio.gather(*same_member, *others), timeout=30)
    async with AsyncSession(engine) as check:
        votes = (
            await check.execute(
                select(func.count()).select_from(AnswerVote).where(AnswerVote.answer_id == target)
            )
        ).scalar_one()
    assert votes == 5  # four simultaneous votes from one member count once


async def test_concurrent_accepts_leave_exactly_one_accepted_answer(
    engine: AsyncEngine, committed_answer: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = committed_answer["answers"]
    barrier = asyncio.Barrier(2)
    readable = qa_service._readable_answer

    async def read_then_wait(*args: Any, **kwargs: Any) -> Any:
        result = await readable(*args, **kwargs)
        await barrier.wait()  # both requests passed every check
        return result

    monkeypatch.setattr(qa_service, "_readable_answer", read_then_wait)

    def accepting(answer_id: uuid.UUID) -> Callable[[AsyncSession, User], Awaitable[Any]]:
        return lambda session, user: qa_service.accept(session, user, answer_id)

    await asyncio.wait_for(
        asyncio.gather(
            _as(engine, committed_answer["asker"], accepting(first)),
            _as(engine, committed_answer["asker"], accepting(second)),
        ),
        timeout=30,
    )
    async with AsyncSession(engine) as check:
        accepted = (
            (
                await check.execute(
                    select(Answer.id).where(
                        Answer.question_id == committed_answer["question"], Answer.is_accepted
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(accepted) == 1
