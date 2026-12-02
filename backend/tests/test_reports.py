"""Reporting: validation, persistence with an evidence snapshot, duplicates, rate limits,
privacy (no reporter identity or report access for members) and retention after deletion."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import rate_limit
from app.core.enums import NotificationType, ReportStatus, ReportTargetType
from app.models.notification import Notification
from app.models.safety import Report
from app.models.user import User
from tests.conftest import ClientFactory
from tests.factories import create_discoverable_user, create_user
from tests.helpers_profiles import API, block

REPORTS = f"{API}/reports"


async def report(
    client: httpx.AsyncClient, target: User | uuid.UUID, expect: int = 201, **body: Any
) -> dict[str, Any]:
    target_id = target if isinstance(target, uuid.UUID) else target.id
    payload = {"target_type": "user", "target_id": str(target_id), "reason": "harassment", **body}
    response = await client.post(REPORTS, json=payload)
    assert response.status_code == expect, response.text
    return response.json()


async def stored(db: AsyncSession, report_id: str) -> Report:
    stmt = (
        select(Report)
        .where(Report.id == uuid.UUID(report_id))
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one()


async def test_reporting_needs_a_verified_session(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db)
    anonymous = await make_client()
    body = {"target_type": "user", "target_id": str(target.id), "reason": "spam"}
    assert (await anonymous.post(REPORTS, json=body)).status_code == 401
    unverified = await make_client(await create_user(db, verified=False))
    response = await unverified.post(REPORTS, json=body)
    assert (response.status_code, response.json()["error"]["code"]) == (403, "email_not_verified")


async def test_report_is_stored_with_a_snapshot_and_a_neutral_receipt(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    reporter = await create_discoverable_user(db)
    target = await create_discoverable_user(
        db,
        display_name="Taylor Target",
        profile={"headline": "Buy followers now", "bio": "DM me for cheap essays"},
    )
    client = await make_client(reporter)
    receipt = await report(
        client, target, reason="spam", details="  Sends everyone the same ad.\nTwice.  "
    )
    assert set(receipt) == {"id", "created_at"}  # nothing about status, outcome or the target

    row = await stored(db, receipt["id"])
    assert (row.reporter_id, row.target_type, row.target_id, row.target_user_id) == (
        reporter.id,
        ReportTargetType.USER,
        target.id,
        target.id,
    )
    assert (row.status, row.reason, row.details) == (
        ReportStatus.OPEN,
        "spam",
        "Sends everyone the same ad.\nTwice.",
    )
    assert row.evidence["profile"] == {
        "display_name": "Taylor Target",
        "headline": "Buy followers now",
        "bio": "DM me for cheap essays",
    }
    assert row.counts_toward_auto_hide is False

    # The reporter gets a receipt; the reported member hears nothing.
    feed = (await client.get(f"{API}/notifications")).json()["items"]
    assert [(n["type"], n["title"], n["actor"], n["link"]) for n in feed] == [
        ("report_received", "We received your report", None, "/guidelines")
    ]
    assert "Taylor" not in feed[0]["body"]
    target_notes = (
        await db.execute(select(Notification).where(Notification.user_id == target.id))
    ).all()
    assert target_notes == []


async def test_validation_and_forged_targets(db: AsyncSession, make_client: ClientFactory) -> None:
    reporter = await create_discoverable_user(db)
    target = await create_discoverable_user(db)
    client = await make_client(reporter)
    assert (await report(client, reporter, expect=400))["error"]["code"] == "cannot_report_self"
    assert (await report(client, uuid.uuid4(), expect=404))["error"]["code"] == "not_found"
    # A member's id passed off as a question (or answer) id: no such post (Q&A reports exist now).
    for kind in ("question", "answer"):
        body = await report(client, target, expect=404, target_type=kind)
        assert body["error"]["code"] == "not_found"
    for bad in ({"reason": "made_up"}, {"target_type": "galaxy"}, {"details": "x" * 1001}):
        assert (await report(client, target, expect=422, **bad))["error"]["code"] == (
            "validation_error"
        )
    response = await client.post(REPORTS, json={"target_type": "user", "target_id": "x"})
    assert response.status_code == 422
    assert (await db.execute(select(Report))).all() == []


async def test_one_active_report_per_target(db: AsyncSession, make_client: ClientFactory) -> None:
    reporter = await create_discoverable_user(db)
    target = await create_discoverable_user(db)
    client = await make_client(reporter)
    first = await report(client, target)
    duplicate = await report(client, target, expect=409, reason="spam")
    assert duplicate["error"]["code"] == "report_already_open"
    row = await stored(db, first["id"])
    row.status = ReportStatus.IN_REVIEW
    await db.flush()
    assert (await report(client, target, expect=409))["error"]["code"] == "report_already_open"
    row.status = ReportStatus.RESOLVED
    await db.flush()
    await report(client, target)  # a closed report doesn't block a new one
    # Someone else can always report the same member.
    await report(await make_client(await create_discoverable_user(db)), target)


async def test_hidden_and_blocking_members_can_still_be_reported(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    reporter = await create_discoverable_user(db)
    private = await create_discoverable_user(db, preferences={"profile_visibility": "connections"})
    blocker = await create_discoverable_user(db)
    await block(db, blocker, reporter)
    client = await make_client(reporter)
    # Same answer for both: reporting can't be used to tell a block from a private profile.
    assert set(await report(client, private)) == set(await report(client, blocker))


async def test_reports_are_rate_limited(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(rate_limit.LIMITS, "report_user", rate_limit.RateLimit(2, 3600))
    client = await make_client(await create_discoverable_user(db))
    for _ in range(2):
        await report(client, await create_discoverable_user(db))
    blocked = await report(client, await create_discoverable_user(db), expect=429)
    assert blocked["error"]["code"] == "rate_limited"


async def test_members_cant_read_reports(db: AsyncSession, make_client: ClientFactory) -> None:
    reporter = await create_discoverable_user(db)
    target = await create_discoverable_user(db)
    receipt = await report(await make_client(reporter), target)
    for user in (reporter, target):
        client = await make_client(user)
        for path in ("/admin/reports", f"/admin/reports/{receipt['id']}", "/admin/overview"):
            response = await client.get(f"{API}{path}")
            assert response.status_code == 401, path  # stage C: no staff session
        assert (await client.get(f"{API}/reports")).status_code == 405  # no member listing


async def test_reports_survive_account_deletion(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    reporter = await create_discoverable_user(db)
    target = await create_discoverable_user(db)
    receipt = await report(await make_client(reporter), target)
    await db.execute(delete(User).where(User.id.in_([reporter.id, target.id])))
    row = await stored(db, receipt["id"])
    # Kept for moderation history (D33): ids are nulled, the snapshot and target id remain.
    assert (row.reporter_id, row.target_user_id, row.target_id) == (None, None, target.id)
    assert row.evidence["profile"]["display_name"]
    assert (
        await db.execute(
            select(Notification).where(Notification.type == NotificationType.REPORT_RECEIVED)
        )
    ).all() == []  # the reporter's receipt went with their account
