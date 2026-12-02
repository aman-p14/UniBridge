"""Connection requests and connections: lifecycle, authorization, privacy, notifications,
duplicates (both directions, including real concurrent transactions) and removal."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core import rate_limit
from app.core.config import get_settings
from app.core.enums import (
    ConnectionReason,
    ConnectionRequestStatus,
    MembershipRelationship,
    NotificationType,
    ProfileVisibility,
)
from app.core.exceptions import AppError
from app.models.networking import (
    Connection,
    ConnectionRequest,
    Conversation,
    ConversationParticipant,
)
from app.models.notification import Notification
from app.models.user import User
from app.schemas.connections import ConnectionRequestCreate, RequestAction
from app.services import connections as connection_service
from app.services.visibility import ordered_pair
from tests.conftest import ClientFactory
from tests.factories import (
    create_discoverable_user,
    create_membership,
    create_university,
    set_status,
)
from tests.helpers_auth import outbox
from tests.helpers_profiles import API, block, connect, make_member

REQUESTS = f"{API}/connections/requests"
CONNECTIONS = f"{API}/connections"


async def send(
    client: httpx.AsyncClient, recipient: User | uuid.UUID, expect: int = 201, **body: Any
) -> dict[str, Any]:
    recipient_id = recipient if isinstance(recipient, uuid.UUID) else recipient.id
    payload = {"recipient_id": str(recipient_id), "reason": "study_partner", **body}
    response = await client.post(REQUESTS, json=payload)
    assert response.status_code == expect, response.text
    return response.json()


async def act(
    client: httpx.AsyncClient, request_id: str, action: str, expect: int = 200
) -> dict[str, Any]:
    response = await client.patch(f"{REQUESTS}/{request_id}", json={"action": action})
    assert response.status_code == expect, response.text
    return response.json()


def code(body: dict[str, Any]) -> str:
    return str(body["error"]["code"])


async def listing(client: httpx.AsyncClient, url: str, **params: Any) -> dict[str, Any]:
    response = await client.get(url, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def notifications(db: AsyncSession, user: User) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def request_row(db: AsyncSession, request_id: str) -> ConnectionRequest:
    stmt = (
        select(ConnectionRequest)
        .where(ConnectionRequest.id == uuid.UUID(request_id))
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one()


async def connection_count(db: AsyncSession, a: User, b: User) -> int:
    low, high = ordered_pair(a.id, b.id)
    stmt = select(func.count()).where(Connection.user_a_id == low, Connection.user_b_id == high)
    return int((await db.execute(stmt)).scalar_one())


# --- Access ---------------------------------------------------------------------------------


async def test_every_endpoint_requires_sign_in(make_client: ClientFactory) -> None:
    anonymous = await make_client()
    some_id = uuid.uuid4()
    calls = [
        anonymous.post(REQUESTS, json={"recipient_id": str(some_id), "reason": "networking"}),
        anonymous.get(REQUESTS, params={"direction": "incoming"}),
        anonymous.patch(f"{REQUESTS}/{some_id}", json={"action": "accept"}),
        anonymous.get(CONNECTIONS),
        anonymous.get(f"{CONNECTIONS}/status/{some_id}"),
        anonymous.delete(f"{CONNECTIONS}/{some_id}"),
    ]
    for response in await asyncio.gather(*calls):
        assert response.status_code == 401
        assert code(response.json()) == "not_authenticated"


async def test_expired_or_unknown_session_is_401(make_client: ClientFactory) -> None:
    client = await make_client()
    client.cookies.set(get_settings().session_cookie_name, "not-a-real-session-token")
    response = await client.get(CONNECTIONS)
    assert response.status_code == 401
    assert code(response.json()) == "not_authenticated"


async def test_unverified_member_must_verify_to_connect(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    unverified = await create_discoverable_user(db, verified=False)
    target = await create_discoverable_user(db)
    client = await make_client(unverified)
    assert code(await send(client, target, expect=403)) == "email_not_verified"
    response = await client.get(REQUESTS, params={"direction": "incoming"})
    assert response.status_code == 403
    assert (await client.get(CONNECTIONS)).status_code == 403


async def test_writes_need_the_csrf_token(db: AsyncSession, make_client: ClientFactory) -> None:
    sender = await create_discoverable_user(db)
    target = await create_discoverable_user(db)
    client = await make_client(sender)
    del client.headers["X-CSRF-Token"]
    assert code(await send(client, target, expect=403)) == "csrf_failed"


async def test_invalid_ids_and_bodies(db: AsyncSession, make_client: ClientFactory) -> None:
    sender = await create_discoverable_user(db)
    target = await create_discoverable_user(db)
    client = await make_client(sender)
    assert (
        await client.patch(f"{REQUESTS}/not-a-uuid", json={"action": "accept"})
    ).status_code in (
        404,
        405,
    )
    assert (await client.delete(f"{CONNECTIONS}/not-a-uuid")).status_code in (404, 405)
    response = await client.post(REQUESTS, json={"recipient_id": "nope", "reason": "networking"})
    assert response.status_code == 422
    response = await client.post(
        REQUESTS, json={"recipient_id": str(target.id), "reason": "world_domination"}
    )
    assert response.status_code == 422
    assert code(await send(client, target, expect=422, message="x" * 501)) == "validation_error"
    response = await client.patch(f"{REQUESTS}/{uuid.uuid4()}", json={"action": "approve"})
    assert response.status_code == 422
    # A well-formed id that doesn't exist.
    assert code(await act(client, str(uuid.uuid4()), "accept", expect=404)) == "not_found"
    response = await client.delete(f"{CONNECTIONS}/{uuid.uuid4()}")
    assert response.status_code == 404


# --- Sending --------------------------------------------------------------------------------


async def test_send_request_persists_notifies_and_lists(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    sender = await make_member(db, university, display_name="Avery Sender")
    recipient = await make_member(db, university, display_name="Riley Recipient")
    as_sender = await make_client(sender)

    body = await send(
        as_sender,
        recipient,
        reason="future_classmate",
        message="  Hi Riley!\nSee you in class.  ",
        university_id=str(university.id),
    )
    assert body["direction"] == "outgoing"
    assert body["status"] == "pending"
    assert body["reason"] == "future_classmate"
    assert body["message"] == "Hi Riley!\nSee you in class."
    assert body["user"]["id"] == str(recipient.id)
    assert body["university"]["id"] == str(university.id)
    assert body["connection_id"] is None

    row = await request_row(db, body["id"])
    assert (row.sender_id, row.recipient_id, row.status) == (
        sender.id,
        recipient.id,
        ConnectionRequestStatus.PENDING,
    )

    # The recipient is notified in-app (linking to their received requests) and by email.
    [note] = await notifications(db, recipient)
    assert note.type is NotificationType.CONNECTION_REQUEST_RECEIVED
    assert (note.actor_id, note.entity_id) == (sender.id, row.id)
    as_recipient = await make_client(recipient)
    feed = (await listing(as_recipient, f"{API}/notifications"))["items"]
    assert feed[0]["title"] == "Avery Sender sent you a connection request"
    assert feed[0]["link"] == "/connections?tab=received"
    [email] = await outbox(
        db, to_email=recipient.email, category="notification.connection_request_received"
    )
    assert "Avery Sender" in email.subject
    assert "http://localhost:3000/connections?tab=received" in email.text

    incoming = await listing(as_recipient, REQUESTS, direction="incoming")
    assert incoming["total"] == 1
    assert incoming["items"][0]["id"] == body["id"]
    assert incoming["items"][0]["direction"] == "incoming"
    assert incoming["items"][0]["user"]["display_name"] == "Avery Sender"
    assert (await listing(as_recipient, REQUESTS, direction="outgoing"))["total"] == 0
    outgoing = await listing(as_sender, REQUESTS, direction="outgoing")
    assert [r["id"] for r in outgoing["items"]] == [body["id"]]

    # Both sides see the pending state everywhere it's shown.
    state = await listing(as_sender, f"{CONNECTIONS}/status/{recipient.id}")
    assert state["connection_status"] == "pending_outgoing"
    assert state["pending_request_id"] == body["id"]
    assert state["cannot_request_reason"] == "request_pending"
    state = await listing(as_recipient, f"{CONNECTIONS}/status/{sender.id}")
    assert state["connection_status"] == "pending_incoming"
    assert state["request_direction"] == "incoming"
    profile = await listing(as_recipient, f"{API}/profiles/{sender.id}")
    assert profile["viewer_context"]["pending_request_id"] == body["id"]


async def test_cannot_request_yourself(db: AsyncSession, make_client: ClientFactory) -> None:
    me = await create_discoverable_user(db)
    client = await make_client(me)
    assert code(await send(client, me, expect=400)) == "cannot_request_self"
    state = await listing(client, f"{CONNECTIONS}/status/{me.id}")
    assert (state["can_request"], state["cannot_request_reason"]) == (False, "self")


async def test_duplicate_and_reverse_requests_are_rejected(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    as_a, as_b = await make_client(a), await make_client(b)
    first = await send(as_a, b)
    assert code(await send(as_a, b, expect=409)) == "request_pending"
    reverse = await send(as_b, a, expect=409)
    assert code(reverse) == "reverse_request_pending"
    assert reverse["error"]["details"] == {"request_id": first["id"]}
    count = (
        await db.execute(
            select(func.count()).where(
                or_(ConnectionRequest.sender_id == a.id, ConnectionRequest.sender_id == b.id)
            )
        )
    ).scalar_one()
    assert count == 1
    assert len(await notifications(db, b)) == 1
    assert await notifications(db, a) == []


async def test_requests_to_members_you_cannot_see_look_missing(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    private = await create_discoverable_user(
        db, preferences={"profile_visibility": ProfileVisibility.CONNECTIONS}
    )
    blocker = await create_discoverable_user(db)
    await block(db, blocker, sender)
    blocked = await create_discoverable_user(db)
    await block(db, sender, blocked)
    client = await make_client(sender)
    for target in (private.id, blocker.id, blocked.id, uuid.uuid4()):
        body = await send(client, target, expect=404)
        assert code(body) == "not_found"
        assert body["error"]["message"] == "We couldn't find that profile."
        state = await listing(client, f"{CONNECTIONS}/status/{target}")
        assert state["connection_status"] == "none"
        assert state["cannot_request_reason"] == "unavailable"
    assert (await db.execute(select(func.count()).select_from(ConnectionRequest))).scalar() == 0


async def test_preferences_and_questions_are_respected(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    university = await create_university(db)
    paused = await create_discoverable_user(db, preferences={"accepts_connection_requests": False})
    student = await make_member(
        db, university, verified=True, preferences={"accepts_prospective_questions": False}
    )
    prospective = await create_discoverable_user(db)
    await create_membership(
        db, prospective, university, relationship=MembershipRelationship.PROSPECTIVE
    )
    client = await make_client(prospective)
    assert code(await send(client, paused, expect=409)) == "not_accepting_requests"
    body = await send(client, student, expect=400, reason="ask_question", question="How is it?")
    assert code(body) == "questions_not_accepted"
    body = await send(client, student, expect=400, question="Sneaky question?")
    assert code(body) == "questions_not_accepted"
    assert code(await send(client, student, expect=400, university_id=str(uuid.uuid4()))) == (
        "invalid_university"
    )
    # Any other reason, without a question, is fine.
    await send(client, student, reason="future_classmate", message="Hello!")


async def test_send_is_rate_limited(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(
        rate_limit.LIMITS, "connection_request_user", rate_limit.RateLimit(1, 86_400)
    )
    sender = await create_discoverable_user(db)
    first, second = await create_discoverable_user(db), await create_discoverable_user(db)
    client = await make_client(sender)
    await send(client, first)
    response = await client.post(
        REQUESTS, json={"recipient_id": str(second.id), "reason": "networking"}
    )
    assert response.status_code == 429
    assert code(response.json()) == "rate_limited"


# --- Accepting ------------------------------------------------------------------------------


async def test_accept_connects_both_members(db: AsyncSession, make_client: ClientFactory) -> None:
    sender = await create_discoverable_user(db, display_name="Avery Sender")
    recipient = await create_discoverable_user(db, display_name="Riley Recipient")
    as_sender, as_recipient = await make_client(sender), await make_client(recipient)
    request = await send(as_sender, recipient)

    accepted = await act(as_recipient, request["id"], "accept")
    assert accepted["status"] == "accepted"
    assert accepted["responded_at"] is not None
    assert accepted["direction"] == "incoming"
    assert accepted["connection_id"] is not None
    assert await connection_count(db, sender, recipient) == 1
    row = await request_row(db, request["id"])
    assert row.status is ConnectionRequestStatus.ACCEPTED

    # One direct conversation with both participants (used by messaging later).
    low, high = ordered_pair(sender.id, recipient.id)
    conversation_id = (
        await db.execute(select(Conversation.id).where(Conversation.direct_key == f"{low}:{high}"))
    ).scalar_one()
    participants = (
        await db.execute(
            select(ConversationParticipant.user_id).where(
                ConversationParticipant.conversation_id == conversation_id
            )
        )
    ).scalars()
    assert set(participants) == {sender.id, recipient.id}

    # Both members list the connection and see "connected".
    for client, other in ((as_sender, recipient), (as_recipient, sender)):
        page = await listing(client, CONNECTIONS)
        assert page["total"] == 1
        item = page["items"][0]
        assert item["id"] == accepted["connection_id"]
        assert item["user"]["id"] == str(other.id)
        assert item["conversation_id"] == str(conversation_id)
        state = await listing(client, f"{CONNECTIONS}/status/{other.id}")
        assert state["connection_status"] == "connected"
        assert state["connection_id"] == accepted["connection_id"]
        profile = await listing(client, f"{API}/profiles/{other.id}")
        assert profile["viewer_context"]["connection_status"] == "connected"
    assert (await listing(as_recipient, REQUESTS, direction="incoming"))["total"] == 0
    history = await listing(as_sender, REQUESTS, direction="outgoing", status="accepted")
    assert history["items"][0]["connection_id"] == accepted["connection_id"]

    # The sender is told; the recipient's request notification is marked read.
    [received] = await notifications(db, recipient)
    assert received.read_at is not None
    [accepted_note] = await notifications(db, sender)
    assert accepted_note.type is NotificationType.CONNECTION_REQUEST_ACCEPTED
    feed = (await listing(as_sender, f"{API}/notifications"))["items"]
    assert feed[0]["title"] == "Riley Recipient accepted your connection request"
    assert feed[0]["link"] == f"/students/{recipient.id}"
    [email] = await outbox(
        db, to_email=sender.email, category="notification.connection_request_accepted"
    )
    assert "Riley Recipient" in email.subject
    assert "http://localhost:3000/connections" in email.text

    # Already connected: no new requests either way.
    assert code(await send(as_sender, recipient, expect=409)) == "already_connected"
    assert code(await send(as_recipient, sender, expect=409)) == "already_connected"


async def test_only_the_recipient_accepts_or_declines(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    recipient = await create_discoverable_user(db)
    stranger = await create_discoverable_user(db)
    as_sender = await make_client(sender)
    request = await send(as_sender, recipient)
    for action in ("accept", "decline"):
        assert code(await act(as_sender, request["id"], action, expect=403)) == "forbidden"
    as_stranger = await make_client(stranger)
    for action in ("accept", "decline", "cancel"):
        assert code(await act(as_stranger, request["id"], action, expect=404)) == "not_found"
    assert (await request_row(db, request["id"])).status is ConnectionRequestStatus.PENDING
    assert await connection_count(db, sender, recipient) == 0


async def test_answered_requests_cannot_change_again(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    recipient = await create_discoverable_user(db)
    as_sender, as_recipient = await make_client(sender), await make_client(recipient)
    request = await send(as_sender, recipient)
    await act(as_recipient, request["id"], "accept")
    for client, action in (
        (as_recipient, "accept"),
        (as_recipient, "decline"),
        (as_sender, "cancel"),
    ):
        assert code(await act(client, request["id"], action, expect=409)) == "request_not_pending"
    assert await connection_count(db, sender, recipient) == 1
    assert len(await notifications(db, sender)) == 1  # no second "accepted" notification


async def test_accepting_needs_a_verified_email(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    recipient = await create_discoverable_user(db)
    request = await send(await make_client(sender), recipient)
    recipient.email_verified_at = None
    await db.flush()
    as_recipient = await make_client(recipient)
    assert code(await act(as_recipient, request["id"], "accept", expect=403)) == (
        "email_not_verified"
    )
    await act(as_recipient, request["id"], "decline")  # declining is always possible


async def test_blocked_sender_cannot_be_accepted_and_disappears(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    recipient = await create_discoverable_user(db)
    request = await send(await make_client(sender), recipient)
    await block(db, sender, recipient)
    as_recipient = await make_client(recipient)
    assert (await listing(as_recipient, REQUESTS, direction="incoming"))["total"] == 0
    assert code(await act(as_recipient, request["id"], "accept", expect=404)) == "not_found"
    assert await connection_count(db, sender, recipient) == 0


# --- Declining and canceling ----------------------------------------------------------------


async def test_decline_is_silent_and_starts_a_cooldown(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    recipient = await create_discoverable_user(db)
    as_sender, as_recipient = await make_client(sender), await make_client(recipient)
    request = await send(as_sender, recipient)
    declined = await act(as_recipient, request["id"], "decline")
    assert declined["status"] == "declined"
    assert declined["responded_at"] is not None
    assert await connection_count(db, sender, recipient) == 0
    assert await notifications(db, sender) == []  # declines are never announced
    [received] = await notifications(db, recipient)
    assert received.read_at is not None
    assert (await listing(as_recipient, REQUESTS, direction="incoming"))["total"] == 0
    assert (await listing(as_sender, REQUESTS, direction="outgoing"))["total"] == 0

    assert code(await send(as_sender, recipient, expect=409)) == "cooldown"
    state = await listing(as_sender, f"{CONNECTIONS}/status/{recipient.id}")
    assert (state["connection_status"], state["cannot_request_reason"]) == ("none", "cooldown")
    # The member who declined can still reach out themselves.
    await send(as_recipient, sender)


async def test_repeated_requests_never_stack_notifications(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    recipient = await create_discoverable_user(db)
    as_sender, as_recipient = await make_client(sender), await make_client(recipient)
    first = await send(as_sender, recipient)
    await act(as_recipient, first["id"], "decline")
    # 31 days later the cool-down is over and the sender asks again.
    await db.execute(
        update(ConnectionRequest)
        .where(ConnectionRequest.id == uuid.UUID(first["id"]))
        .values(responded_at=datetime.now(UTC) - timedelta(days=31))
    )
    second = await send(as_sender, recipient)
    [note] = await notifications(db, recipient)
    assert note.entity_id == uuid.UUID(second["id"])
    assert note.read_at is None
    dedupe_keys = {
        e.dedupe_key
        for e in await outbox(
            db, to_email=recipient.email, category="notification.connection_request_received"
        )
    }
    assert dedupe_keys == {
        f"connection_request:{first['id']}",
        f"connection_request:{second['id']}",
    }


async def test_cancel_withdraws_the_request_and_its_notification(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    recipient = await create_discoverable_user(db)
    as_sender, as_recipient = await make_client(sender), await make_client(recipient)
    request = await send(as_sender, recipient)
    assert code(await act(as_recipient, request["id"], "cancel", expect=403)) == "forbidden"

    canceled = await act(as_sender, request["id"], "cancel")
    assert canceled["status"] == "canceled"
    assert await notifications(db, recipient) == []
    assert (await listing(as_recipient, REQUESTS, direction="incoming"))["total"] == 0
    assert (await listing(as_sender, REQUESTS, direction="outgoing"))["total"] == 0
    history = await listing(as_sender, REQUESTS, direction="outgoing", status="canceled")
    assert [r["id"] for r in history["items"]] == [request["id"]]
    assert code(await act(as_recipient, request["id"], "accept", expect=409)) == (
        "request_not_pending"
    )
    assert code(await send(as_sender, recipient, expect=409)) == "cooldown"


# --- Removing -------------------------------------------------------------------------------


async def test_either_member_can_remove_and_history_is_kept(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    sender = await create_discoverable_user(db)
    recipient = await create_discoverable_user(db)
    stranger = await create_discoverable_user(db)
    as_sender, as_recipient = await make_client(sender), await make_client(recipient)
    request = await send(as_sender, recipient)
    connection_id = (await act(as_recipient, request["id"], "accept"))["connection_id"]

    as_stranger = await make_client(stranger)
    assert (await as_stranger.delete(f"{CONNECTIONS}/{connection_id}")).status_code == 404
    response = await as_recipient.delete(f"{CONNECTIONS}/{connection_id}")
    assert response.status_code == 204
    assert await connection_count(db, sender, recipient) == 0
    row = await request_row(db, request["id"])
    assert row.status is ConnectionRequestStatus.REMOVED
    assert row.removed_by_id == recipient.id
    assert row.removed_at is not None
    assert (await as_sender.delete(f"{CONNECTIONS}/{connection_id}")).status_code == 404

    for client in (as_sender, as_recipient):
        assert (await listing(client, CONNECTIONS))["total"] == 0
    profile = await listing(as_sender, f"{API}/profiles/{recipient.id}")
    assert profile["viewer_context"]["connection_status"] == "none"
    # The removed member isn't notified (only the earlier "accepted" notification exists).
    assert [n.type for n in await notifications(db, sender)] == [
        NotificationType.CONNECTION_REQUEST_ACCEPTED
    ]

    # The removed member waits; the member who removed them can reconnect any time.
    assert code(await send(as_sender, recipient, expect=409)) == "cooldown"
    again = await send(as_recipient, sender)
    new_connection = (await act(as_sender, again["id"], "accept"))["connection_id"]
    assert new_connection != connection_id
    assert await connection_count(db, sender, recipient) == 1


async def test_reconnecting_keeps_one_notification_of_each_kind(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    as_a, as_b = await make_client(a), await make_client(b)
    for _ in range(2):  # connect, A removes, A asks again (the remover has no cool-down)
        request = await send(as_a, b)
        connection_id = (await act(as_b, request["id"], "accept"))["connection_id"]
        if _ == 0:
            assert (await as_a.delete(f"{CONNECTIONS}/{connection_id}")).status_code == 204
    assert [n.type for n in await notifications(db, a)] == [
        NotificationType.CONNECTION_REQUEST_ACCEPTED
    ]
    [received] = await notifications(db, b)
    assert received.entity_id == uuid.UUID(request["id"])
    assert await connection_count(db, a, b) == 1


async def test_removal_without_an_originating_request(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    connection = await connect(db, a, b)
    client = await make_client(a)
    assert (await client.delete(f"{CONNECTIONS}/{connection.id}")).status_code == 204
    assert await connection_count(db, a, b) == 0


async def test_database_rejects_inconsistent_removal_rows(db: AsyncSession) -> None:
    from sqlalchemy.exc import IntegrityError

    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    stranger = await create_discoverable_user(db)
    for values in (
        {"status": ConnectionRequestStatus.REMOVED},  # no removed_at
        {"status": ConnectionRequestStatus.ACCEPTED, "removed_at": datetime.now(UTC)},
        {
            "status": ConnectionRequestStatus.REMOVED,
            "removed_at": datetime.now(UTC),
            "removed_by_id": stranger.id,
        },
    ):
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                db.add(
                    ConnectionRequest(
                        sender_id=a.id,
                        recipient_id=b.id,
                        reason=ConnectionReason.NETWORKING,
                        message="",
                        **values,
                    )
                )
                await db.flush()


# --- Lists ----------------------------------------------------------------------------------


async def test_lists_filter_and_page(db: AsyncSession, make_client: ClientFactory) -> None:
    me = await create_discoverable_user(db)
    others = [
        await create_discoverable_user(db, display_name=f"Morgan Friend {i}") for i in range(3)
    ]
    for i, other in enumerate(others):
        sent = await send(
            await make_client(other), me, reason="mentorship" if i == 0 else "networking"
        )
        await db.execute(  # one test transaction: give each row its own creation time
            update(ConnectionRequest)
            .where(ConnectionRequest.id == uuid.UUID(sent["id"]))
            .values(created_at=datetime.now(UTC) - timedelta(minutes=10 - i))
        )
    client = await make_client(me)
    page = await listing(client, REQUESTS, direction="incoming", limit=2)
    assert (page["total"], len(page["items"]), page["limit"]) == (3, 2, 2)
    assert [r["user"]["id"] for r in page["items"]] == [str(others[2].id), str(others[1].id)]
    page = await listing(client, REQUESTS, direction="incoming", reason="mentorship")
    assert [r["user"]["id"] for r in page["items"]] == [str(others[0].id)]
    response = await client.get(REQUESTS, params={"direction": "sideways"})
    assert response.status_code == 422
    assert (await client.get(REQUESTS)).status_code == 422  # direction is required

    for item in (await listing(client, REQUESTS, direction="incoming"))["items"]:
        await act(client, item["id"], "accept")
    page = await listing(client, CONNECTIONS, q="friend 1")
    assert [c["user"]["id"] for c in page["items"]] == [str(others[1].id)]
    assert (await listing(client, CONNECTIONS, q="%"))["total"] == 0  # wildcards are literal
    assert (await listing(client, CONNECTIONS, limit=1))["total"] == 3


async def test_lists_hide_blocked_and_suspended_members(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from app.core.enums import UserStatus

    me = await create_discoverable_user(db)
    blocked = await create_discoverable_user(db)
    suspended = await create_discoverable_user(db)
    fine = await create_discoverable_user(db)
    for other in (blocked, suspended, fine):
        await connect(db, me, other)
    await block(db, me, blocked)
    await set_status(db, suspended, UserStatus.SUSPENDED)
    await db.flush()
    page = await listing(await make_client(me), CONNECTIONS)
    assert [c["user"]["id"] for c in page["items"]] == [str(fine.id)]


async def test_search_cards_carry_the_connection_state(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    viewer = await create_discoverable_user(db)
    asked = await create_discoverable_user(db, display_name="Quinn Asked")
    asker = await create_discoverable_user(db, display_name="Quinn Asker")
    friend = await create_discoverable_user(db, display_name="Quinn Friend")
    as_viewer = await make_client(viewer)
    outgoing = await send(as_viewer, asked)
    incoming = await send(await make_client(asker), viewer)
    connection = await connect(db, viewer, friend)

    page = await listing(as_viewer, f"{API}/students/search", q="Quinn")
    cards = {c["user"]["id"]: c for c in page["items"]}
    assert cards[str(asked.id)]["connection_status"] == "pending_outgoing"
    assert cards[str(asked.id)]["pending_request_id"] == outgoing["id"]
    assert cards[str(asker.id)]["connection_status"] == "pending_incoming"
    assert cards[str(asker.id)]["pending_request_id"] == incoming["id"]
    assert cards[str(friend.id)]["connection_status"] == "connected"
    assert cards[str(friend.id)]["connection_id"] == str(connection.id)


# --- Real concurrency (separate transactions on the test database) --------------------------


@pytest.fixture
async def committed_pair(engine: AsyncEngine) -> AsyncIterator[tuple[uuid.UUID, uuid.UUID]]:
    """Two committed members (concurrent transactions can't see the rolled-back test
    transaction); everything they own is deleted afterwards."""
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        a = await create_discoverable_user(setup)
        b = await create_discoverable_user(setup)
        await setup.commit()
    try:
        yield a.id, b.id
    finally:
        low, high = ordered_pair(a.id, b.id)
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(
                delete(Conversation).where(Conversation.direct_key == f"{low}:{high}")
            )
            await cleanup.execute(delete(User).where(User.id.in_([a.id, b.id])))
            await cleanup.commit()


async def _in_own_transaction(
    engine: AsyncEngine, user_id: uuid.UUID, work: Callable[[AsyncSession, User], Awaitable[Any]]
) -> str:
    async with AsyncSession(engine, expire_on_commit=False) as session:
        user = await session.get(User, user_id)
        assert user is not None
        try:
            await work(session, user)
            await session.commit()
        except AppError as exc:
            await session.rollback()
            return exc.code
        return "ok"


async def _no_lock(*_args: Any) -> None:
    return None


async def test_concurrent_requests_in_both_directions_create_one(
    engine: AsyncEngine,
    committed_pair: tuple[uuid.UUID, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, b = committed_pair
    barrier = asyncio.Barrier(2)
    evaluate = connection_service.evaluate_request

    async def evaluate_then_wait(*args: Any, **kwargs: Any) -> Any:
        result = await evaluate(*args, **kwargs)
        await barrier.wait()  # both transactions passed the checks before either inserts
        return result

    monkeypatch.setattr(connection_service, "evaluate_request", evaluate_then_wait)
    # Without the pair lock (which would serialize these before the checks), so this proves
    # the database backstop: the pending-pair unique index.
    monkeypatch.setattr(connection_service, "lock_pair", _no_lock)
    races_lost: list[str] = []
    send_conflict = connection_service._send_conflict

    async def spy(*args: Any, **kwargs: Any) -> AppError:
        error = await send_conflict(*args, **kwargs)
        races_lost.append(error.code)
        return error

    monkeypatch.setattr(connection_service, "_send_conflict", spy)

    def sender_to(recipient: uuid.UUID) -> Callable[[AsyncSession, User], Awaitable[Any]]:
        data = ConnectionRequestCreate(recipient_id=recipient, reason=ConnectionReason.NETWORKING)
        return lambda session, user: connection_service.send_request(session, user, data)

    outcomes = await asyncio.wait_for(
        asyncio.gather(
            _in_own_transaction(engine, a, sender_to(b)),
            _in_own_transaction(engine, b, sender_to(a)),
        ),
        timeout=20,
    )
    assert sorted(outcomes) == ["ok", "reverse_request_pending"]
    assert races_lost == ["reverse_request_pending"]  # decided by the unique index, not a read
    async with AsyncSession(engine) as check:
        rows = (
            await check.execute(select(func.count()).where(ConnectionRequest.sender_id.in_([a, b])))
        ).scalar_one()
        assert rows == 1


async def test_concurrent_accepts_create_one_connection(
    engine: AsyncEngine,
    committed_pair: tuple[uuid.UUID, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sender, recipient = committed_pair
    async with AsyncSession(engine, expire_on_commit=False) as session:
        request = ConnectionRequest(
            sender_id=sender, recipient_id=recipient, reason=ConnectionReason.NETWORKING, message=""
        )
        session.add(request)
        await session.commit()

    barrier = asyncio.Barrier(2)
    is_blocked = connection_service.is_blocked_between

    async def check_then_wait(*args: Any, **kwargs: Any) -> bool:
        result = await is_blocked(*args, **kwargs)
        await barrier.wait()  # both accepts read the request as pending
        return result

    monkeypatch.setattr(connection_service, "is_blocked_between", check_then_wait)
    monkeypatch.setattr(connection_service, "lock_pair", _no_lock)  # backstop: guarded UPDATE

    def accept(session: AsyncSession, user: User) -> Awaitable[Any]:
        return connection_service.respond_to_request(
            session, user, request.id, RequestAction.ACCEPT
        )

    outcomes = await asyncio.wait_for(
        asyncio.gather(
            _in_own_transaction(engine, recipient, accept),
            _in_own_transaction(engine, recipient, accept),
        ),
        timeout=20,
    )
    assert sorted(outcomes) == ["ok", "request_not_pending"]
    low, high = ordered_pair(sender, recipient)
    async with AsyncSession(engine) as check:
        connections = (
            await check.execute(
                select(func.count()).where(
                    Connection.user_a_id == low, Connection.user_b_id == high
                )
            )
        ).scalar_one()
        accepted_notes = (
            await check.execute(
                select(func.count()).where(
                    Notification.user_id == sender,
                    Notification.type == NotificationType.CONNECTION_REQUEST_ACCEPTED,
                )
            )
        ).scalar_one()
        assert (connections, accepted_notes) == (1, 1)


async def test_pair_lock_serializes_concurrent_requests(
    engine: AsyncEngine, committed_pair: tuple[uuid.UUID, uuid.UUID]
) -> None:
    """With the lock, the second request waits and is then refused by the normal checks."""
    a, b = committed_pair

    def sender_to(recipient: uuid.UUID) -> Callable[[AsyncSession, User], Awaitable[Any]]:
        data = ConnectionRequestCreate(recipient_id=recipient, reason=ConnectionReason.NETWORKING)
        return lambda session, user: connection_service.send_request(session, user, data)

    outcomes = await asyncio.wait_for(
        asyncio.gather(
            _in_own_transaction(engine, a, sender_to(b)),
            _in_own_transaction(engine, b, sender_to(a)),
        ),
        timeout=20,
    )
    assert sorted(outcomes) == ["ok", "reverse_request_pending"]
