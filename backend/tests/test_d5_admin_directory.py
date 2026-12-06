"""D5: institution administration through the staff service (deployed-database path).

The IPEDS importer (apply and rollback as background jobs), reviewer decisions, validation,
publication, holds and group classification, driven over HTTP with real staff sessions and real
(software) passkey step-ups, against the genuine HD2023 rows in tests/fixtures/ipeds. The database
guards are checked directly too, as the restricted roles. Accounts and memberships are fictional.
"""

from __future__ import annotations

import asyncio
import csv
import io
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_admin, require_admin_step_up
from app.core.enums import (
    DomainAssociationStatus,
    EmailDomainStatus,
    ImportRunStatus,
    InstitutionGroupKind,
    PublicationStatus,
    UserRole,
)
from app.core.exceptions import ForbiddenError
from app.models.directory import (
    DirectoryImportJob,
    DirectoryImportRun,
    DirectoryReviewDecision,
    InstitutionGroup,
)
from app.models.domains import EmailDomain, EmailDomainInstitution
from app.models.safety import AuditLog
from app.models.university import University
from app.models.user import User
from app.services import ipeds, staff_context
from tests.conftest import ClientFactory
from tests.factories import (
    arranged_by_owner,
    create_discoverable_user,
    create_membership,
    create_user,
)
from tests.staff import finish_jobs, step_up

API = "/api/v1"
FIXTURE = Path(__file__).parent / "fixtures" / "ipeds" / "hd2023.csv"
IN_SCOPE = 17  # tests/test_d3_ipeds.py IN_SCOPE; the whole in-scope set is the sample here
RELEASE = "HD2023 (final)"
MESA = 105154  # Mesa Community College, in the Maricopa district (an IPEDS organization)
OCTET = {"content-type": "application/octet-stream"}


async def staff_world(db: AsyncSession) -> tuple[User, User, User]:
    admin = await create_user(db, role=UserRole.ADMIN, email="directory.admin@unibridge.org")
    moderator = await create_user(db, role=UserRole.MODERATOR, email="directory.mod@unibridge.org")
    member = await create_user(db, email="directory.member@college.edu")
    await db.commit()
    return admin, moderator, member


async def dry_run(client: httpx.AsyncClient, content: bytes | None = None) -> httpx.Response:
    return await client.post(
        f"{API}/admin/directory/imports/dry-run",
        params={"release": "HD2023", "file_name": "hd2023.csv"},
        content=FIXTURE.read_bytes() if content is None else content,
        headers=OCTET,
    )


async def apply(
    client: httpx.AsyncClient, run_id: str, *, confirm: str = RELEASE, content: bytes | None = None
) -> httpx.Response:
    return await client.post(
        f"{API}/admin/directory/imports/{run_id}/apply",
        params={"confirm": confirm, "file_name": "hd2023.csv"},
        content=FIXTURE.read_bytes() if content is None else content,
        headers=OCTET,
    )


async def job(client: httpx.AsyncClient, db: AsyncSession, started: httpx.Response) -> dict:
    """Wait for a background job a request started, and return it."""
    assert started.status_code == 202, started.text
    await finish_jobs(db)
    response = await client.get(f"{API}/admin/directory/jobs/{started.json()['id']}")
    assert response.status_code == 200, response.text
    return dict(response.json())


async def imported(client: httpx.AsyncClient, db: AsyncSession) -> str:
    """Dry run, then apply (a job): the applied run's id."""
    reviewed = await dry_run(client)
    assert reviewed.status_code == 201, reviewed.text
    done = await job(client, db, await apply(client, reviewed.json()["id"]))
    assert done["status"] == "succeeded", done
    return str(done["result_run_id"])


async def decide(
    client: httpx.AsyncClient, run_id: str, unitid: int, decision: str, note: str | None = None
) -> httpx.Response:
    return await client.put(
        f"{API}/admin/directory/imports/{run_id}/review/{unitid}",
        json={"decision": decision, "note": note},
    )


async def review_all(
    client: httpx.AsyncClient, run_id: str, *, hold: dict[int, str] | None = None
) -> None:
    """One decision per sampled institution: accept, except those to hold."""
    review = (await client.get(f"{API}/admin/directory/imports/{run_id}/review")).json()
    for item in review["items"]:
        note = (hold or {}).get(item["unitid"])
        response = await decide(client, run_id, item["unitid"], "hold" if note else "accept", note)
        assert response.status_code == 200, response.text


async def validate(client: httpx.AsyncClient, run_id: str) -> httpx.Response:
    return await client.post(
        f"{API}/admin/directory/imports/{run_id}/validate", json={"confirm": RELEASE}
    )


async def preview(client: httpx.AsyncClient, run_id: str) -> dict:
    response = await client.get(f"{API}/admin/directory/imports/{run_id}/publication-preview")
    assert response.status_code == 200, response.text
    return dict(response.json())


async def publish(client: httpx.AsyncClient, run_id: str, token: str) -> httpx.Response:
    return await client.post(
        f"{API}/admin/directory/imports/{run_id}/publish",
        json={"confirm": RELEASE, "preview_token": token},
    )


async def by_unitid(db: AsyncSession, unitid: int) -> University:
    university = await db.scalar(
        select(University)
        .where(University.ipeds_unitid == unitid)
        .execution_options(populate_existing=True)
    )
    assert university is not None
    return university


async def audited(db: AsyncSession, action: str) -> int:
    return int(await db.scalar(select(func.count()).where(AuditLog.action == action)) or 0)


def code(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


def changed_file() -> bytes:
    """The same release with one institution renamed: a different file."""
    rows = list(csv.DictReader(io.StringIO(FIXTURE.read_text(encoding="utf-8"))))
    rows[0]["INSTNM"] = rows[0]["INSTNM"] + " (renamed)"
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


async def fresh_request(db: AsyncSession) -> None:
    """The test shares one transaction with its requests; a real request starts with no staff
    actor established, which is what this restores."""
    async with arranged_by_owner(db):
        await db.execute(text("DELETE FROM staff_action_contexts"))


# --- Who may do what ---------------------------------------------------------------------------

TOKEN = "0" * 64
# (method, path, body, least role): admin | step-up
ENDPOINTS: list[tuple[str, str, Any, str]] = [
    ("GET", "/admin/directory/imports", None, "admin"),
    ("GET", "/admin/directory/imports/{run}", None, "admin"),
    ("GET", "/admin/directory/imports/{run}/review", None, "admin"),
    ("GET", "/admin/directory/imports/{run}/publication-preview", None, "admin"),
    ("GET", "/admin/directory/jobs/{job}", None, "admin"),
    ("PUT", "/admin/directory/imports/{run}/review/105154", {"decision": "accept"}, "step-up"),
    ("POST", "/admin/directory/imports/{run}/validate", {"confirm": RELEASE}, "step-up"),
    ("POST", "/admin/directory/imports/{run}/rollback", {"confirm": RELEASE}, "step-up"),
    (
        "POST",
        "/admin/directory/imports/{run}/publish",
        {"confirm": RELEASE, "preview_token": TOKEN},
        "step-up",
    ),
    ("GET", "/admin/directory/institutions", None, "admin"),
    ("GET", "/admin/directory/institutions/{u}", None, "admin"),
    ("POST", "/admin/directory/institutions/{u}/publish", None, "step-up"),
    ("POST", "/admin/directory/institutions/{u}/withdraw", {"reason": "Review"}, "step-up"),
    ("POST", "/admin/directory/institutions/{u}/hold", {"reason": "Disputed"}, "step-up"),
    ("POST", "/admin/directory/institutions/{u}/release-hold", {"reason": "Ok"}, "step-up"),
]


async def test_members_moderators_and_unstepped_admins_are_refused(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, moderator, member = await staff_world(db)
    stepped = await step_up(await make_client(admin), admin)
    run_id = await imported(stepped, db)
    async with arranged_by_owner(db):  # the public role can't read jobs at all
        job_id = await db.scalar(select(DirectoryImportJob.id))
    mesa = await by_unitid(db, MESA)
    clients = {
        "member": await make_client(member),
        "admin's public session only": await make_client(admin, staff_session=False),
        "moderator": await step_up(await make_client(moderator), moderator),
        "admin": await make_client(admin),
    }
    for method, template, body, least in ENDPOINTS:
        path = API + template.format(run=run_id, u=mesa.id, job=job_id)
        for who, client in clients.items():
            response = await client.request(method, path, json=body)
            if who in ("member", "admin's public session only"):
                assert response.status_code == 401, (who, path, response.text)
                assert code(response) == "staff_sign_in_required"
            elif who == "moderator":
                assert response.status_code == 403, (who, path, response.text)
            elif least == "step-up":
                assert response.status_code == 403, (who, path, response.text)
                assert code(response) == "reauth_required"
            else:
                assert response.status_code == 200, (who, path, response.text)
    # Uploads too: a moderator can't even preview, and applying needs a fresh passkey check.
    assert (await dry_run(clients["moderator"])).status_code == 403
    reviewed = await dry_run(clients["admin"])
    assert reviewed.status_code == 201
    assert code(await apply(clients["admin"], reviewed.json()["id"])) == "reauth_required"


async def test_an_actor_named_in_the_request_is_ignored(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, moderator, _ = await staff_world(db)
    client = await step_up(await make_client(moderator), moderator)
    client.cookies.set("unibridge.actor", str(admin.id))
    response = await client.post(
        f"{API}/admin/directory/imports/dry-run",
        params={
            "release": "HD2023",
            "file_name": "hd2023.csv",
            "actor_id": str(admin.id),
            "actor": str(admin.id),
        },
        content=FIXTURE.read_bytes(),
        headers={**OCTET, "X-Actor-Id": str(admin.id), "X-Staff-Role": "admin"},
    )
    assert response.status_code == 403
    assert await db.scalar(select(func.count()).select_from(DirectoryImportRun)) == 0


# --- Import, apply (a background job), rollback ----------------------------------------------


async def test_a_dry_run_changes_nothing_and_apply_needs_the_reviewed_file(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    reviewed = await dry_run(client)
    assert reviewed.status_code == 201, reviewed.text
    body = reviewed.json()
    assert body["status"] == "dry_run" and body["dry_run"] is True
    assert body["report"]["scope"]["in_scope"] == IN_SCOPE
    assert await db.scalar(select(func.count()).where(University.ipeds_unitid.is_not(None))) == 0
    assert await db.scalar(select(func.count()).select_from(EmailDomain)) == 0

    run_id = body["id"]
    assert code(await apply(client, run_id, confirm="HD2023")) == "confirmation_mismatch"
    assert code(await apply(client, run_id, content=changed_file())) == "dry_run_mismatch"
    async with arranged_by_owner(db):
        assert await db.scalar(select(func.count()).select_from(DirectoryImportJob)) == 0
    started = await apply(client, run_id)
    assert started.json()["status"] == "running" and started.json()["kind"] == "apply"
    done = await job(client, db, started)
    assert done["status"] == "succeeded" and done["requested_by_id"] == str(admin.id)
    applied = (await client.get(f"{API}/admin/directory/imports/{done['result_run_id']}")).json()
    assert applied["status"] == "applied" and applied["institutions"] == IN_SCOPE
    assert applied["published"] == 0 and applied["validated"] == 0

    # The same reviewed file again: the job fails (the dry run is stale), nothing duplicated.
    again = await job(client, db, await apply(client, run_id))
    assert again["status"] == "failed" and again["error_code"] == "dry_run_stale"
    count = select(func.count()).where(University.ipeds_unitid.is_not(None))
    assert await db.scalar(count) == IN_SCOPE
    assert (
        await db.scalar(
            select(func.count()).where(
                University.ipeds_unitid.is_not(None),
                University.publication_status != PublicationStatus.DRAFT,
            )
        )
        == 0
    )
    assert (
        await db.scalar(
            select(func.count()).where(EmailDomain.status != EmailDomainStatus.DISCOVERED)
        )
        == 0
    )
    assert (
        await db.scalar(
            select(func.count()).where(
                EmailDomainInstitution.status != DomainAssociationStatus.PROPOSED
            )
        )
        == 0
    )


async def test_rollback_is_a_job_that_needs_the_release_name(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    path = f"{API}/admin/directory/imports/{run_id}/rollback"
    wrong = await client.post(path, json={"confirm": "HD2024 (final)"})
    assert code(wrong) == "confirmation_mismatch"
    done = await job(client, db, await client.post(path, json={"confirm": RELEASE}))
    assert done["status"] == "succeeded", done
    assert done["result"]["counts"]["institutions_withdrawn"] == IN_SCOPE
    run = await db.get(DirectoryImportRun, uuid.UUID(run_id))
    assert run is not None
    await db.refresh(run)
    assert run.status is ImportRunStatus.ROLLED_BACK
    assert code(await client.post(path, json={"confirm": RELEASE})) == "import_not_applied"


async def test_one_job_at_a_time_and_an_interrupted_job_is_reported(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    reviewed = (await dry_run(client)).json()["id"]
    # A job left running by a process that stopped (no worker holds the import lock).
    async with arranged_by_owner(db):
        await db.execute(
            text(
                "INSERT INTO directory_import_jobs (id, kind, run_id, status, started_at, "
                "requested_by_id) VALUES (:id, 'apply', :run, 'running', :at, :by)"
            ),
            {
                "id": (stuck := uuid.uuid4()),
                "run": reviewed,
                "at": datetime.now(UTC) - timedelta(seconds=5),
                "by": admin.id,
            },
        )
    await db.commit()
    busy = await apply(client, reviewed)
    assert code(busy) == "import_job_running"  # within the startup grace: maybe still starting
    async with arranged_by_owner(db):
        await db.execute(
            text("UPDATE directory_import_jobs SET started_at = :at WHERE id = :id"),
            {"at": datetime.now(UTC) - timedelta(minutes=5), "id": stuck},
        )
    await db.commit()
    reported = (await client.get(f"{API}/admin/directory/jobs/{stuck}")).json()
    assert reported["status"] == "interrupted" and reported["error_code"] == "interrupted"
    # Nothing was applied, so the same dry run applies now.
    assert await db.scalar(select(func.count()).where(University.ipeds_unitid.is_not(None))) == 0
    done = await job(client, db, await apply(client, reviewed))
    assert done["status"] == "succeeded", done


# --- Review, validation and publication --------------------------------------------------------


async def test_validation_needs_a_recorded_decision_for_every_sampled_institution(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    review = (await client.get(f"{API}/admin/directory/imports/{run_id}/review")).json()
    assert review["total"] == IN_SCOPE and review["decided"] == 0 and not review["complete"]
    assert {i["unitid"] for i in review["items"]} >= {MESA}

    refused = await validate(client, run_id)
    assert code(refused) == "review_incomplete"
    assert len(refused.json()["error"]["details"]["missing"]) == IN_SCOPE
    # No shortcut: a decision for something outside the sample, or a "hold" with no reason.
    outside = await decide(client, run_id, 999999, "accept")
    assert outside.status_code == 404
    assert code(await decide(client, run_id, MESA, "hold")) == "hold_reason_required"
    assert (await decide(client, run_id, MESA, "approved-all")).status_code == 422

    items = review["items"]
    for item in items[:-1]:
        assert (await decide(client, run_id, item["unitid"], "accept")).status_code == 200
    assert code(await validate(client, run_id)) == "review_incomplete"
    last = await decide(client, run_id, items[-1]["unitid"], "accept", "Checked on College Nav")
    assert last.status_code == 200 and last.json()["reviewer_id"] == str(admin.id)
    validated = await validate(client, run_id)
    assert validated.status_code == 200 and validated.json() == {"validated": IN_SCOPE}
    assert await audited(db, "directory_review.decided") == IN_SCOPE
    assert await audited(db, "directory_import.validated") == 1


async def test_a_held_decision_keeps_the_institution_out_of_publication(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, member = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    public = await make_client(member)
    await review_all(client, run_id, hold={MESA: "Website disagrees with College Scorecard"})
    mesa = await by_unitid(db, MESA)
    assert mesa.publication_hold_reason and "College Scorecard" in mesa.publication_hold_reason
    assert code(await decide(client, run_id, MESA, "accept")) == "institution_on_hold"
    assert (await validate(client, run_id)).status_code == 200

    shown = await preview(client, run_id)
    assert shown["would_publish"] == IN_SCOPE - 1 and shown["held"] == 1
    assert shown["review_complete"] is True
    wrong = await client.post(
        f"{API}/admin/directory/imports/{run_id}/publish",
        json={"confirm": "HD2023", "preview_token": shown["preview_token"]},
    )
    assert code(wrong) == "confirmation_mismatch"
    published = await publish(client, run_id, shown["preview_token"])
    assert published.status_code == 200 and published.json() == {"published": IN_SCOPE - 1}
    mesa = await by_unitid(db, MESA)
    assert mesa.publication_status is PublicationStatus.DRAFT and not mesa.is_active
    assert (await public.get(f"{API}/universities", params={"q": "Mesa"})).json()["total"] == 0
    one = await client.post(f"{API}/admin/directory/institutions/{mesa.id}/publish")
    assert code(one) == "publication_blocked"

    # Releasing the hold reopens the decision: validation and publication wait for a new one.
    released = await client.post(
        f"{API}/admin/directory/institutions/{mesa.id}/release-hold",
        json={"reason": "The college confirmed its website"},
    )
    assert released.status_code == 200 and released.json()["publication_status"] == "draft"
    stale = await publish(client, run_id, (await preview(client, run_id))["preview_token"])
    assert code(stale) == "review_hold_released"
    assert (await decide(client, run_id, MESA, "accept", "Confirmed by the college")).is_success
    shown = await preview(client, run_id)
    assert shown["would_publish"] == 1 and shown["held"] == 0
    assert (await publish(client, run_id, shown["preview_token"])).json() == {"published": 1}
    assert (await public.get(f"{API}/universities", params={"q": "Mesa"})).json()["total"] == 1

    # Publication approves no email domain and classifies no group.
    assert (
        await db.scalar(
            select(func.count()).where(EmailDomain.status == EmailDomainStatus.APPROVED)
        )
        == 0
    )
    kinds = set(await db.scalars(select(InstitutionGroup.kind)))
    assert kinds == {InstitutionGroupKind.ORGANIZATION}


async def test_a_publication_preview_cant_be_reused_after_a_change(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    await review_all(client, run_id)
    assert (await validate(client, run_id)).status_code == 200
    old = (await preview(client, run_id))["preview_token"]
    mesa = await by_unitid(db, MESA)
    held = await client.post(
        f"{API}/admin/directory/institutions/{mesa.id}/hold", json={"reason": "New dispute"}
    )
    assert held.status_code == 200
    # The count changed and so did the token; a reviewed decision about Mesa now disagrees too.
    assert code(await publish(client, run_id, old)) in (
        "publication_preview_stale",
        "review_hold_released",
    )
    released = await client.post(
        f"{API}/admin/directory/institutions/{mesa.id}/release-hold", json={"reason": "Resolved"}
    )
    assert released.status_code == 200
    # Same candidates again, but an edit since the preview still makes it stale.
    async with arranged_by_owner(db):
        await db.execute(
            text(
                "UPDATE universities SET website_url = 'https://edited.example.edu', "
                "updated_at = now() + interval '1 second' WHERE id = :id"
            ),
            {"id": mesa.id},
        )
    await db.commit()
    assert code(await publish(client, run_id, old)) == "publication_preview_stale"
    fresh = (await preview(client, run_id))["preview_token"]
    assert (await publish(client, run_id, fresh)).json() == {"published": IN_SCOPE}


async def test_withdrawn_institutions_are_not_republished_with_their_import(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, member = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    await review_all(client, run_id)
    assert (await validate(client, run_id)).status_code == 200
    assert (await publish(client, run_id, (await preview(client, run_id))["preview_token"])).json()
    mesa = await by_unitid(db, MESA)
    withdrawn = await client.post(
        f"{API}/admin/directory/institutions/{mesa.id}/withdraw",
        json={"reason": "Reported closure under review"},
    )
    assert withdrawn.status_code == 200 and withdrawn.json()["publication_status"] == "withdrawn"
    shown = await preview(client, run_id)
    assert shown["would_publish"] == 0
    assert (await publish(client, run_id, shown["preview_token"])).json() == {"published": 0}
    mesa = await by_unitid(db, MESA)
    assert mesa.publication_status is PublicationStatus.WITHDRAWN
    public = await make_client(member)
    assert (await public.get(f"{API}/universities", params={"q": "Mesa"})).json()["total"] == 0
    assert await audited(db, "university.withdrawn") == 1


async def test_a_published_institution_appears_in_member_discovery(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, member = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    mesa = await by_unitid(db, MESA)
    student = await create_discoverable_user(db, email="mesa.student@college.edu")
    async with arranged_by_owner(db):  # a member who joined before publication (fictional)
        await create_membership(db, student, mesa)
    await db.commit()
    viewer = await make_client(member)
    path = f"{API}/universities/{mesa.id}/students"
    assert (await viewer.get(path, params={"verified_only": False})).status_code == 404

    await review_all(client, run_id)
    assert (await validate(client, run_id)).status_code == 200
    published = await publish(client, run_id, (await preview(client, run_id))["preview_token"])
    assert published.status_code == 200, published.text
    found = await viewer.get(path, params={"verified_only": False})
    assert found.status_code == 200, found.text
    assert [s["user"]["id"] for s in found.json()["items"]] == [str(student.id)]


async def test_districts_are_suggested_never_classified_until_an_admin_steps_up(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    await imported(client, db)
    mesa = await by_unitid(db, MESA)
    detail = (await client.get(f"{API}/admin/directory/institutions/{mesa.id}")).json()
    group = detail["group"]
    assert group["kind"] == "organization" and group["suggested_kind"] == "district"
    assert "District" in group["name"]

    unstepped = await make_client(admin)
    body = {"kind": "district", "reason": "Board policy names its colleges"}
    path = f"{API}/admin/institution-groups/{group['id']}"
    assert code(await unstepped.patch(path, json=body)) == "reauth_required"
    classified = await client.patch(path, json=body)
    assert classified.status_code == 200 and classified.json()["kind"] == "district"
    stored = await db.get(InstitutionGroup, uuid.UUID(group["id"]))
    assert stored is not None
    await db.refresh(stored)
    assert stored.kind is InstitutionGroupKind.DISTRICT
    assert await audited(db, "institution_group.classified") == 1


# --- Attribution and the database's own refusals ----------------------------------------------


async def test_a_reviewer_cant_record_a_decision_in_someone_elses_name(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    other = await create_user(db, role=UserRole.ADMIN, email="other.reviewer@unibridge.org")
    await db.commit()
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    assert (await decide(client, run_id, MESA, "accept")).status_code == 200
    # Directly, as the staff role in this administrator's session: the reviewer is re-stamped.
    await fresh_request(db)
    async with db.begin_nested():
        previous = await staff_context.begin(db, admin)
        await db.execute(
            text(
                "UPDATE directory_review_decisions SET reviewer_id = :other, "
                "decided_at = now() - interval '30 days', decision = 'accept' "
                "WHERE run_id = :run AND unitid = :u"
            ),
            {"other": other.id, "run": run_id, "u": MESA},
        )
        await staff_context.restore(db, previous)
    async with arranged_by_owner(db):
        record = await db.scalar(
            select(DirectoryReviewDecision)
            .where(DirectoryReviewDecision.unitid == MESA)
            .execution_options(populate_existing=True)
        )
    assert record is not None and record.reviewer_id == admin.id
    assert record.decided_at > datetime.now(UTC) - timedelta(minutes=5)
    # And nobody deletes a decision.
    with pytest.raises(DBAPIError, match=r"permission denied|rows are kept"):
        async with db.begin_nested():
            previous = await staff_context.begin(db, admin)
            await db.execute(text("DELETE FROM directory_review_decisions"))
    await db.execute(text("SET LOCAL ROLE unibridge_app"))


async def test_on_a_deployed_database_only_a_passkey_session_works(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, _, _ = await staff_world(db)
    async with arranged_by_owner(db):  # stage D2: the owner-written marker
        await db.execute(text("UPDATE unibridge_deployment SET deployed = true"))
    await db.commit()
    monkeypatch.setattr(staff_context, "_development_sessions_allowed", lambda: False)

    # The operator CLI path (no staff session) is refused, as before.
    with pytest.raises(ForbiddenError, match="staff session is required"):
        await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=admin)
    # The staff service, with a passkey session and step-up, runs the whole workflow, including
    # the background job (which re-verifies the same staff session).
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    await review_all(client, run_id)
    assert (await validate(client, run_id)).status_code == 200
    published = await publish(client, run_id, (await preview(client, run_id))["preview_token"])
    assert published.status_code == 200, published.text
    assert published.json() == {"published": IN_SCOPE}


async def test_the_database_refuses_publication_and_holds_without_a_step_up(
    db: AsyncSession, make_client: ClientFactory, staff_app: FastAPI
) -> None:
    """Even if the service's step-up check were missing, the guard reads the session itself."""
    admin, _, _ = await staff_world(db)
    stepped = await step_up(await make_client(admin), admin)
    run_id = await imported(stepped, db)
    await review_all(stepped, run_id)
    assert (await validate(stepped, run_id)).status_code == 200  # publishable but for step-up
    mesa = await by_unitid(db, MESA)
    await fresh_request(db)
    staff_app.dependency_overrides[require_admin_step_up] = require_admin
    try:
        client = await make_client(admin)  # a staff session with no fresh step-up
        for path, body in (
            (f"/admin/directory/institutions/{mesa.id}/hold", {"reason": "Disputed"}),
            (f"/admin/directory/institutions/{mesa.id}/publish", None),
        ):
            response = await client.post(API + path, json=body)
            assert response.status_code == 403, (path, response.text)
            assert code(response) == "database_refused"
    finally:
        staff_app.dependency_overrides.pop(require_admin_step_up, None)
    mesa = await by_unitid(db, MESA)
    assert mesa.publication_hold_reason is None
    assert mesa.publication_status is PublicationStatus.DRAFT


async def _as(db: AsyncSession, role: str, sql: str, params: dict[str, Any]) -> str:
    with pytest.raises(DBAPIError) as caught:
        async with db.begin_nested():
            await db.execute(text(f"SET LOCAL ROLE {role}"))
            await db.execute(text(sql), params)
    return str(caught.value.orig)


async def test_restricted_roles_cant_hold_publish_review_or_run_jobs_directly(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    run_id = await imported(await step_up(await make_client(admin), admin), db)
    mesa = await by_unitid(db, MESA)
    await fresh_request(db)
    statements = (
        "UPDATE universities SET publication_hold_reason = 'x', publication_hold_at = now() "
        "WHERE id = :id",
        "UPDATE universities SET publication_status = 'published', published_at = now(), "
        "is_active = true WHERE id = :id",
        "INSERT INTO directory_review_decisions (run_id, unitid, source_release, decision) "
        "VALUES (:run, 105154, 'HD2023 (final)', 'accept')",
        "INSERT INTO directory_import_jobs (kind, run_id, status) "
        "VALUES ('apply', :run, 'running')",
    )
    for role in ("unibridge_app", "unibridge_staff", "unibridge_mailer", "unibridge_maintenance"):
        for sql in statements:
            params = {"id": mesa.id} if ":id" in sql else {"run": run_id}
            message = await _as(db, role, sql, params)
            assert "permission denied" in message or "only" in message, (role, sql, message)


async def test_a_held_record_cant_be_published_even_by_the_owner(db: AsyncSession) -> None:
    admin = await create_user(db, role=UserRole.ADMIN, email="owner.check@unibridge.org")
    await ipeds.apply(
        db,
        FIXTURE,
        release="HD2023",
        actor=admin,
        dry_run_id=(await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=admin)).id,
    )
    mesa = await by_unitid(db, MESA)
    async with arranged_by_owner(db):
        with pytest.raises(DBAPIError, match="held_is_unpublished"):
            async with db.begin_nested():
                await db.execute(
                    text(
                        "UPDATE universities SET publication_hold_reason = 'x', "
                        "publication_hold_at = now(), publication_status = 'published', "
                        "published_at = now(), source_validated_at = now(), "
                        "source_release = 'r' WHERE id = :id"
                    ),
                    {"id": mesa.id},
                )


async def test_only_the_import_uploads_get_a_larger_body_limit(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """A real release is about 1 MB zipped (the API's default limit is 64 KB)."""
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    big = FIXTURE.read_bytes() + b"\n" * (200 * 1024)
    assert (await dry_run(client, big)).status_code != 413
    too_big = await client.post(
        f"{API}/admin/directory/institutions/{uuid.uuid4()}/hold",
        content=b'{"reason": "' + b"x" * (200 * 1024) + b'"}',
        headers={"content-type": "application/json"},
    )
    assert too_big.status_code == 413


# --- Background job reliability ---------------------------------------------------------------


async def test_a_restart_mid_import_rolls_it_back_and_the_import_can_be_retried(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The staff service stops while a job is inside its transaction (the work has written
    everything and not committed): shutdown cancels it, nothing commits, the job reads as
    interrupted, and the same dry run applies afterwards."""
    from app.api.v1 import admin_directory
    from app.services import directory_jobs

    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    reviewed = (await dry_run(client)).json()["id"]
    written = asyncio.Event()
    original = admin_directory._apply_work

    def slow_work(*args: Any) -> Any:
        work = original(*args)

        async def run(session: AsyncSession, actor: User) -> dict[str, Any]:
            result = await work(session, actor)
            written.set()
            await asyncio.sleep(60)  # still inside the job's transaction
            return result

        return run

    monkeypatch.setattr(admin_directory, "_apply_work", slow_work)
    started = await apply(client, reviewed)
    assert started.status_code == 202, started.text
    await asyncio.wait_for(written.wait(), timeout=30)
    await directory_jobs.shutdown(grace=0)  # the service stops
    await db.execute(text("SET LOCAL ROLE unibridge_app"))

    assert await db.scalar(select(func.count()).where(University.ipeds_unitid.is_not(None))) == 0
    assert await db.scalar(select(func.count()).select_from(EmailDomain)) == 0
    async with arranged_by_owner(db):
        assert await db.scalar(select(DirectoryImportJob.status)) == "running"
        await db.execute(
            text("UPDATE directory_import_jobs SET started_at = now() - interval '5 minutes'")
        )
    await db.commit()
    reported = (await client.get(f"{API}/admin/directory/jobs/{started.json()['id']}")).json()
    assert reported["status"] == "interrupted"

    monkeypatch.setattr(admin_directory, "_apply_work", original)
    done = await job(client, db, await apply(client, reviewed))
    assert done["status"] == "succeeded", done
    assert await db.scalar(select(func.count()).where(University.ipeds_unitid.is_not(None))) == (
        IN_SCOPE
    )


async def test_the_database_runs_one_import_job_at_a_time(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    reviewed = (await dry_run(client)).json()["id"]
    async with arranged_by_owner(db):
        insert = text(
            "INSERT INTO directory_import_jobs (kind, run_id, status, requested_by_id) "
            "VALUES ('apply', :run, 'running', :by)"
        )
        await db.execute(insert, {"run": reviewed, "by": admin.id})
        with pytest.raises(DBAPIError, match="uq_directory_import_jobs_running"):
            async with db.begin_nested():
                await db.execute(insert, {"run": reviewed, "by": admin.id})


async def test_a_publication_happens_once(db: AsyncSession, make_client: ClientFactory) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    await review_all(client, run_id)
    assert (await validate(client, run_id)).status_code == 200
    token = (await preview(client, run_id))["preview_token"]
    assert (await publish(client, run_id, token)).json() == {"published": IN_SCOPE}
    # The same confirmation again: the preview is stale (nothing is published twice).
    assert code(await publish(client, run_id, token)) == "publication_preview_stale"
    assert await audited(db, "directory_import.published") == 1


async def test_the_database_itself_requires_the_review_before_validation_and_publication(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """A stepped-up administrator's session writing SQL directly, bypassing the service checks."""
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    run_id = await imported(client, db)
    await fresh_request(db)

    async def as_admin(sql: str, **params: Any) -> None:
        async with db.begin_nested():
            previous = await staff_context.begin(db, admin)  # a fresh development step-up
            await db.execute(text(sql), params)
            await staff_context.restore(db, previous)

    validate_sql = (
        "UPDATE universities SET source_validated_at = now(), source_release = 'HD2023 (final)' "
        "WHERE import_run_id = :run"
    )
    with pytest.raises(DBAPIError, match="every sampled institution has a reviewer decision"):
        await as_admin(validate_sql, run=run_id)
    await db.execute(text("SET LOCAL ROLE unibridge_app"))

    # With the review complete (Mesa held), validation passes in the database too ...
    await review_all(client, run_id, hold={MESA: "Disputed website"})
    await fresh_request(db)
    await as_admin(validate_sql, run=run_id)
    # ... but releasing Mesa's hold doesn't make it publishable: its decision is still "hold".
    mesa = await by_unitid(db, MESA)
    await as_admin(
        "UPDATE universities SET publication_hold_reason = NULL WHERE id = :id", id=mesa.id
    )
    with pytest.raises(DBAPIError, match="decided to hold this institution"):
        await as_admin(
            "UPDATE universities SET publication_status = 'published', published_at = now(), "
            "is_active = true WHERE id = :id",
            id=mesa.id,
        )
    await db.execute(text("SET LOCAL ROLE unibridge_app"))
