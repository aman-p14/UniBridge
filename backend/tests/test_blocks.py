"""Blocking: idempotency, symmetric effects on discovery, profiles, connections, saved profiles
and notifications, privacy of block lists, unblocking, account deletion and real concurrency."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.enums import ConnectionReason, ConnectionRequestStatus, NotificationType
from app.core.exceptions import AppError
from app.models.networking import Connection, ConnectionRequest
from app.models.notification import Notification
from app.models.safety import UserBlock
from app.models.saved import SavedProfile
from app.models.user import User
from app.schemas.connections import ConnectionRequestCreate, RequestAction
from app.services import connections as connection_service
from app.services import safety as safety_service
from app.services.visibility import ordered_pair
from tests.conftest import ClientFactory
from tests.factories import create_discoverable_user, create_university
from tests.helpers_profiles import API, card_ids, connect, make_member, send_request

BLOCKS = f"{API}/blocks"


async def block(client: httpx.AsyncClient, user: User | uuid.UUID, expect: int = 201) -> Any:
    user_id = user if isinstance(user, uuid.UUID) else user.id
    response = await client.post(BLOCKS, json={"user_id": str(user_id)})
    assert response.status_code == expect, response.text
    return response.json()


async def found(client: httpx.AsyncClient, path: str, **params: Any) -> set[str]:
    response = await client.get(f"{API}{path}", params=params)
    assert response.status_code == 200, response.text
    return set(card_ids(response.json()))


async def is_blocked_row(db: AsyncSession, blocker: User, blocked: User) -> bool:
    return (
        await db.execute(
            select(func.count()).where(
                UserBlock.blocker_id == blocker.id, UserBlock.blocked_id == blocked.id
            )
        )
    ).scalar_one() == 1


# --- Basics ---------------------------------------------------------------------------------


async def test_blocking_needs_a_session_and_csrf(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db)
    anonymous = await make_client()
    assert (await anonymous.get(BLOCKS)).status_code == 401
    assert (await anonymous.post(BLOCKS, json={"user_id": str(target.id)})).status_code == 401
    assert (await anonymous.delete(f"{BLOCKS}/{target.id}")).status_code == 401
    client = await make_client(await create_discoverable_user(db))
    del client.headers["X-CSRF-Token"]
    response = await client.post(BLOCKS, json={"user_id": str(target.id)})
    assert (response.status_code, response.json()["error"]["code"]) == (403, "csrf_failed")


async def test_block_unblock_are_idempotent(db: AsyncSession, make_client: ClientFactory) -> None:
    me = await create_discoverable_user(db)
    other = await create_discoverable_user(db, display_name="Blake Blocked")
    client = await make_client(me)

    first = await block(client, other)
    assert first["user"] == {**first["user"], "id": str(other.id), "masked": False}
    assert first["user"]["display_name"] == "Blake Blocked"  # unmasked for the blocker
    again = await block(client, other)
    assert again["created_at"] == first["created_at"]
    assert (await db.execute(select(func.count()).select_from(UserBlock))).scalar_one() == 1

    page = (await client.get(BLOCKS)).json()
    assert (page["total"], page["items"][0]["user"]["id"]) == (1, str(other.id))
    for _ in range(2):
        assert (await client.delete(f"{BLOCKS}/{other.id}")).status_code == 204
    assert (await client.get(BLOCKS)).json()["total"] == 0


async def test_invalid_block_targets(db: AsyncSession, make_client: ClientFactory) -> None:
    me = await create_discoverable_user(db)
    client = await make_client(me)
    body = await block(client, me, expect=400)
    assert body["error"]["code"] == "cannot_block_self"
    assert (await block(client, uuid.uuid4(), expect=404))["error"]["code"] == "not_found"
    response = await client.post(BLOCKS, json={"user_id": "not-a-uuid"})
    assert response.status_code == 422
    assert (await client.delete(f"{BLOCKS}/not-a-uuid")).status_code in (404, 405)


async def test_block_lists_are_private(db: AsyncSession, make_client: ClientFactory) -> None:
    blocker = await create_discoverable_user(db)
    blocked = await create_discoverable_user(db)
    await block(await make_client(blocker), blocked)
    as_blocked = await make_client(blocked)
    assert (await as_blocked.get(BLOCKS)).json()["total"] == 0  # nobody sees who blocked them
    assert (
        await db.execute(select(Notification).where(Notification.user_id == blocked.id))
    ).all() == []


# --- Symmetric effects ----------------------------------------------------------------------


@pytest.mark.parametrize("blocker_is_a", [True, False])
async def test_blocked_members_vanish_from_each_others_discovery_and_profiles(
    db: AsyncSession, make_client: ClientFactory, blocker_is_a: bool
) -> None:
    university = await create_university(db)
    a = await make_member(db, university, verified=True, display_name="Quinn Alpha")
    b = await make_member(db, university, verified=True, display_name="Quinn Bravo")
    private = await make_member(
        db, university, verified=True, preferences={"profile_visibility": "connections"}
    )
    as_a, as_b = await make_client(a), await make_client(b)
    assert str(b.id) in await found(as_a, "/students/search", q="Quinn")
    assert str(b.id) in await found(as_a, "/students/recommendations", limit=50)
    assert str(a.id) in await found(as_b, "/students/recommendations", limit=50)

    blocker, blocked = (as_a, b) if blocker_is_a else (as_b, a)
    await block(blocker, blocked)

    for viewer, other in ((as_a, b), (as_b, a)):
        assert str(other.id) not in await found(viewer, "/students/search", q="Quinn")
        assert str(other.id) not in await found(viewer, "/students/recommendations", limit=50)
        assert str(other.id) not in await found(viewer, f"/universities/{university.id}/students")
        profile = await viewer.get(f"{API}/profiles/{other.id}")
        hidden = await viewer.get(f"{API}/profiles/{private.id}")
        # A block looks exactly like a private or missing profile.
        assert profile.status_code == hidden.status_code == 404
        assert profile.json()["error"]["message"] == hidden.json()["error"]["message"]
        state = (await viewer.get(f"{API}/connections/status/{other.id}")).json()
        assert (state["connection_status"], state["cannot_request_reason"]) == (
            "none",
            "unavailable",
        )
        response = await viewer.post(
            f"{API}/connections/requests",
            json={"recipient_id": str(other.id), "reason": "networking"},
        )
        assert response.status_code == 404
        save = await viewer.post(f"{API}/profiles/{other.id}/save")
        assert save.status_code == 404


async def test_blocking_ends_requests_connection_saves_and_notifications(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    c = await create_discoverable_user(db)
    as_a, as_b = await make_client(a), await make_client(b)
    # A and B are connected (through an accepted request), have saved each other and have
    # notifications from each other; B also has a pending request from C (untouched).
    request = (
        await as_a.post(
            f"{API}/connections/requests",
            json={"recipient_id": str(b.id), "reason": "networking"},
        )
    ).json()
    connection_id = (
        await as_b.patch(f"{API}/connections/requests/{request['id']}", json={"action": "accept"})
    ).json()["connection_id"]
    for viewer, other in ((as_a, b), (as_b, a)):
        assert (await viewer.post(f"{API}/profiles/{other.id}/save")).status_code == 204
    other_request = await send_request(db, c, b)
    assert len((await db.execute(select(Notification))).all()) == 2

    await block(as_b, a)

    assert (
        await db.execute(select(Connection).where(Connection.id == uuid.UUID(connection_id)))
    ).first() is None
    row = (
        await db.execute(
            select(ConnectionRequest)
            .where(ConnectionRequest.id == uuid.UUID(request["id"]))
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert (row.status, row.removed_by_id) == (ConnectionRequestStatus.REMOVED, b.id)
    saved = (
        await db.execute(select(func.count()).where(SavedProfile.user_id.in_([a.id, b.id])))
    ).scalar_one()
    assert saved == 0
    notes = (
        await db.execute(
            select(func.count()).where(
                Notification.user_id.in_([a.id, b.id]), Notification.actor_id.in_([a.id, b.id])
            )
        )
    ).scalar_one()
    assert notes == 0
    untouched = (
        await db.execute(
            select(ConnectionRequest.status)
            .where(ConnectionRequest.id == other_request.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert untouched is ConnectionRequestStatus.PENDING
    for viewer in (as_a, as_b):
        assert (await viewer.get(f"{API}/connections")).json()["total"] == 0


async def test_pending_requests_both_ways_are_canceled_and_cant_be_accepted(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    incoming = await send_request(db, b, a)
    as_a = await make_client(a)
    await block(as_a, b)
    status = (
        await db.execute(
            select(ConnectionRequest.status)
            .where(ConnectionRequest.id == incoming.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert status is ConnectionRequestStatus.CANCELED
    response = await as_a.patch(
        f"{API}/connections/requests/{incoming.id}", json={"action": "accept"}
    )
    assert response.status_code == 404  # generic: the block is never revealed
    assert (await as_a.get(f"{API}/connections/requests", params={"direction": "incoming"})).json()[
        "total"
    ] == 0


async def test_unblock_restores_normal_rules_but_nothing_else(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db, display_name="Riley Restore")
    b = await create_discoverable_user(db)
    await connect(db, a, b)
    as_a, as_b = await make_client(a), await make_client(b)
    await block(as_a, b)
    assert (await as_a.delete(f"{BLOCKS}/{b.id}")).status_code == 204

    assert (await as_b.get(f"{API}/profiles/{a.id}")).status_code == 200
    assert str(a.id) in await found(as_b, "/students/search", q="Riley Restore")
    assert (await as_a.get(f"{API}/connections")).json()["total"] == 0  # not reconnected
    response = await as_b.post(
        f"{API}/connections/requests", json={"recipient_id": str(a.id), "reason": "networking"}
    )
    assert response.status_code == 201  # requests work again under the normal rules


async def test_mutual_blocks_stay_until_both_are_lifted(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    as_a, as_b = await make_client(a), await make_client(b)
    await block(as_a, b)
    await block(as_b, a)
    assert (await as_a.delete(f"{BLOCKS}/{b.id}")).status_code == 204
    assert await is_blocked_row(db, b, a)
    assert (await as_a.get(f"{API}/profiles/{b.id}")).status_code == 404  # B's block remains
    assert (await as_b.delete(f"{BLOCKS}/{a.id}")).status_code == 204
    assert (await as_a.get(f"{API}/profiles/{b.id}")).status_code == 200


async def test_blocks_disappear_with_a_deleted_account(db: AsyncSession) -> None:
    a = await create_discoverable_user(db)
    b = await create_discoverable_user(db)
    await safety_service.block_user(db, a, b.id)
    await db.execute(delete(User).where(User.id == b.id))
    assert (await db.execute(select(func.count()).select_from(UserBlock))).scalar_one() == 0


# --- Real concurrency (separate committed transactions) -------------------------------------


@pytest.fixture
async def committed_pair(engine: AsyncEngine) -> AsyncIterator[tuple[uuid.UUID, uuid.UUID]]:
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        a = await create_discoverable_user(setup)
        b = await create_discoverable_user(setup)
        await setup.commit()
    try:
        yield a.id, b.id
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(User).where(User.id.in_([a.id, b.id])))
            await cleanup.commit()


async def _run(engine: AsyncEngine, user_id: uuid.UUID, work: Any) -> str:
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


async def _state(engine: AsyncEngine, a: uuid.UUID, b: uuid.UUID) -> tuple[int, int, int]:
    low, high = ordered_pair(a, b)
    async with AsyncSession(engine) as check:
        pending = (
            await check.execute(
                select(func.count()).where(
                    ConnectionRequest.pair_low_id == low,
                    ConnectionRequest.pair_high_id == high,
                    ConnectionRequest.status == ConnectionRequestStatus.PENDING,
                )
            )
        ).scalar_one()
        connections = (
            await check.execute(
                select(func.count()).where(
                    Connection.user_a_id == low, Connection.user_b_id == high
                )
            )
        ).scalar_one()
        notes = (
            await check.execute(
                select(func.count()).where(
                    Notification.user_id.in_([a, b]),
                    Notification.actor_id.in_([a, b]),
                    Notification.type.in_(
                        [
                            NotificationType.CONNECTION_REQUEST_RECEIVED,
                            NotificationType.CONNECTION_REQUEST_ACCEPTED,
                        ]
                    ),
                )
            )
        ).scalar_one()
    return int(pending), int(connections), int(notes)


@pytest.mark.parametrize("rounds", range(3))
async def test_concurrent_block_and_request_leave_no_pending_request(
    engine: AsyncEngine, committed_pair: tuple[uuid.UUID, uuid.UUID], rounds: int
) -> None:
    blocker, sender = committed_pair
    data = ConnectionRequestCreate(recipient_id=blocker, reason=ConnectionReason.NETWORKING)
    outcomes = await asyncio.wait_for(
        asyncio.gather(
            _run(engine, sender, lambda s, u: connection_service.send_request(s, u, data)),
            _run(engine, blocker, lambda s, u: safety_service.block_user(s, u, sender)),
        ),
        timeout=20,
    )
    assert outcomes[1] == "ok"
    assert outcomes[0] in ("ok", "not_found")  # sent before the block, or refused after it
    assert await _state(engine, blocker, sender) == (0, 0, 0)


async def test_concurrent_block_and_accept_leave_no_connection(
    engine: AsyncEngine, committed_pair: tuple[uuid.UUID, uuid.UUID]
) -> None:
    sender, recipient = committed_pair
    async with AsyncSession(engine, expire_on_commit=False) as session:
        request = ConnectionRequest(
            sender_id=sender, recipient_id=recipient, reason=ConnectionReason.NETWORKING, message=""
        )
        session.add(request)
        await session.commit()
    outcomes = await asyncio.wait_for(
        asyncio.gather(
            _run(
                engine,
                recipient,
                lambda s, u: connection_service.respond_to_request(
                    s, u, request.id, RequestAction.ACCEPT
                ),
            ),
            _run(engine, sender, lambda s, u: safety_service.block_user(s, u, recipient)),
        ),
        timeout=20,
    )
    assert outcomes[1] == "ok"
    assert outcomes[0] in ("ok", "not_found", "request_not_pending")
    assert await _state(engine, sender, recipient) == (0, 0, 0)
