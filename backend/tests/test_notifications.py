"""Notification center: feed rendering, cursor paging, unread counts and read receipts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import NotificationType
from app.models.notification import Notification
from app.models.safety import UserBlock
from app.models.user import User
from tests.conftest import ClientFactory
from tests.factories import create_university, create_user
from tests.helpers_profiles import API

URL = f"{API}/notifications"


async def add_notification(
    db: AsyncSession,
    user: User,
    type_: NotificationType = NotificationType.SECURITY_ALERT,
    *,
    minutes_ago: int = 0,
    read: bool = False,
    actor: User | None = None,
    data: dict[str, object] | None = None,
) -> Notification:
    now = datetime.now(UTC)
    row = Notification(
        user_id=user.id,
        type=type_,
        actor_id=actor.id if actor else None,
        data=data if data is not None else {"event": "password_changed"},
        created_at=now - timedelta(minutes=minutes_ago),
        read_at=now if read else None,
    )
    db.add(row)
    await db.flush()
    return row


async def test_requires_sign_in(make_client: ClientFactory) -> None:
    anonymous = await make_client()
    assert (await anonymous.get(URL)).status_code == 401
    assert (await anonymous.get(f"{URL}/unread-count")).status_code == 401
    assert (await anonymous.post(f"{URL}/read-all")).status_code == 401


async def test_feed_renders_titles_and_links(db: AsyncSession, make_client: ClientFactory) -> None:
    user = await create_user(db)
    utd = await create_university(db, name="The University of Texas at Dallas")
    await add_notification(db, user, minutes_ago=5)
    await add_notification(
        db,
        user,
        NotificationType.VERIFICATION_COMPLETED,
        data={"membership_id": "x", "university_id": str(utd.id)},
    )
    client = await make_client(user)

    response = await client.get(URL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["has_more"] is False and body["next_cursor"] is None
    verification, security = body["items"]
    assert verification["title"] == "Your The University of Texas at Dallas email is verified"
    assert verification["link"] == "/settings/affiliations"
    assert security["type"] == "security_alert"
    assert security["title"] == "Your password was changed"
    assert security["link"] == "/settings/account"
    assert security["read_at"] is None and security["actor"] is None


async def test_cursor_pages_never_skip_or_repeat(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    rows = [await add_notification(db, user, minutes_ago=i) for i in range(5)]
    expected = [str(row.id) for row in rows]  # newest first
    client = await make_client(user)

    seen: list[str] = []
    cursor: str | None = None
    for _ in range(3):
        params: dict[str, object] = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = (await client.get(URL, params=params)).json()
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if not page["has_more"]:
            break
    assert seen == expected
    assert cursor is None


async def test_invalid_cursor_is_rejected(db: AsyncSession, make_client: ClientFactory) -> None:
    client = await make_client(await create_user(db))
    response = await client.get(URL, params={"cursor": "not-a-cursor"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_cursor"


async def test_unread_only_and_count(db: AsyncSession, make_client: ClientFactory) -> None:
    user = await create_user(db)
    other = await create_user(db)
    unread = await add_notification(db, user)
    await add_notification(db, user, read=True)
    await add_notification(db, other)
    client = await make_client(user)

    assert (await client.get(f"{URL}/unread-count")).json() == {"count": 1}
    items = (await client.get(URL, params={"unread_only": True})).json()["items"]
    assert [item["id"] for item in items] == [str(unread.id)]


async def test_mark_read_is_owner_only_and_idempotent(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    other = await create_user(db)
    mine = await add_notification(db, user)
    theirs = await add_notification(db, other)
    mine_id, theirs_id = mine.id, theirs.id
    client = await make_client(user)

    assert (await client.patch(f"{URL}/{theirs_id}/read")).status_code == 404
    assert (await client.patch(f"{URL}/{mine_id}/read")).status_code == 204
    assert (await client.patch(f"{URL}/{mine_id}/read")).status_code == 204

    db.expire_all()
    rows = (await db.execute(select(Notification.id, Notification.read_at))).all()
    read_at = {row_id: value for row_id, value in rows}
    assert read_at[mine_id] is not None
    assert read_at[theirs_id] is None


async def test_read_all_only_touches_my_notifications(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    other = await create_user(db)
    for _ in range(3):
        await add_notification(db, user)
    theirs = await add_notification(db, other)
    theirs_id = theirs.id
    client = await make_client(user)

    assert (await client.post(f"{URL}/read-all")).status_code == 204
    assert (await client.get(f"{URL}/unread-count")).json() == {"count": 0}
    db.expire_all()
    assert await db.scalar(select(Notification.read_at).where(Notification.id == theirs_id)) is None


async def test_unsafe_requests_need_the_csrf_token(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    row = await add_notification(db, user)
    client = await make_client(user)
    del client.headers["X-CSRF-Token"]

    response = await client.patch(f"{URL}/{row.id}/read")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


@pytest.mark.parametrize("blocker_is_viewer", [True, False])
async def test_blocked_actor_is_masked(
    db: AsyncSession, make_client: ClientFactory, blocker_is_viewer: bool
) -> None:
    user = await create_user(db)
    actor = await create_user(db, display_name="Avery Example")
    await add_notification(
        db, user, NotificationType.CONNECTION_REQUEST_ACCEPTED, actor=actor, data={}
    )
    blocker, blocked = (user, actor) if blocker_is_viewer else (actor, user)
    db.add(UserBlock(blocker_id=blocker.id, blocked_id=blocked.id))
    await db.flush()
    client = await make_client(user)

    item = (await client.get(URL)).json()["items"][0]
    assert item["actor"]["masked"] is True
    assert "Avery Example" not in item["title"]
