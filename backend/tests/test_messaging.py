"""Direct messaging: access and sessions, who may message whom (connections, removal, blocks,
suspension, restriction), the send path (validation, plain text, ordering, idempotency, rate
limits, notifications), history pagination, read state, reporting and moderating messages,
account deletion, privacy of message text, and real concurrent transactions."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, event, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from app.core import rate_limit
from app.core.config import get_settings
from app.core.enums import (
    ConnectionReason,
    ConnectionRequestStatus,
    NotificationType,
    ReportTargetType,
    UserRole,
    UserStatus,
)
from app.core.exceptions import AppError
from app.db.session import get_engine
from app.models.networking import (
    Connection,
    ConnectionRequest,
    Conversation,
    ConversationParticipant,
    Message,
)
from app.models.notification import Notification
from app.models.safety import AuditLog, ModerationAction, Report
from app.models.user import User, UserPreferences, UserSession
from app.schemas.messages import MessageCreate
from app.services import connections as connection_service
from app.services import messaging as messaging_service
from app.services.messaging import direct_key, ensure_direct_conversation
from app.services.user_summaries import MASKED_NAME
from app.services.visibility import ordered_pair
from tests.conftest import ClientFactory
from tests.factories import (
    DEFAULT_PASSWORD,
    arranged_by_owner,
    create_discoverable_user,
    create_user,
)
from tests.helpers_auth import outbox
from tests.helpers_profiles import API, block

CONVERSATIONS = f"{API}/conversations"
REPORTS = f"{API}/reports"
ADMIN = f"{API}/admin"


# --- Arrange & act helpers ------------------------------------------------------------------


async def connected(
    db: AsyncSession, a: User | None = None, b: User | None = None
) -> tuple[User, User, uuid.UUID]:
    """Two connected members (accepted request + connection) and their conversation."""
    a = a or await create_discoverable_user(db)
    b = b or await create_discoverable_user(db)
    request = ConnectionRequest(
        sender_id=a.id,
        recipient_id=b.id,
        reason=ConnectionReason.STUDY_PARTNER,
        message="Study for the midterm together?",
        status=ConnectionRequestStatus.ACCEPTED,
        responded_at=datetime.now(UTC),
    )
    db.add(request)
    await db.flush()
    low, high = ordered_pair(a.id, b.id)
    db.add(Connection(user_a_id=low, user_b_id=high, request_id=request.id))
    await db.flush()
    return a, b, await ensure_direct_conversation(db, a.id, b.id)


def messages_url(conversation_id: uuid.UUID | str) -> str:
    return f"{CONVERSATIONS}/{conversation_id}/messages"


async def send(
    client: httpx.AsyncClient,
    conversation_id: uuid.UUID | str,
    body: str = "Hello!",
    *,
    expect: int = 201,
    client_id: uuid.UUID | None = None,
    **extra: Any,
) -> dict[str, Any]:
    payload = {"body": body, "client_message_id": str(client_id or uuid.uuid4()), **extra}
    response = await client.post(messages_url(conversation_id), json=payload)
    assert response.status_code == expect, response.text
    return response.json()


async def get(client: httpx.AsyncClient, url: str, expect: int = 200, **params: Any) -> Any:
    response = await client.get(url, params=params)
    assert response.status_code == expect, response.text
    return response.json()


async def mark_read(
    client: httpx.AsyncClient, conversation_id: uuid.UUID | str, up_to_seq: int, expect: int = 200
) -> dict[str, Any]:
    response = await client.post(
        f"{CONVERSATIONS}/{conversation_id}/read", json={"up_to_seq": up_to_seq}
    )
    assert response.status_code == expect, response.text
    return response.json()


def code(body: dict[str, Any]) -> str:
    return str(body["error"]["code"])


async def message_rows(db: AsyncSession, conversation_id: uuid.UUID) -> list[Message]:
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.seq)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def message_notifications(db: AsyncSession, user: User) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == user.id, Notification.type == NotificationType.NEW_MESSAGE)
        .order_by(Notification.created_at)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def set_status(
    db: AsyncSession, user: User, status: UserStatus, *, days: int | None = 3
) -> None:
    until = datetime.now(UTC) + timedelta(days=days) if days else None
    async with arranged_by_owner(db):  # a moderator's decision
        await db.execute(
            update(User).where(User.id == user.id).values(status=status, status_until=until)
        )
    await db.commit()


# --- Access -----------------------------------------------------------------------------------


async def test_every_endpoint_requires_sign_in(make_client: ClientFactory) -> None:
    anonymous = await make_client()
    some_id = uuid.uuid4()
    calls = [
        anonymous.get(CONVERSATIONS),
        anonymous.get(f"{CONVERSATIONS}/unread-count"),
        anonymous.post(CONVERSATIONS, json={"user_id": str(some_id)}),
        anonymous.get(f"{CONVERSATIONS}/{some_id}"),
        anonymous.get(messages_url(some_id)),
        anonymous.post(
            messages_url(some_id), json={"body": "hi", "client_message_id": str(uuid.uuid4())}
        ),
        anonymous.post(f"{CONVERSATIONS}/{some_id}/read", json={"up_to_seq": 1}),
    ]
    for response in await asyncio.gather(*calls):
        assert response.status_code == 401, response.text
        assert code(response.json()) == "not_authenticated"


async def test_forged_revoked_and_unverified_sessions_lose_access(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, _b, conversation_id = await connected(db)
    forged = await make_client()
    forged.cookies.set(get_settings().session_cookie_name, "not-a-real-session-token")
    assert (await forged.get(CONVERSATIONS)).status_code == 401

    client = await make_client(a)
    assert (await client.get(f"{CONVERSATIONS}/{conversation_id}")).status_code == 200
    await db.execute(
        delete(UserSession).where(UserSession.user_id == a.id)
    )  # signed out everywhere
    await db.commit()
    for response in (
        await client.get(messages_url(conversation_id)),
        await client.post(
            messages_url(conversation_id),
            json={"body": "still here?", "client_message_id": str(uuid.uuid4())},
        ),
    ):
        assert response.status_code == 401
    assert await message_rows(db, conversation_id) == []

    unverified = await make_client(await create_discoverable_user(db, verified=False))
    for path in (CONVERSATIONS, f"{CONVERSATIONS}/unread-count"):
        response = await unverified.get(path)
        assert (response.status_code, code(response.json())) == (403, "email_not_verified")


async def test_writes_need_the_csrf_token_and_an_allowed_origin(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, _b, conversation_id = await connected(db)
    client = await make_client(a)
    payload = {"body": "hi", "client_message_id": str(uuid.uuid4())}
    # A cross-site page riding on the member's cookies is refused before any route runs.
    for headers in ({"Origin": "https://evil.example.com"}, {"Sec-Fetch-Site": "cross-site"}):
        response = await client.post(messages_url(conversation_id), json=payload, headers=headers)
        assert (response.status_code, code(response.json())) == (403, "forbidden_origin")
    del client.headers[get_settings().csrf_header_name]
    response = await client.post(messages_url(conversation_id), json=payload)
    assert (response.status_code, code(response.json())) == (403, "csrf_failed")
    assert await message_rows(db, conversation_id) == []


async def test_invalid_bodies_and_cursors(db: AsyncSession, make_client: ClientFactory) -> None:
    a, _b, conversation_id = await connected(db)
    client = await make_client(a)
    for payload in (
        {"body": "", "client_message_id": str(uuid.uuid4())},
        {"body": "  \n\t ​ ", "client_message_id": str(uuid.uuid4())},  # blank once cleaned
        {"body": "x" * 4001, "client_message_id": str(uuid.uuid4())},
        {"body": "hi"},
        {"body": "hi", "client_message_id": "not-a-uuid"},
        {"client_message_id": str(uuid.uuid4())},
    ):
        response = await client.post(messages_url(conversation_id), json=payload)
        assert (response.status_code, code(response.json())) == (422, "validation_error")
        assert "x" * 50 not in response.text  # validation errors never echo the input
    assert (await send(client, conversation_id, "y" * 4000))["seq"] == 1  # the limit itself is fine

    both = await get(client, messages_url(conversation_id), 400, before_seq=5, after_seq=1)
    assert code(both) == "invalid_cursor"
    assert (
        await client.get(messages_url(conversation_id), params={"before_seq": -1})
    ).status_code == 422
    assert (
        await client.get(messages_url(conversation_id), params={"limit": 101})
    ).status_code == 422
    assert (await client.get(f"{CONVERSATIONS}/not-a-uuid")).status_code == 404
    response = await client.post(f"{CONVERSATIONS}/{conversation_id}/read", json={"up_to_seq": -1})
    assert response.status_code == 422


async def test_database_enforces_pairs_participants_and_non_blank_bodies(
    db: AsyncSession,
) -> None:
    a, b, conversation_id = await connected(db)
    outsider = await create_discoverable_user(db)
    low, high = ordered_pair(a.id, b.id)
    for key in (f"{high}:{low}", f"{a.id}:{a.id}"):  # second spelling of a pair, self-pair
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                db.add(Conversation(direct_key=key))
                await db.flush()
    with pytest.raises(IntegrityError):  # one conversation per pair
        async with db.begin_nested():
            db.add(Conversation(direct_key=direct_key(a.id, b.id)))
            await db.flush()
    for sender, body, seq in (
        (outsider.id, "I'm not in this", 1),
        (a.id, " \n\t ", 1),
        (a.id, "ok", 0),
    ):
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                db.add(
                    Message(conversation_id=conversation_id, seq=seq, sender_id=sender, body=body)
                )
                await db.flush()
    assert await message_rows(db, conversation_id) == []


# --- Conversations ----------------------------------------------------------------------------


async def test_accepting_a_request_opens_one_shared_conversation(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    client_a, client_b = await make_client(a), await make_client(b)
    sent = await client_a.post(
        f"{API}/connections/requests", json={"recipient_id": str(b.id), "reason": "networking"}
    )
    assert sent.status_code == 201
    accepted = await client_b.patch(
        f"{API}/connections/requests/{sent.json()['id']}", json={"action": "accept"}
    )
    assert accepted.status_code == 200

    opened_a = (await client_a.post(CONVERSATIONS, json={"user_id": str(b.id)})).json()
    opened_b = (await client_b.post(CONVERSATIONS, json={"user_id": str(a.id)})).json()
    assert opened_a["id"] == opened_b["id"]
    assert opened_a["other_user"]["id"] == str(b.id) and opened_b["other_user"]["id"] == str(a.id)
    assert opened_a["can_send"] is True and opened_a["cannot_send_reason"] is None
    assert opened_a["context"]["reason"] == "networking" and opened_a["context"]["sent_by_me"]
    assert opened_b["context"]["sent_by_me"] is False

    rows = (
        (
            await db.execute(
                select(Conversation).where(Conversation.direct_key == direct_key(a.id, b.id))
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1 and str(rows[0].id) == opened_a["id"]
    low, high = ordered_pair(a.id, b.id)
    assert rows[0].direct_key == f"{low}:{high}"  # canonical order
    participants = (
        (
            await db.execute(
                select(ConversationParticipant.user_id).where(
                    ConversationParticipant.conversation_id == rows[0].id
                )
            )
        )
        .scalars()
        .all()
    )
    assert set(participants) == {a.id, b.id}

    # Connection cards and the profile point at the same conversation.
    listed = await get(client_a, f"{API}/connections")
    assert listed["items"][0]["conversation_id"] == opened_a["id"]
    profile = await get(client_a, f"{API}/profiles/{b.id}")
    assert profile["viewer_context"]["can_message"] is True
    assert profile["viewer_context"]["conversation_id"] == opened_a["id"]
    # Empty conversations stay out of the inbox until someone writes.
    assert (await get(client_a, CONVERSATIONS))["items"] == []


async def test_opening_needs_a_connection_and_reveals_nothing_else(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    viewer = await create_discoverable_user(db)
    stranger = await create_discoverable_user(db)
    pending = await create_discoverable_user(db)
    blocker = await create_discoverable_user(db)
    suspended = await create_discoverable_user(db)
    db.add(
        ConnectionRequest(
            sender_id=viewer.id,
            recipient_id=pending.id,
            reason=ConnectionReason.NETWORKING,
            message="",
        )
    )
    await connected(db, viewer, blocker)
    await connected(db, viewer, suspended)
    await block(db, blocker, viewer)
    await set_status(db, suspended, UserStatus.SUSPENDED)
    client = await make_client(viewer)

    async def open_with(user_id: uuid.UUID, expect: int) -> dict[str, Any]:
        response = await client.post(CONVERSATIONS, json={"user_id": str(user_id)})
        assert response.status_code == expect, response.text
        return response.json()

    assert code(await open_with(viewer.id, 400)) == "cannot_message_self"
    assert code(await open_with(stranger.id, 409)) == "not_connected"
    assert code(await open_with(pending.id, 409)) == "not_connected"  # pending isn't enough
    missing = await open_with(uuid.uuid4(), 404)
    for hidden in (blocker.id, suspended.id):  # same answer as an account that doesn't exist
        body = await open_with(hidden, 404)
        assert body["error"]["message"] == missing["error"]["message"]
    count = (
        await db.execute(
            select(func.count())
            .select_from(Conversation)
            .where(
                Conversation.direct_key.in_(
                    [direct_key(viewer.id, u.id) for u in (stranger, pending)]
                )
            )
        )
    ).scalar_one()
    assert count == 0

    await set_status(db, viewer, UserStatus.RESTRICTED)
    assert code(await open_with(stranger.id, 403)) == "account_restricted"


# --- Sending --------------------------------------------------------------------------------


async def test_send_persists_orders_and_notifies_once(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db, display_name="Avery Sender")
    b = await create_discoverable_user(db, display_name="Blake Reader")
    a, b, conversation_id = await connected(db, a, b)
    client_a, client_b = await make_client(a), await make_client(b)

    first = await send(client_a, conversation_id, "Coffee before class?")
    # A forged sender is ignored: the session decides who sends.
    second = await send(client_a, conversation_id, "Free on Tuesday?", sender_id=str(b.id))
    assert (first["seq"], second["seq"]) == (1, 2)
    assert first["is_mine"] and first["sender_id"] == str(a.id)
    assert first["client_message_id"] is not None
    rows = await message_rows(db, conversation_id)
    assert [(m.seq, m.sender_id, m.body) for m in rows] == [
        (1, a.id, "Coffee before class?"),
        (2, a.id, "Free on Tuesday?"),
    ]

    inbox_b = await get(client_b, CONVERSATIONS)
    [row] = inbox_b["items"]
    assert row["id"] == str(conversation_id) and row["other_user"]["display_name"] == "Avery Sender"
    assert row["last_message"] == {
        "seq": 2,
        "preview": "Free on Tuesday?",
        "is_mine": False,
        "created_at": second["created_at"],
    }
    assert row["unread_count"] == 2 and row["can_send"] is True
    assert await get(client_b, f"{CONVERSATIONS}/unread-count") == {
        "unread_conversations": 1,
        "unread_messages": 2,
    }
    seen_by_b = await get(client_b, messages_url(conversation_id))
    assert [m["body"] for m in seen_by_b["items"]] == ["Coffee before class?", "Free on Tuesday?"]
    assert all(not m["is_mine"] and m["client_message_id"] is None for m in seen_by_b["items"])

    # One coalesced notification (count 2), linking to the conversation, without the text.
    [note] = await message_notifications(db, b)
    assert note.data == {"count": 2} and note.actor_id == a.id and note.entity_id == conversation_id
    feed = await get(client_b, f"{API}/notifications")
    assert feed["items"][0]["title"] == "Avery Sender sent you 2 new messages"
    assert feed["items"][0]["link"] == f"/messages/{conversation_id}"
    assert "Tuesday" not in str(feed)
    # One email per conversation per cooldown window, with no message text in it.
    [email] = await outbox(db, to_email=b.email, category="notification.new_message")
    assert "New message from Avery Sender" in email.subject
    assert "Tuesday" not in email.text and "Coffee" not in email.text
    assert f"/messages/{conversation_id}" in email.text

    reply = await send(client_b, conversation_id, "Tuesday works!")
    assert reply["seq"] == 3
    assert (await get(client_a, CONVERSATIONS))["items"][0]["unread_count"] == 1
    conversation = await db.get(Conversation, conversation_id, populate_existing=True)
    assert conversation is not None and conversation.last_message_seq == 3
    assert conversation.last_message_at == datetime.fromisoformat(reply["created_at"])


async def test_message_text_is_stored_and_returned_as_plain_text(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    client = await make_client(a)
    payloads = [
        "<script>alert('x')</script><img src=x onerror=alert(1)>",
        "'; DROP TABLE messages; --",
        "line one\nline two",
        "**not markdown** <b>not html</b> &amp;",
    ]
    for body in payloads:
        assert (await send(client, conversation_id, body))["body"] == body
    assert (await send(client, conversation_id, "zero​width‮"))["body"] == "zerowidth"
    listed = await get(await make_client(b), messages_url(conversation_id))
    assert [m["body"] for m in listed["items"]] == [*payloads, "zerowidth"]
    response = await client.get(messages_url(conversation_id))
    assert response.headers["content-type"].startswith("application/json")
    assert (await db.execute(text("SELECT count(*) FROM messages"))).scalar_one() >= 5  # intact


async def test_nonparticipants_get_the_same_404_as_a_missing_conversation(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, _b, conversation_id = await connected(db)
    await send(await make_client(a), conversation_id, "private")
    outsider = await create_discoverable_user(db)
    await connected(db, outsider, a)  # connected to one participant: still not a participant
    client = await make_client(outsider)
    for target in (conversation_id, uuid.uuid4()):
        responses = [
            await client.get(f"{CONVERSATIONS}/{target}"),
            await client.get(messages_url(target)),
            await client.post(
                messages_url(target),
                json={"body": "let me in", "client_message_id": str(uuid.uuid4())},
            ),
            await client.post(f"{CONVERSATIONS}/{target}/read", json={"up_to_seq": 99}),
        ]
        for response in responses:
            assert response.status_code == 404, response.text
            assert response.json()["error"]["message"] == "We couldn't find that conversation."
            assert "private" not in response.text
    rows = await message_rows(db, conversation_id)
    assert [m.body for m in rows] == ["private"]
    reads = (
        (
            await db.execute(
                select(ConversationParticipant.last_read_seq).where(
                    ConversationParticipant.conversation_id == conversation_id
                )
            )
        )
        .scalars()
        .all()
    )
    assert sorted(reads) == [0, 0]  # nobody's read state moved


async def test_removing_the_connection_stops_sending_and_reconnecting_reuses_history(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    client_a, client_b = await make_client(a), await make_client(b)
    await send(client_a, conversation_id, "See you at the library")
    await send(client_b, conversation_id, "On my way")
    connection_id = (await get(client_a, f"{API}/connections"))["items"][0]["id"]
    assert (await client_a.delete(f"{API}/connections/{connection_id}")).status_code == 204

    for client in (client_a, client_b):
        refused = await send(client, conversation_id, "one more thing", expect=409)
        assert code(refused) == "not_connected"
        detail = await get(client, f"{CONVERSATIONS}/{conversation_id}")
        assert (detail["can_send"], detail["cannot_send_reason"]) == (False, "not_connected")
        assert detail["context"] is None and detail["other_user"]["masked"] is False
        history = await get(client, messages_url(conversation_id))
        assert [m["body"] for m in history["items"]] == ["See you at the library", "On my way"]
    assert len(await message_rows(db, conversation_id)) == 2
    reopened = await client_b.post(CONVERSATIONS, json={"user_id": str(a.id)})
    assert (reopened.status_code, code(reopened.json())) == (409, "not_connected")

    # Reconnect (a may ask again; b waits out the cool-down): the same thread continues.
    sent = await client_a.post(
        f"{API}/connections/requests", json={"recipient_id": str(b.id), "reason": "networking"}
    )
    await client_b.patch(
        f"{API}/connections/requests/{sent.json()['id']}", json={"action": "accept"}
    )
    opened = (await client_b.post(CONVERSATIONS, json={"user_id": str(a.id)})).json()
    assert opened["id"] == str(conversation_id) and opened["can_send"] is True
    assert (await send(client_b, conversation_id, "Back again"))["seq"] == 3
    count = (
        await db.execute(
            select(func.count()).where(Conversation.direct_key == direct_key(a.id, b.id))
        )
    ).scalar_one()
    assert count == 1


async def test_blocking_stops_messages_both_ways_without_revealing_the_block(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db, display_name="Quinn Blocker")
    a, b, conversation_id = await connected(db, a)
    client_a, client_b = await make_client(a), await make_client(b)
    await send(client_b, conversation_id, "Hey")
    await send(client_a, conversation_id, "Unread by b")
    assert (await client_a.post(f"{API}/blocks", json={"user_id": str(b.id)})).status_code == 201

    for client in (client_a, client_b):
        refused = await send(client, conversation_id, "after the block", expect=409)
        assert code(refused) == "unavailable"
        detail = await get(client, f"{CONVERSATIONS}/{conversation_id}")
        assert detail["other_user"]["masked"] is True
        assert detail["other_user"]["display_name"] == MASKED_NAME
        assert (detail["can_send"], detail["cannot_send_reason"]) == (False, "unavailable")
        assert detail["unread_count"] == 0 and detail["context"] is None
        # History stays readable to both (documented policy; needed for reports).
        history = await get(client, messages_url(conversation_id))
        assert [m["body"] for m in history["items"]] == ["Hey", "Unread by b"]
    assert code((await client_b.post(CONVERSATIONS, json={"user_id": str(a.id)})).json()) == (
        "not_found"
    )
    # No badge or notification crosses the block, and the name can't find the conversation.
    assert await get(client_b, f"{CONVERSATIONS}/unread-count") == {
        "unread_conversations": 0,
        "unread_messages": 0,
    }
    assert await message_notifications(db, b) == []
    assert (await get(client_b, CONVERSATIONS, q="Quinn"))["items"] == []
    [masked] = (await get(client_b, CONVERSATIONS))["items"]
    assert masked["other_user"]["masked"] and masked["unread_count"] == 0

    # Unblocking doesn't bring the connection back: messaging stays closed.
    assert (await client_a.delete(f"{API}/blocks/{b.id}")).status_code == 204
    refused = await send(client_b, conversation_id, "are we good?", expect=409)
    assert code(refused) == "not_connected"
    assert len(await message_rows(db, conversation_id)) == 2


async def test_suspended_members_cant_send_or_be_messaged(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    client_a, client_b = await make_client(a), await make_client(b)
    await send(client_b, conversation_id, "Before the suspension")
    await set_status(db, b, UserStatus.SUSPENDED)

    # The suspended member's live session is refused on every call.
    for response in (
        await client_b.get(CONVERSATIONS),
        await client_b.post(
            messages_url(conversation_id),
            json={"body": "can I still?", "client_message_id": str(uuid.uuid4())},
        ),
    ):
        assert (response.status_code, code(response.json())) == (403, "account_suspended")
    # The other member can't write to them and sees them masked (like any unavailable member).
    assert code(await send(client_a, conversation_id, "hello?", expect=409)) == "unavailable"
    detail = await get(client_a, f"{CONVERSATIONS}/{conversation_id}")
    assert detail["other_user"]["masked"] and detail["cannot_send_reason"] == "unavailable"
    assert (await get(client_a, f"{CONVERSATIONS}/unread-count"))["unread_messages"] == 0

    # Once the suspension lapses, the connection still stands, so messaging resumes.
    async with arranged_by_owner(db):  # the suspension's end date passes
        await db.execute(
            update(User)
            .where(User.id == b.id)
            .values(status_until=datetime.now(UTC) - timedelta(minutes=1))
        )
    await db.commit()
    assert (await send(client_a, conversation_id, "Welcome back"))["seq"] == 2


async def test_restricted_members_can_read_and_report_but_not_send(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    client_a = await make_client(a)
    message = await send(await make_client(b), conversation_id, "Rude message")
    await set_status(db, a, UserStatus.RESTRICTED, days=7)

    refused = await send(client_a, conversation_id, "reply", expect=403)
    assert code(refused) == "account_restricted"
    [row] = (await get(client_a, CONVERSATIONS))["items"]
    assert (row["can_send"], row["cannot_send_reason"]) == (False, "restricted")
    assert len((await get(client_a, messages_url(conversation_id)))["items"]) == 1
    assert (await mark_read(client_a, conversation_id, 1))["unread_count"] == 0
    response = await client_a.post(
        REPORTS,
        json={
            "target_type": "conversation",
            "target_id": str(conversation_id),
            "reason": "harassment",
            "message_ids": [message["id"]],
            "share_messages": True,
        },
    )
    assert response.status_code == 201, response.text


# --- Pagination, inbox and read state -------------------------------------------------------


async def test_history_pages_are_stable_while_new_messages_arrive(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    client_a, client_b = await make_client(a), await make_client(b)
    for i in range(1, 8):
        await send(client_a if i % 2 else client_b, conversation_id, f"message {i}")
    url = messages_url(conversation_id)

    def seqs(page: dict[str, Any]) -> list[int]:
        return [m["seq"] for m in page["items"]]

    latest = await get(client_a, url, limit=3)
    assert (seqs(latest), latest["has_more"], latest["next_cursor"]) == ([5, 6, 7], True, "5")
    await send(client_b, conversation_id, "message 8")  # arrives while paging back
    older = await get(client_a, url, limit=3, before_seq=latest["next_cursor"])
    assert (seqs(older), older["has_more"], older["next_cursor"]) == ([2, 3, 4], True, "2")
    oldest = await get(client_a, url, limit=3, before_seq=older["next_cursor"])
    assert (seqs(oldest), oldest["has_more"], oldest["next_cursor"]) == ([1], False, None)
    assert sorted(seqs(latest) + seqs(older) + seqs(oldest)) == list(range(1, 8))

    # Catching up (polling or after reconnecting): everything after the last seq seen.
    sync = await get(client_a, url, limit=2, after_seq=4)
    assert (seqs(sync), sync["has_more"], sync["next_cursor"]) == ([5, 6], True, "6")
    rest = await get(client_a, url, limit=2, after_seq=sync["next_cursor"])
    assert (seqs(rest), rest["has_more"]) == ([7, 8], False)
    assert (await get(client_a, url, after_seq=8))["items"] == []


async def test_inbox_orders_pages_and_searches_by_name(
    db: AsyncSession, make_client: ClientFactory, connection: AsyncConnection
) -> None:
    viewer = await create_discoverable_user(db)
    names = ["Rowan Alpha", "Sky Bravo", "Tate Charlie"]
    partners: list[tuple[User, uuid.UUID]] = []
    for name in names:
        _, other, conversation_id = await connected(
            db, viewer, await create_discoverable_user(db, display_name=name)
        )
        partners.append((other, conversation_id))
    _, _, silent = await connected(db, viewer)  # no messages: not in the inbox
    client = await make_client(viewer)
    base = datetime.now(UTC) - timedelta(hours=1)
    for minutes, (other, conversation_id) in enumerate(partners):
        await send(await make_client(other), conversation_id, f"Hi from {other.id}")
        # One test is one transaction (now() doesn't move): spread the activity explicitly.
        await db.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(last_message_at=base + timedelta(minutes=minutes))
        )
    await db.commit()

    first = await get(client, CONVERSATIONS, limit=2)
    assert [r["other_user"]["display_name"] for r in first["items"]] == [
        "Tate Charlie",
        "Sky Bravo",
    ]
    assert first["has_more"] and first["next_cursor"]
    second = await get(client, CONVERSATIONS, limit=2, cursor=first["next_cursor"])
    assert [r["other_user"]["display_name"] for r in second["items"]] == ["Rowan Alpha"]
    assert second["has_more"] is False and second["next_cursor"] is None
    assert str(silent) not in {r["id"] for r in first["items"] + second["items"]}

    assert [
        r["other_user"]["display_name"]
        for r in (await get(client, CONVERSATIONS, q="bra"))["items"]
    ] == ["Sky Bravo"]
    assert (await get(client, CONVERSATIONS, q="%"))["items"] == []  # wildcards are literal
    assert code(await get(client, CONVERSATIONS, 400, cursor="garbage")) == "invalid_cursor"

    # A fixed number of queries per page, whatever its size (no N+1).
    statements: list[str] = []

    def count(*args: Any) -> None:
        statements.append(str(args[2]))

    event.listen(connection.sync_connection, "before_cursor_execute", count)
    try:
        await get(client, CONVERSATIONS, limit=1)
        one = len(statements)
        statements.clear()
        await get(client, CONVERSATIONS, limit=3)
        three = len(statements)
    finally:
        event.remove(connection.sync_connection, "before_cursor_execute", count)
    assert one == three


async def test_read_state_is_monotonic_personal_and_clears_the_notification(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    client_a, client_b = await make_client(a), await make_client(b)
    for body in ("one", "two", "three"):
        await send(client_a, conversation_id, body)
    assert (await get(client_b, f"{CONVERSATIONS}/{conversation_id}"))["unread_count"] == 3

    assert await mark_read(client_b, conversation_id, 2) == {"last_read_seq": 2, "unread_count": 1}
    [note] = await message_notifications(db, b)
    assert note.read_at is None  # something is still unread
    assert await mark_read(client_b, conversation_id, 1) == {"last_read_seq": 2, "unread_count": 1}
    assert await mark_read(client_b, conversation_id, 10**12) == {
        "last_read_seq": 3,  # capped at the last message
        "unread_count": 0,
    }
    [note] = await message_notifications(db, b)
    assert note.read_at is not None
    assert await get(client_b, f"{CONVERSATIONS}/unread-count") == {
        "unread_conversations": 0,
        "unread_messages": 0,
    }
    # Only b's own row moved; a's own messages never count as unread for a.
    reads = dict(
        (
            await db.execute(
                select(ConversationParticipant.user_id, ConversationParticipant.last_read_seq)
                .where(ConversationParticipant.conversation_id == conversation_id)
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    assert reads == {a.id: 0, b.id: 3}
    assert (await get(client_a, f"{CONVERSATIONS}/{conversation_id}"))["unread_count"] == 0

    # A new message after reading starts a fresh notification.
    await send(client_a, conversation_id, "four")
    notes = await message_notifications(db, b)
    assert sorted((n.read_at is None, n.data["count"]) for n in notes) == [(False, 3), (True, 1)]


# --- Idempotency, rate limits, rollback -------------------------------------------------------


async def test_retries_with_the_same_client_id_store_one_message(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    client_a, client_b = await make_client(a), await make_client(b)
    client_id = uuid.uuid4()
    first = await send(client_a, conversation_id, "Only once", client_id=client_id)
    again = await send(client_a, conversation_id, "Only once", client_id=client_id, expect=200)
    assert again == first
    [note] = await message_notifications(db, b)
    assert note.data == {"count": 1}  # the retry didn't notify again

    reused = await send(
        client_a, conversation_id, "Something else", client_id=client_id, expect=409
    )
    assert code(reused) == "client_message_id_reused"
    # Client ids are per sender: the other member may use the same value.
    assert (await send(client_b, conversation_id, "Mine", client_id=client_id))["seq"] == 2

    # A retry that arrives after messaging closed still gets the stored message back.
    connection_id = (await get(client_a, f"{API}/connections"))["items"][0]["id"]
    await client_a.delete(f"{API}/connections/{connection_id}")
    assert (await send(client_a, conversation_id, "Only once", client_id=client_id, expect=200))[
        "id"
    ] == first["id"]
    assert [m.body for m in await message_rows(db, conversation_id)] == ["Only once", "Mine"]


async def test_sending_is_rate_limited(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(rate_limit.LIMITS, "message_burst_user", rate_limit.RateLimit(3, 60))
    a, _b, conversation_id = await connected(db)
    client = await make_client(a)
    for i in range(3):
        await send(client, conversation_id, f"spam {i}")
    response = await client.post(
        messages_url(conversation_id),
        json={"body": "spam 4", "client_message_id": str(uuid.uuid4())},
    )
    assert (response.status_code, code(response.json())) == (429, "rate_limited")
    assert response.headers.get("retry-after")
    assert len(await message_rows(db, conversation_id)) == 3


async def test_a_failure_after_storing_rolls_the_whole_send_back(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, _b, conversation_id = await connected(db)
    client = await make_client(a)

    async def broken(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("notification store unavailable")

    monkeypatch.setattr(messaging_service, "notify_new_message", broken)
    with pytest.raises(RuntimeError):
        await client.post(
            messages_url(conversation_id),
            json={"body": "lost?", "client_message_id": str(uuid.uuid4())},
        )
    assert await message_rows(db, conversation_id) == []
    conversation = await db.get(Conversation, conversation_id, populate_existing=True)
    assert conversation is not None and conversation.last_message_seq == 0


# --- Notifications & privacy ----------------------------------------------------------------


async def test_message_emails_follow_the_preference(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    prefs = await db.get(UserPreferences, b.id)
    assert prefs is not None
    prefs.email_messages = False
    await db.flush()
    await send(await make_client(a), conversation_id, "No email please")
    assert await outbox(db, to_email=b.email, category="notification.new_message") == []
    assert len(await message_notifications(db, b)) == 1  # in-app still arrives


async def test_message_text_stays_out_of_logs_and_error_strings(
    db: AsyncSession, make_client: ClientFactory, caplog: pytest.LogCaptureFixture
) -> None:
    assert get_engine().sync_engine.hide_parameters is True
    a, _b, conversation_id = await connected(db)
    secret = f"secret-{uuid.uuid4()}"
    with caplog.at_level(logging.DEBUG):
        await send(await make_client(a), conversation_id, secret)
    assert caplog.records  # the access log line was captured
    assert all(
        secret not in record.getMessage() and secret not in str(record.__dict__)
        for record in caplog.records
    )


# --- Reporting and moderation -----------------------------------------------------------------


async def report_messages(
    client: httpx.AsyncClient,
    conversation_id: uuid.UUID | str,
    ids: list[str],
    *,
    expect: int = 201,
    **extra: Any,
) -> dict[str, Any]:
    """Report ``ids`` (``extra`` overrides any field, e.g. ``message_ids=None``)."""
    payload = {
        "target_type": "conversation",
        "target_id": str(conversation_id),
        "reason": "harassment",
        "details": "Started after I said no.",
        "message_ids": ids,
        "share_messages": True,
        **extra,
    }
    response = await client.post(REPORTS, json=payload)
    assert response.status_code == expect, response.text
    return response.json()


async def test_reporting_messages_snapshots_only_what_was_chosen(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db, display_name="Reported Member")
    a, b, conversation_id = await connected(db, a)
    client_a, client_b = await make_client(a), await make_client(b)
    mild = await send(client_a, conversation_id, "Hi there")
    abusive = await send(client_a, conversation_id, "Abusive text")
    own = await send(client_b, conversation_id, "Please stop")

    for extra, expected in (
        ({"share_messages": False}, "consent_required"),
        ({"message_ids": None}, "messages_required"),
        ({"message_ids": [own["id"]]}, "invalid_messages"),  # your own message
        ({"message_ids": [str(uuid.uuid4())]}, "invalid_messages"),
    ):
        body = await report_messages(
            client_b, conversation_id, [abusive["id"]], expect=400, **extra
        )
        assert code(body) == expected
    too_many = [str(uuid.uuid4()) for _ in range(21)]
    await report_messages(client_b, conversation_id, too_many, expect=422)
    _, _, elsewhere = await connected(db, a)
    other_message = await send(client_a, elsewhere, "Not in your conversation")
    body = await report_messages(client_b, conversation_id, [other_message["id"]], expect=400)
    assert code(body) == "invalid_messages"
    outsider = await make_client(await create_discoverable_user(db))
    hidden = await report_messages(outsider, conversation_id, [abusive["id"]], expect=404)
    assert "Abusive" not in str(hidden)

    receipt = await report_messages(client_b, conversation_id, [abusive["id"]])
    assert set(receipt) == {"id", "created_at"}
    row = await db.get(Report, uuid.UUID(receipt["id"]), populate_existing=True)
    assert row is not None
    assert (row.target_type, row.target_id, row.target_user_id) == (
        ReportTargetType.CONVERSATION,
        conversation_id,
        a.id,
    )
    assert [m["body"] for m in row.evidence["messages"]] == ["Abusive text"]
    assert row.evidence["reported_member"] == {"display_name": "Reported Member"}
    assert mild["id"] not in str(row.evidence) and "Please stop" not in str(row.evidence)
    duplicate = await report_messages(client_b, conversation_id, [mild["id"]], expect=409)
    assert code(duplicate) == "report_already_open"
    # The reporter gets a neutral receipt; the reported member hears nothing about it.
    reported_types = (
        (await db.execute(select(Notification.type).where(Notification.user_id == a.id)))
        .scalars()
        .all()
    )
    assert set(reported_types) == {NotificationType.NEW_MESSAGE}

    # After a block the history (and so the evidence) stays: either side can still report.
    assert (await client_b.post(f"{API}/blocks", json={"user_id": str(a.id)})).status_code == 201
    assert len(await message_rows(db, conversation_id)) == 3  # blocking deleted nothing
    await report_messages(client_a, conversation_id, [own["id"]], reason="spam")


async def test_moderators_see_message_reports_but_only_admins_read_the_text(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    abusive = await send(await make_client(a), conversation_id, "Unique abusive words")
    receipt = await report_messages(await make_client(b), conversation_id, [abusive["id"]])
    report_url = f"{ADMIN}/reports/{receipt['id']}"
    moderator = await create_user(db, role=UserRole.MODERATOR)
    admin = await create_user(db, role=UserRole.ADMIN)
    mod_client, admin_client = await make_client(moderator), await make_client(admin)

    queue = await get(mod_client, f"{ADMIN}/reports")
    assert [r["id"] for r in queue["items"]] == [receipt["id"]]
    assert queue["items"][0]["target_type"] == "conversation"
    for client in (mod_client, admin_client):
        response = await client.get(report_url)
        assert response.status_code == 200
        detail = response.json()
        assert detail["evidence"]["kind"] == "messages" and detail["evidence"]["message_count"] == 1
        assert "Unique abusive words" not in response.text
        assert detail["target_user"]["id"] == str(a.id)

    refused = await mod_client.post(f"{report_url}/evidence", json={"reason": "Checking it"})
    assert refused.status_code == 403
    assert (await admin_client.post(f"{report_url}/evidence", json={})).status_code == 422
    opened = await admin_client.post(
        f"{report_url}/evidence", json={"reason": "Reviewing the harassment claim"}
    )
    assert opened.status_code == 200, opened.text
    evidence = opened.json()
    assert [m["body"] for m in evidence["messages"]] == ["Unique abusive words"]
    assert evidence["conversation_id"] == str(conversation_id)
    audit = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.action == "report.message_evidence_viewed", AuditLog.actor_id == admin.id
            )
        )
    ).scalar_one()
    assert audit.details == {"reason": "Reviewing the harassment claim", "message_count": 1}
    assert str(audit.target_id) == receipt["id"]

    # Staff can't open the conversation itself, only the reported messages.
    assert (await admin_client.get(f"{CONVERSATIONS}/{conversation_id}")).status_code == 404
    account_report = await (await make_client(b)).post(
        REPORTS, json={"target_type": "user", "target_id": str(a.id), "reason": "spam"}
    )
    no_messages = await admin_client.post(
        f"{ADMIN}/reports/{account_report.json()['id']}/evidence", json={"reason": "Looking"}
    )
    assert (no_messages.status_code, code(no_messages.json())) == (400, "no_message_evidence")

    # The decision goes through the existing workflow and is recorded.
    decided = await mod_client.post(
        f"{report_url}/decision", json={"decision": "warn", "reason": "Harassing messages."}
    )
    assert decided.json() == {"status": "resolved"}
    actions = (
        (
            await db.execute(
                select(ModerationAction.action).where(
                    ModerationAction.report_id == uuid.UUID(receipt["id"])
                )
            )
        )
        .scalars()
        .all()
    )
    assert {str(action) for action in actions} == {"warn_user", "resolve_report"}


# --- Account deletion ---------------------------------------------------------------------------


async def test_deleting_an_account_keeps_the_other_members_history(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a, b, conversation_id = await connected(db)
    client_a, client_b = await make_client(a), await make_client(b)
    await send(client_a, conversation_id, "From the leaver")
    await send(client_b, conversation_id, "From the stayer")
    deleted = await client_a.post(f"{API}/users/me/delete", json={"password": DEFAULT_PASSWORD})
    assert deleted.status_code in (200, 202, 204), deleted.text

    detail = await get(client_b, f"{CONVERSATIONS}/{conversation_id}")
    assert detail["other_user"]["masked"] and detail["other_user"]["display_name"] == MASKED_NAME
    assert (detail["can_send"], detail["cannot_send_reason"]) == (False, "unavailable")
    history = (await get(client_b, messages_url(conversation_id)))["items"]
    assert [(m["body"], m["sender_id"], m["is_mine"]) for m in history] == [
        ("From the leaver", None, False),
        ("From the stayer", str(b.id), True),
    ]
    assert code(await send(client_b, conversation_id, "hello?", expect=409)) == "unavailable"
    assert (await get(client_b, f"{CONVERSATIONS}/unread-count"))["unread_messages"] == 0


# --- Database connection recovery -----------------------------------------------------------


async def test_the_app_engine_replaces_a_connection_the_database_dropped(
    engine: AsyncEngine,
) -> None:
    """A pooled connection that PostgreSQL closed (restart, failover, idle timeout) is detected
    on checkout (``pool_pre_ping``) and replaced, so the next request works instead of failing."""
    app_engine = get_engine()  # the application's engine (here: the test database)
    await app_engine.dispose()
    try:
        async with app_engine.connect() as conn:
            dropped = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
        # The connection is back in the pool; the database now kills it.
        async with engine.connect() as admin:
            assert (
                await admin.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": dropped})
            ).scalar_one()
            for _ in range(50):
                gone = not (
                    await admin.execute(
                        text("SELECT count(*) FROM pg_stat_activity WHERE pid = :pid"),
                        {"pid": dropped},
                    )
                ).scalar_one()
                if gone:
                    break
                await asyncio.sleep(0.1)
            assert gone
        async with app_engine.connect() as conn:
            replacement = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
        assert replacement != dropped
    finally:
        await app_engine.dispose()


# --- Real concurrency (separate transactions on the test database) --------------------------


@pytest.fixture
async def committed_connected_pair(
    engine: AsyncEngine,
) -> AsyncIterator[tuple[uuid.UUID, uuid.UUID]]:
    """Two committed, connected members (no conversation yet); removed afterwards."""
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        a = await create_discoverable_user(setup)
        b = await create_discoverable_user(setup)
        low, high = ordered_pair(a.id, b.id)
        setup.add(Connection(user_a_id=low, user_b_id=high))
        await setup.commit()
    try:
        yield a.id, b.id
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(
                delete(Conversation).where(Conversation.direct_key == direct_key(a.id, b.id))
            )
            await cleanup.execute(delete(User).where(User.id.in_([a.id, b.id])))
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


async def _no_op(*_args: Any, **_kwargs: Any) -> None:
    return None


@pytest.fixture
def unthrottled(monkeypatch: pytest.MonkeyPatch) -> None:
    # The rate-limit session is bound to the per-test connection, which concurrent
    # transactions can't share; limits are covered by test_sending_is_rate_limited.
    monkeypatch.setattr(rate_limit, "check", _no_op)


async def test_concurrent_opens_from_both_members_create_one_conversation(
    engine: AsyncEngine,
    committed_connected_pair: tuple[uuid.UUID, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
    unthrottled: None,
) -> None:
    a, b = committed_connected_pair
    barrier = asyncio.Barrier(2)
    ensure = messaging_service.ensure_direct_conversation

    async def wait_then_ensure(*args: Any) -> uuid.UUID:
        await barrier.wait()  # both passed the checks before either inserts
        return await ensure(*args)

    monkeypatch.setattr(messaging_service, "ensure_direct_conversation", wait_then_ensure)
    monkeypatch.setattr(messaging_service, "lock_pair", _no_op)  # backstop: ON CONFLICT

    def open_with(other: uuid.UUID) -> Callable[[AsyncSession, User], Awaitable[Any]]:
        async def work(session: AsyncSession, user: User) -> str:
            return str((await messaging_service.open_conversation(session, user, other)).id)

        return work

    ids = await asyncio.wait_for(
        asyncio.gather(_as(engine, a, open_with(b)), _as(engine, b, open_with(a))), timeout=20
    )
    assert ids[0] == ids[1]
    async with AsyncSession(engine) as check:
        rows = (
            await check.execute(
                select(func.count()).where(Conversation.direct_key == direct_key(a, b))
            )
        ).scalar_one()
        assert rows == 1


async def test_concurrent_duplicate_sends_store_one_message(
    engine: AsyncEngine,
    committed_connected_pair: tuple[uuid.UUID, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
    unthrottled: None,
) -> None:
    a, b = committed_connected_pair
    async with AsyncSession(engine) as setup:
        conversation_id = await ensure_direct_conversation(setup, a, b)
        await setup.commit()
    barrier = asyncio.Barrier(2)
    partners = messaging_service._partners

    async def check_then_wait(*args: Any) -> Any:
        result = await partners(*args)
        await barrier.wait()  # both double-click requests passed every check
        return result

    monkeypatch.setattr(messaging_service, "_partners", check_then_wait)
    monkeypatch.setattr(messaging_service, "lock_pair", _no_op)  # backstop: unique client id
    data = MessageCreate(body="Double click", client_message_id=uuid.uuid4())

    async def work(session: AsyncSession, user: User) -> tuple[str, bool]:
        message, created = await messaging_service.send_message(
            session, user, conversation_id, data
        )
        return str(message.id), created

    outcomes = await asyncio.wait_for(
        asyncio.gather(_as(engine, a, work), _as(engine, a, work)), timeout=20
    )
    assert outcomes[0][0] == outcomes[1][0]
    assert sorted(created for _, created in outcomes) == [False, True]
    async with AsyncSession(engine) as check:
        rows = (
            (
                await check.execute(
                    select(Message.seq).where(Message.conversation_id == conversation_id)
                )
            )
            .scalars()
            .all()
        )
        assert rows == [1]
        notifications = (
            (
                await check.execute(
                    select(Notification.data).where(
                        Notification.user_id == b, Notification.type == NotificationType.NEW_MESSAGE
                    )
                )
            )
            .scalars()
            .all()
        )
        assert notifications == [{"count": 1}]


async def test_simultaneous_sends_get_unique_consecutive_seqs(
    engine: AsyncEngine, committed_connected_pair: tuple[uuid.UUID, uuid.UUID], unthrottled: None
) -> None:
    a, b = committed_connected_pair
    async with AsyncSession(engine) as setup:
        conversation_id = await ensure_direct_conversation(setup, a, b)
        await setup.commit()

    def sender(body: str) -> Callable[[AsyncSession, User], Awaitable[Any]]:
        data = MessageCreate(body=body, client_message_id=uuid.uuid4())
        return lambda session, user: messaging_service.send_message(
            session, user, conversation_id, data
        )

    await asyncio.wait_for(
        # 8 at once: the pool has 10 connections and the test harness holds one.
        asyncio.gather(*(_as(engine, a if i % 2 else b, sender(f"m{i}")) for i in range(8))),
        timeout=30,
    )
    async with AsyncSession(engine) as check:
        seqs = (
            (
                await check.execute(
                    select(Message.seq)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.seq)
                )
            )
            .scalars()
            .all()
        )
        last = (
            await check.execute(
                select(Conversation.last_message_seq).where(Conversation.id == conversation_id)
            )
        ).scalar_one()
    assert list(seqs) == list(range(1, 9)) and last == 8


async def test_a_removal_waits_for_an_in_flight_send(
    engine: AsyncEngine, committed_connected_pair: tuple[uuid.UUID, uuid.UUID], unthrottled: None
) -> None:
    """The send holds the connection row (KEY SHARE) until it commits, so the connection
    can't disappear between the eligibility check and the insert."""
    a, b = committed_connected_pair
    async with AsyncSession(engine) as setup:
        conversation_id = await ensure_direct_conversation(setup, a, b)
        connection_id = (
            await setup.execute(select(Connection.id).where(Connection.user_a_id.in_([a, b])))
        ).scalar_one()
        await setup.commit()

    async with AsyncSession(engine, expire_on_commit=False) as sending:
        user = await sending.get(User, a)
        assert user is not None
        await messaging_service.send_message(
            sending,
            user,
            conversation_id,
            MessageCreate(body="In flight", client_message_id=uuid.uuid4()),
        )
        async with AsyncSession(engine) as removing:
            await removing.execute(text("SET LOCAL lock_timeout = '300ms'"))
            with pytest.raises(DBAPIError, match="lock"):
                await connection_service.remove_connection(removing, b, connection_id)
            await removing.rollback()
        await sending.commit()

    async with AsyncSession(engine) as removing:  # after the send commits, removal proceeds
        await connection_service.remove_connection(removing, b, connection_id)
        await removing.commit()
    async with AsyncSession(engine, expire_on_commit=False) as late:
        user = await late.get(User, a)
        assert user is not None
        with pytest.raises(AppError) as refused:
            await messaging_service.send_message(
                late,
                user,
                conversation_id,
                MessageCreate(body="Too late", client_message_id=uuid.uuid4()),
            )
        assert refused.value.code == "not_connected"
