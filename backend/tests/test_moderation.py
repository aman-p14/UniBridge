"""Moderation: role gates, the report queue, audited evidence views, decisions, sanctions and
their enforcement on live sessions, the staff hierarchy, role changes and append-only audit."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    ModerationActionType,
    NotificationType,
    ReportReason,
    ReportStatus,
    ReportTargetType,
    UserRole,
    UserStatus,
)
from app.models.notification import Notification
from app.models.safety import AuditLog, ModerationAction, Report, ReportNote
from app.models.user import User
from app.services.email import connection_request_email
from app.services.notifications import notify
from tests.conftest import ClientFactory
from tests.factories import DEFAULT_PASSWORD, create_discoverable_user, create_user, set_status
from tests.helpers_auth import api_login, outbox
from tests.helpers_profiles import API
from tests.staff import step_up as staff_step_up

ADMIN = f"{API}/admin"


async def make_report(
    db: AsyncSession,
    target: User,
    reporter: User | None = None,
    *,
    reason: ReportReason = ReportReason.HARASSMENT,
    status: ReportStatus = ReportStatus.OPEN,
    minutes_ago: int = 0,
) -> Report:
    reporter = reporter or await create_discoverable_user(db)
    row = Report(
        reporter_id=reporter.id,
        target_type=ReportTargetType.USER,
        target_id=target.id,
        target_user_id=target.id,
        reason=reason,
        details="Keeps sending insults.",
        evidence={"profile": {"display_name": "Snapshot name", "headline": None, "bio": None}},
        status=status,
        created_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
    )
    db.add(row)
    await db.flush()
    return row


async def staff(db: AsyncSession, role: UserRole = UserRole.MODERATOR, **kwargs: Any) -> User:
    return await create_user(db, role=role, **kwargs)


async def ok(response: httpx.Response, expect: int = 200) -> Any:
    assert response.status_code == expect, response.text
    return response.json() if response.content else None


def code(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


async def decide(
    client: httpx.AsyncClient, report: Report, decision: str, **body: Any
) -> httpx.Response:
    payload = {"decision": decision, "reason": "Reviewed against the guidelines.", **body}
    return await client.post(f"{ADMIN}/reports/{report.id}/decision", json=payload)


async def audit_actions(db: AsyncSession, target_id: uuid.UUID) -> list[str]:
    rows = await db.execute(
        select(AuditLog.action).where(AuditLog.target_id == target_id).order_by(AuditLog.created_at)
    )
    return list(rows.scalars())


# --- Access ---------------------------------------------------------------------------------

STAFF_GETS = [
    "/admin/overview",
    "/admin/reports",
    f"/admin/reports/{uuid.uuid4()}",
    "/admin/users",
    f"/admin/users/{uuid.uuid4()}",
    "/admin/moderation/actions",
    "/admin/audit-logs",
]


async def test_admin_api_rejects_anonymous_members_and_inactive_staff(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    anonymous = await make_client()
    member = await make_client(await create_discoverable_user(db))
    restricted_mod = await make_client(await staff(db))
    restricted = (await db.execute(select(User).where(User.role == UserRole.MODERATOR))).scalars()
    for mod in restricted:
        await set_status(
            db, mod, UserStatus.RESTRICTED, until=datetime.now(UTC) + timedelta(days=1)
        )
    await db.flush()
    # Stage C: the staff service answers 401 to anyone without a valid staff session (members
    # have none; a restricted moderator's session is refused by the database), revealing nothing.
    for path in STAFF_GETS:
        assert (await anonymous.get(f"{API}{path}")).status_code == 401, path
        assert (await member.get(f"{API}{path}")).status_code == 401, path
        assert (await restricted_mod.get(f"{API}{path}")).status_code == 401, path
    target = await create_discoverable_user(db)
    report = await make_report(db, target)
    writes = [
        member.patch(f"{ADMIN}/reports/{report.id}", json={"status": "in_review"}),
        member.post(f"{ADMIN}/reports/{report.id}/notes", json={"body": "x"}),
        decide(member, report, "dismiss"),
        member.post(
            f"{ADMIN}/users/{target.id}/actions", json={"action": "warn", "reason": "Because."}
        ),
        member.patch(f"{ADMIN}/users/{target.id}/role", json={"role": "admin"}),
    ]
    for response in [await w for w in writes]:
        assert response.status_code == 401
    refreshed = (
        await db.execute(
            select(Report.status)
            .where(Report.id == report.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert refreshed is ReportStatus.OPEN


async def test_moderators_cant_read_audit_logs_or_change_roles(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    mod = await staff(db)
    client = await make_client(mod)
    assert (await client.get(f"{ADMIN}/audit-logs")).status_code == 403
    member = await create_discoverable_user(db)
    for target in (member.id, mod.id):
        response = await client.patch(f"{ADMIN}/users/{target}/role", json={"role": "admin"})
        assert response.status_code == 403
    assert (await db.get(User, mod.id)).role is UserRole.MODERATOR  # type: ignore[union-attr]


# --- Queue and detail -----------------------------------------------------------------------


async def test_queue_filters_sorts_pages_and_hides_staff_reports_from_moderators(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db, display_name="Morgan Target")
    other_mod = await staff(db)
    old = await make_report(db, target, reason=ReportReason.SPAM, minutes_ago=30)
    new = await make_report(db, target, minutes_ago=5)
    done = await make_report(db, target, status=ReportStatus.DISMISSED, minutes_ago=1)
    about_staff = await make_report(db, other_mod, minutes_ago=2)
    mod_client = await make_client(await staff(db))
    admin_client = await make_client(await staff(db, UserRole.ADMIN))

    page = await ok(await mod_client.get(f"{ADMIN}/reports"))
    assert [r["id"] for r in page["items"]] == [str(done.id), str(new.id), str(old.id)]
    assert page["items"][1]["target_user"]["display_name"] == "Morgan Target"
    assert "•" in page["items"][1]["reporter"]["email_masked"]  # masked, never the address
    page = await ok(
        await mod_client.get(f"{ADMIN}/reports", params={"status": "open", "order": "oldest"})
    )
    assert [r["id"] for r in page["items"]] == [str(old.id), str(new.id)]
    page = await ok(await mod_client.get(f"{ADMIN}/reports", params={"reason": "spam"}))
    assert [r["id"] for r in page["items"]] == [str(old.id)]
    page = await ok(await mod_client.get(f"{ADMIN}/reports", params={"limit": 1, "offset": 1}))
    assert (page["total"], [r["id"] for r in page["items"]]) == (3, [str(new.id)])
    assert (await mod_client.get(f"{ADMIN}/reports/{about_staff.id}")).status_code == 404
    page = await ok(await admin_client.get(f"{ADMIN}/reports"))
    assert str(about_staff.id) in {r["id"] for r in page["items"]}
    assert (await mod_client.get(f"{ADMIN}/reports", params={"status": "nope"})).status_code == 422


async def test_detail_shows_evidence_and_every_view_is_audited(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db)
    report = await make_report(db, target)
    mod = await staff(db)
    client = await make_client(mod)
    detail = await ok(await client.get(f"{ADMIN}/reports/{report.id}"))
    assert detail["details"] == "Keeps sending insults."
    assert detail["evidence"]["profile"]["display_name"] == "Snapshot name"
    assert (detail["target_open_reports"], detail["target_total_reports"]) == (1, 1)
    await client.get(f"{ADMIN}/reports/{report.id}")
    views = (
        (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.action == "report.viewed", AuditLog.target_id == report.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert [(v.actor_id, v.actor_role) for v in views] == [(mod.id, "moderator")] * 2


async def test_review_status_and_notes(db: AsyncSession, make_client: ClientFactory) -> None:
    report = await make_report(db, await create_discoverable_user(db))
    mod = await staff(db)
    client = await make_client(mod)
    url = f"{ADMIN}/reports/{report.id}"
    await ok(await client.patch(url, json={"status": "in_review"}), 204)
    await ok(await client.patch(url, json={"status": "in_review"}), 204)  # idempotent
    note = await ok(await client.post(f"{url}/notes", json={"body": "Checked the history."}), 201)
    assert (note["author"]["id"], note["author"]["role"]) == (str(mod.id), "moderator")
    detail = await ok(await client.get(url))
    assert (detail["status"], [n["body"] for n in detail["notes"]]) == (
        "in_review",
        ["Checked the history."],
    )
    await ok(await client.patch(url, json={"status": "open"}), 204)
    assert (await client.patch(url, json={"status": "resolved"})).status_code == 422
    assert (await client.post(f"{url}/notes", json={"body": ""})).status_code == 422
    assert await audit_actions(db, report.id) == [
        "report.review_started",
        "report.note_added",
        "report.viewed",
        "report.review_released",
    ]


# --- Decisions and sanctions ----------------------------------------------------------------


async def test_dismiss_and_no_action_close_the_report(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db)
    first, second = await make_report(db, target), await make_report(db, target)
    mod = await staff(db)
    client = await make_client(mod)
    assert (await ok(await decide(client, first, "dismiss")))["status"] == "dismissed"
    assert (await ok(await decide(client, second, "no_action")))["status"] == ("resolved_no_action")
    response = await decide(client, first, "no_action")
    assert (response.status_code, code(response)) == (409, "report_closed")
    detail = await ok(await client.get(f"{ADMIN}/reports/{first.id}"))
    assert (detail["resolution_note"], detail["resolved_by"]["id"]) == (
        "Reviewed against the guidelines.",
        str(mod.id),
    )
    assert [a["action"] for a in detail["actions"]] == ["dismiss_report"]
    assert (await db.get(User, target.id)).status is UserStatus.ACTIVE  # type: ignore[union-attr]
    assert (
        await db.execute(select(Notification).where(Notification.user_id == target.id))
    ).all() == []


async def test_warning_resolves_and_notifies_without_naming_anyone(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db)
    report = await make_report(db, target)
    client = await make_client(await staff(db))
    assert (await ok(await decide(client, report, "warn")))["status"] == "resolved"
    [notice] = (
        (await db.execute(select(Notification).where(Notification.user_id == target.id)))
        .scalars()
        .all()
    )
    assert (notice.type, notice.data["kind"], notice.actor_id) == (
        NotificationType.MODERATION_NOTICE,
        "warn",
        None,
    )
    [email] = await outbox(db, to_email=target.email, category="notification.moderation_notice")
    assert "community guidelines" in email.text
    assert "support@unibridge.example" in email.text
    assert "Keeps sending insults" not in email.text and "Snapshot name" not in email.text
    target_client = await make_client(target)
    feed = (await target_client.get(f"{API}/notifications")).json()["items"]
    assert feed[0]["title"] == "A moderator sent you a reminder about the community guidelines"


async def test_suspension_ends_live_sessions_and_blocks_sign_in(
    db: AsyncSession, make_client: ClientFactory, client: httpx.AsyncClient
) -> None:
    target = await create_discoverable_user(db)
    report = await make_report(db, target)
    target_client = await make_client(target)
    assert (await target_client.get(f"{API}/auth/me")).status_code == 200
    mod_client = await make_client(await staff(db))
    await ok(await decide(mod_client, report, "suspend", duration_days=3))

    user = await db.get(User, target.id, populate_existing=True)
    assert user is not None and user.status is UserStatus.SUSPENDED
    assert user.status_until is not None
    assert timedelta(days=2, hours=23) < user.status_until - datetime.now(UTC) <= timedelta(days=3)
    # The old session is refused everywhere (revoked, and suspension is checked per request).
    for method, path in (("GET", "/auth/me"), ("GET", "/students/search"), ("GET", "/blocks")):
        response = await target_client.request(method, f"{API}{path}")
        assert response.status_code in (401, 403), path
    # Signing in again: refused after the password matched, with the end date and support path.
    response = await api_login(client, target.email, DEFAULT_PASSWORD, expect=403)
    error = response.json()["error"]
    assert error["code"] == "account_suspended"
    assert error["details"]["until"] and error["details"]["support_email"]
    assert await audit_actions(db, target.id) == ["user.suspend"]


async def test_suspended_and_disabled_members_are_emailed_the_notice(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """The notice is sent after the account is suspended, so the "no email to suspended
    members" rule must not swallow it: it carries the end date and the support address."""
    suspended = await create_discoverable_user(db)
    await ok(
        await decide(
            await make_client(await staff(db)),
            await make_report(db, suspended),
            "suspend",
            duration_days=3,
        )
    )
    [email] = await outbox(db, to_email=suspended.email, category="notification.moderation_notice")
    assert "suspended" in email.subject.lower()
    assert "This ends on" in email.text and "support@unibridge.example" in email.text
    assert "Keeps sending insults" not in email.text  # never the report itself

    disabled = await create_discoverable_user(db)
    admin_client = await make_client(await staff(db, UserRole.ADMIN))
    await ok(await decide(admin_client, await make_report(db, disabled), "disable"))
    [email] = await outbox(db, to_email=disabled.email, category="notification.moderation_notice")
    assert "support@unibridge.example" in email.text

    # Social email still never reaches a suspended member.
    sender = await create_discoverable_user(db)
    suspended_id, suspended_email, sender_id = suspended.id, suspended.email, sender.id
    db.expire_all()  # the suspension happened in the API's session
    await notify(
        db,
        user_id=suspended_id,
        type_=NotificationType.CONNECTION_REQUEST_RECEIVED,
        actor_id=sender_id,
        email=connection_request_email("Suspended", "Sender"),
    )
    social = await outbox(
        db, to_email=suspended_email, category="notification.connection_request_received"
    )
    assert social == []


async def test_restriction_allows_sign_in_but_not_member_actions(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db)
    report = await make_report(db, target)
    target_client = await make_client(target)
    await ok(await decide(await make_client(await staff(db)), report, "restrict", duration_days=7))
    assert (await target_client.get(f"{API}/auth/me")).json()["status"] == "restricted"
    response = await target_client.get(f"{API}/students/search")
    assert (response.status_code, code(response)) == (403, "account_restricted")
    response = await target_client.post(
        f"{API}/connections/requests",
        json={"recipient_id": str(uuid.uuid4()), "reason": "networking"},
    )
    assert response.status_code == 403
    assert (await target_client.get(f"{API}/blocks")).status_code == 200  # safety tools stay


async def test_a_lapsed_suspension_lets_the_member_back_in(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db)
    await set_status(
        db, target, UserStatus.SUSPENDED, until=datetime.now(UTC) - timedelta(minutes=1)
    )
    await db.flush()
    me = await ok(await (await make_client(target)).get(f"{API}/auth/me"))
    assert me["status"] == "active"


async def test_moderator_limits_and_hierarchy(db: AsyncSession, make_client: ClientFactory) -> None:
    mod = await staff(db)
    other_mod = await staff(db)
    member = await create_discoverable_user(db)
    client = await make_client(mod)

    async def act(user: User, action: str, **body: Any) -> httpx.Response:
        payload = {"action": action, "reason": "Pattern of harassment.", **body}
        return await client.post(f"{ADMIN}/users/{user.id}/actions", json=payload)

    assert code(await act(member, "suspend", duration_days=31)) == "duration_not_allowed"
    assert code(await act(member, "suspend")) == "duration_required"
    assert (await act(member, "disable")).status_code == 403
    assert (await act(mod, "warn")).status_code == 403  # yourself
    assert (await act(other_mod, "suspend", duration_days=1)).status_code == 403  # staff
    assert code(await act(member, "reinstate")) == "not_sanctioned"
    assert (await act(member, "suspend", duration_days=30)).status_code == 201
    assert (await act(member, "reinstate")).status_code == 201
    assert (await db.get(User, member.id, populate_existing=True)).status is UserStatus.ACTIVE  # type: ignore[union-attr]

    # An admin's sanction can only be changed by an admin.
    admin = await staff(db, UserRole.ADMIN)
    admin_client = await make_client(admin)
    response = await admin_client.post(
        f"{ADMIN}/users/{member.id}/actions", json={"action": "disable", "reason": "Severe abuse."}
    )
    assert response.status_code == 201
    disabled = await db.get(User, member.id, populate_existing=True)
    assert disabled is not None
    assert (disabled.status, disabled.status_until) == (UserStatus.SUSPENDED, None)
    assert code(await act(member, "reinstate")) == "admin_sanction"
    assert (await act(member, "warn")).status_code == 201  # a warning changes nothing
    response = await admin_client.post(
        f"{ADMIN}/users/{member.id}/actions",
        json={"action": "reinstate", "reason": "Appeal granted."},
    )
    assert response.status_code == 201
    history = await ok(
        await client.get(f"{ADMIN}/moderation/actions", params={"target_user_id": str(member.id)})
    )
    assert [a["action"] for a in history["items"]] == [
        "reinstate_user",
        "warn_user",
        "disable_user",
        "reinstate_user",
        "suspend_user",
    ]
    assert history["items"][2]["moderator"]["role"] == "admin"


async def test_a_decided_report_cant_be_decided_again_by_another_moderator(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    report = await make_report(db, await create_discoverable_user(db))
    first = await make_client(await staff(db))
    second = await make_client(await staff(db))
    responses = [await decide(first, report, "dismiss"), await decide(second, report, "warn")]
    assert [r.status_code for r in responses] == [200, 409]


async def test_decisions_on_deleted_accounts(db: AsyncSession, make_client: ClientFactory) -> None:
    target = await create_discoverable_user(db)
    report = await make_report(db, target)
    await db.delete(target)
    await db.flush()
    client = await make_client(await staff(db))
    detail = await ok(await client.get(f"{ADMIN}/reports/{report.id}"))
    assert detail["target_user"] is None
    response = await decide(client, report, "suspend", duration_days=1)
    assert (response.status_code, code(response)) == (409, "target_unavailable")
    assert (await ok(await decide(client, report, "no_action")))["status"] == "resolved_no_action"


# --- Roles ----------------------------------------------------------------------------------


async def test_role_changes_need_an_admin_with_a_fresh_passkey_step_up(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin = await staff(db, UserRole.ADMIN)
    member = await create_discoverable_user(db)
    client = await make_client(admin)
    url = f"{ADMIN}/users/{member.id}/role"
    response = await client.patch(url, json={"role": "moderator"})
    assert (response.status_code, code(response)) == (403, "reauth_required")
    # A password re-check on the public service no longer counts for staff actions.
    await ok(await client.post(f"{API}/auth/reauth", json={"password": DEFAULT_PASSWORD}), 204)
    response = await client.patch(url, json={"role": "moderator"})
    assert (response.status_code, code(response)) == (403, "reauth_required")
    await staff_step_up(client, admin)
    assert (await ok(await client.patch(url, json={"role": "moderator"})))["role"] == "moderator"
    response = await client.patch(f"{ADMIN}/users/{admin.id}/role", json={"role": "user"})
    assert (response.status_code, code(response)) == (403, "cannot_change_own_role")
    unverified = await create_user(db, verified=False)
    response = await client.patch(f"{ADMIN}/users/{unverified.id}/role", json={"role": "admin"})
    assert (response.status_code, code(response)) == (409, "email_not_verified")
    actions = (
        (
            await db.execute(
                select(ModerationAction).where(
                    ModerationAction.action == ModerationActionType.CHANGE_ROLE,
                    ModerationAction.target_user_id == member.id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert [a.details for a in actions] == [{"previous_role": "user", "new_role": "moderator"}]
    assert await audit_actions(db, member.id) == ["user.role_changed"]


async def test_staff_search_masks_emails(db: AsyncSession, make_client: ClientFactory) -> None:
    member = await create_discoverable_user(db, display_name="Jamie Lookup")
    mod_client = await make_client(await staff(db))
    admin_client = await make_client(await staff(db, UserRole.ADMIN))
    page = await ok(await mod_client.get(f"{ADMIN}/users", params={"q": "Jamie Lookup"}))
    assert [u["id"] for u in page["items"]] == [str(member.id)]
    assert member.email not in str(page)
    by_email = await ok(await mod_client.get(f"{ADMIN}/users", params={"q": member.email}))
    assert by_email["total"] == 0  # moderators can't look people up by email
    by_email = await ok(await admin_client.get(f"{ADMIN}/users", params={"q": member.email}))
    assert [u["id"] for u in by_email["items"]] == [str(member.id)]
    assert member.email not in str(by_email)
    detail = await ok(await mod_client.get(f"{ADMIN}/users/{member.id}"))
    assert (detail["display_name"], detail["status"]) == ("Jamie Lookup", "active")


async def test_overview_counts_come_from_the_database(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    target = await create_discoverable_user(db)
    await make_report(db, target)
    await make_report(db, target, status=ReportStatus.IN_REVIEW)
    closed = await make_report(db, target)
    client = await make_client(await staff(db))
    await ok(await decide(client, closed, "warn"))
    overview = await ok(await client.get(f"{ADMIN}/overview"))
    assert (
        overview["open_reports"],
        overview["in_review_reports"],
        overview["resolved_last_7_days"],
    ) == (1, 1, 1)
    assert [a["action"] for a in overview["recent_actions"]][:2] == ["resolve_report", "warn_user"]


# --- Append-only audit ----------------------------------------------------------------------


async def test_audit_log_and_notes_are_append_only(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin = await staff(db, UserRole.ADMIN)
    report = await make_report(db, await create_discoverable_user(db))
    client = await make_client(admin)
    await ok(
        await client.post(f"{ADMIN}/reports/{report.id}/notes", json={"body": "First look."}), 201
    )
    logs = await ok(await client.get(f"{ADMIN}/audit-logs", params={"action": "report."}))
    assert logs["items"][0]["action"] == "report.note_added"
    assert logs["items"][0]["actor"] == {
        "id": str(admin.id),
        "display_name": logs["items"][0]["actor"]["display_name"],
        "role": "admin",
    }
    for statement in (
        "UPDATE audit_logs SET action = 'tampered'",
        "DELETE FROM audit_logs",
        "UPDATE report_notes SET body = 'tampered'",
    ):
        # Two walls: no runtime role has the privilege, and the trigger stops even the owner.
        for role in ("unibridge_app", "unibridge_staff"):
            with pytest.raises(DBAPIError, match="permission denied"):
                async with db.begin_nested():
                    await db.execute(text(f"SET LOCAL ROLE {role}"))
                    await db.execute(text(statement))
        with pytest.raises(DBAPIError, match="append-only"):
            async with db.begin_nested():
                await db.execute(text("SET LOCAL ROLE unibridge_owner"))
                await db.execute(text(statement))
    # The old maintenance setting opens nothing; only the maintenance database role purges.
    with pytest.raises(DBAPIError, match="permission denied"):
        async with db.begin_nested():
            await db.execute(text("SET LOCAL unibridge.audit_maintenance = 'on'"))
            await db.execute(text("DELETE FROM audit_logs WHERE action = 'report.note_added'"))
    async with db.begin_nested():
        await db.execute(text("SET LOCAL ROLE unibridge_maintenance"))
        await db.execute(text("DELETE FROM audit_logs WHERE action = 'report.note_added'"))
    assert (await db.execute(select(func.count()).select_from(ReportNote))).scalar_one() == 1
