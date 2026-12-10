"""D4a: the staff domain-review API. Permission matrix, direct-API bypass attempts, database-level
role enforcement, evidence, transitions, audit history with request ids, immediate revocation,
aggregated requests and rediscovery."""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DomainEvidenceKind,
    EmailDomainSource,
    EmailDomainStatus,
    InstitutionGroupKind,
    UserRole,
)
from app.models import domains as domain_models
from app.models import membership as membership_models
from app.models import safety as safety_models
from app.models import staff as staff_models
from app.models import verification_proof as proof_models
from app.models.directory import InstitutionGroup
from app.models.domains import DomainRequest, EmailDomain, EmailDomainEvent
from app.models.safety import AuditLog
from app.models.university import University
from app.models.user import User
from app.services import domains, ipeds
from tests.conftest import ClientFactory
from tests.factories import arranged_by_owner, create_membership, create_university, create_user
from tests.helpers_universities import API, only_verification_email
from tests.staff import step_up as staff_step_up
from tests.test_d2_trust import legacy
from tests.test_d3_ipeds import FIXTURE
from tests.test_discovery import ids
from tests.test_verification import confirm, start

NOW = datetime.now(UTC)
BACKEND = Path(__file__).resolve().parents[1]


@dataclass
class World:
    admin: User
    moderator: User
    member: User
    university: University
    group: InstitutionGroup
    domain: EmailDomain
    record_id: Any


async def make_world(db: AsyncSession) -> World:
    admin = await create_user(db, role=UserRole.ADMIN, email="admin.staff@unibridge.org")
    moderator = await create_user(db, role=UserRole.MODERATOR, email="mod.staff@unibridge.org")
    member = await create_user(db, email="member.person@college.edu")
    university = await create_university(db, domains=())
    group = InstitutionGroup(name="Example District", kind=InstitutionGroupKind.ORGANIZATION)
    async with arranged_by_owner(db):  # directory data (stage C)
        db.add(group)
    await db.flush()
    domain = await domains.discover_domain(
        db, "college.edu", source=EmailDomainSource.STAFF, university_id=university.id, actor=admin
    )
    await domains.start_review(db, domain, admin)
    _, record = await legacy(db, await create_user(db, email="old.verifier@school.org"), university)
    await db.commit()
    return World(admin, moderator, member, university, group, domain, record.id)


async def stepped_up(make_client: ClientFactory, user: User) -> httpx.AsyncClient:
    """A staff client with a fresh passkey step-up (stage C: the real ceremony)."""
    client = await make_client(user)
    return await staff_step_up(client, user)


def evidence_body(world: World) -> dict[str, Any]:
    return {
        "kind": "student_it_documentation",
        "reference": "https://it.college.edu/student-email",
        "captured_at": NOW.isoformat(),
        "university_id": str(world.university.id),
    }


# (method, path, body, least role): moderator | admin | step-up
ENDPOINTS: list[tuple[str, str, Any, str]] = [
    ("GET", "/admin/email-domains", None, "moderator"),
    ("GET", "/admin/email-domains/{d}", None, "moderator"),
    ("GET", "/admin/email-domains/{d}/impact", None, "admin"),
    ("POST", "/admin/email-domains", {"domain": "new-college.edu"}, "moderator"),
    ("POST", "/admin/email-domains/{d}/review", None, "moderator"),
    ("POST", "/admin/email-domains/{d}/evidence", "evidence", "moderator"),
    ("POST", "/admin/email-domains/{d}/approve", None, "step-up"),
    ("POST", "/admin/email-domains/{d}/reject", {"reason": "Not student mail"}, "step-up"),
    ("POST", "/admin/email-domains/{d}/reopen", None, "step-up"),
    ("POST", "/admin/email-domains/{d}/retire", {"reason": "Replaced"}, "step-up"),
    (
        "POST",
        "/admin/email-domains/{d}/revoke",
        {"reason": "Compromised", "confirm_domain": "college.edu", "preview_token": "0" * 64},
        "step-up",
    ),
    ("POST", "/admin/email-domains/{d}/subdomains", {"allow": True}, "step-up"),
    ("POST", "/admin/email-domains/{d}/links", {"university_id": "{u}"}, "moderator"),
    ("POST", "/admin/email-domains/{d}/links/{u}/approve", None, "step-up"),
    ("POST", "/admin/email-domains/{d}/links/{u}/remove", {"reason": "Ended"}, "step-up"),
    (
        "POST",
        "/admin/email-domains/{d}/links/{u}/revoke",
        {"reason": "Wrong", "confirm_domain": "college.edu", "preview_token": "0" * 64},
        "step-up",
    ),
    ("GET", "/admin/domain-requests", None, "moderator"),
    (
        "POST",
        "/admin/domain-requests/decide",
        {
            "domain": "college.edu",
            "university_id": "{u}",
            "accepted": False,
            "decision": "not_institutional",
        },
        "moderator",
    ),
    ("GET", "/admin/verification-reviews", None, "admin"),
    ("POST", "/admin/verification-reviews/{r}/restore", None, "step-up"),
    ("POST", "/admin/verification-reviews/{r}/clear", {"reason": "Not trusted"}, "step-up"),
    ("GET", "/admin/institution-groups", None, "moderator"),
    (
        "PATCH",
        "/admin/institution-groups/{g}",
        {"kind": "district", "reason": "Checked charter"},
        "step-up",
    ),
]
RANK = {"member": 0, "moderator": 1, "admin": 2, "step-up": 3}


def fill(value: Any, world: World) -> Any:
    if value == "evidence":
        return evidence_body(world)
    if isinstance(value, dict):
        return {k: fill(v, world) for k, v in value.items()}
    if isinstance(value, str):
        return (
            value.replace("{d}", str(world.domain.id))
            .replace("{u}", str(world.university.id))
            .replace("{r}", str(world.record_id))
            .replace("{g}", str(world.group.id))
        )
    return value


@pytest.mark.parametrize(("method", "path", "body", "least"), ENDPOINTS)
@pytest.mark.parametrize("caller", ["anonymous", "member", "moderator", "admin", "step-up"])
async def test_every_endpoint_enforces_its_role(
    db: AsyncSession,
    make_client: ClientFactory,
    method: str,
    path: str,
    body: Any,
    least: str,
    caller: str,
) -> None:
    world = await make_world(db)
    if caller == "anonymous":
        client = await make_client()
    elif caller == "step-up":
        client = await stepped_up(make_client, world.admin)
    else:
        client = await make_client(
            {"member": world.member, "moderator": world.moderator, "admin": world.admin}[caller]
        )
    response = await client.request(method, f"{API}{fill(path, world)}", json=fill(body, world))
    if caller == "anonymous":
        assert response.status_code in (401, 403), response.text
    elif caller == "member":
        # Stage C: members have no staff session; the staff service answers 401.
        assert response.status_code == 401, response.text
    elif RANK[caller] < RANK[least]:
        assert response.status_code == 403, response.text
        if least == "step-up" and caller == "admin":
            assert response.json()["error"]["code"] == "reauth_required"
    else:
        assert response.status_code not in (401, 403), response.text


# --- Direct-API bypass attempts --------------------------------------------------------------


async def test_even_a_stepped_up_admin_cannot_approve_without_evidence(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    client = await stepped_up(make_client, world.admin)
    response = await client.post(f"{API}/admin/email-domains/{world.domain.id}/approve")
    assert response.status_code == 409 and response.json()["error"]["code"] == "evidence_required"
    # Evidence about another institution doesn't approve this link either.
    other = await create_university(db, domains=())
    await db.commit()
    body = {**evidence_body(world), "university_id": str(other.id)}
    assert (
        await client.post(f"{API}/admin/email-domains/{world.domain.id}/evidence", json=body)
    ).status_code == 201
    assert (
        await client.post(f"{API}/admin/email-domains/{world.domain.id}/approve")
    ).status_code == 200
    link = await client.post(
        f"{API}/admin/email-domains/{world.domain.id}/links/{world.university.id}/approve"
    )
    assert link.status_code == 409 and "this institution" in link.json()["error"]["message"]


async def test_forged_fields_cannot_mix_scopes_or_skip_groups(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    client = await make_client(world.moderator)
    other = await create_university(db, domains=())
    await db.commit()
    # A shared link without a group is refused (database constraint), not silently accepted.
    with pytest.raises(DBAPIError):
        await client.post(
            f"{API}/admin/email-domains/{world.domain.id}/links",
            json={"university_id": str(other.id), "scope": "shared"},
        )


async def test_evidence_with_an_address_or_for_another_domain_is_refused(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    client = await make_client(world.moderator)
    body = {**evidence_body(world), "summary": "Confirmed by jane@college.edu"}
    response = await client.post(f"{API}/admin/email-domains/{world.domain.id}/evidence", json=body)
    assert response.status_code == 400 and "addresses" in response.json()["error"]["message"]
    elsewhere = await domains.discover_domain(
        db, "other.edu", source=EmailDomainSource.STAFF, actor=world.admin
    )
    await domains.start_review(db, elsewhere, world.admin)
    row = await domains.add_evidence(
        db,
        elsewhere,
        world.admin,
        kind=DomainEvidenceKind.OTHER,
        reference="https://x.edu/a",
        captured_at=NOW,
    )
    await db.commit()
    body = {**evidence_body(world), "supersedes_id": str(row.id)}
    response = await client.post(f"{API}/admin/email-domains/{world.domain.id}/evidence", json=body)
    assert response.status_code == 404


# --- The database layer (D4-2) ----------------------------------------------------------------


async def refused(db: AsyncSession, sql: str, params: dict[str, Any], role: str | None) -> str:
    """The trigger's refusal, for the staff credential without a session. (The public role is
    refused before any trigger runs: stage D3 leaves it INSERT only on domains and links.)"""
    with pytest.raises(DBAPIError):
        async with db.begin_nested():
            await db.execute(text(sql), params)
    with pytest.raises(DBAPIError) as caught:
        async with db.begin_nested():
            # No session: forget the staff contexts this test's setup opened.
            await db.execute(text("SET LOCAL ROLE unibridge_owner"))
            await db.execute(text("DELETE FROM staff_action_contexts"))
            await db.execute(text("SET LOCAL ROLE unibridge_staff"))
            if role is not None:
                await db.execute(
                    text("SELECT set_config('unibridge.actor_role', :r, true)"), {"r": role}
                )
            await db.execute(text(sql), params)
    return str(caught.value.orig)


@pytest.mark.parametrize("role", ["", "moderator", "user", "system", "seed-on-deployed"])
async def test_the_database_refuses_trust_decisions_without_an_admin_acting_role(
    db: AsyncSession, role: str
) -> None:
    world = await make_world(db)
    await domains.add_evidence(
        db,
        world.domain,
        world.admin,
        kind=DomainEvidenceKind.STUDENT_IT_DOCUMENTATION,
        reference="https://it.college.edu",
        captured_at=NOW,
        university_id=world.university.id,
    )
    actual_role = role
    if role == "seed-on-deployed":
        async with arranged_by_owner(db):  # stage D2: the owner-written marker
            await db.execute(text("UPDATE unibridge_deployment SET deployed = true"))
        actual_role = "seed"
    message = await refused(
        db,
        "UPDATE email_domains SET status = 'approved', approved_at = now() WHERE id = :id",
        {"id": world.domain.id},
        actual_role,
    )
    assert "only an administrator" in message
    message = await refused(
        db,
        "UPDATE membership_verifications SET state = 'trusted' WHERE id = :id",
        {"id": world.record_id},
        actual_role,
    )
    assert "only an administrator" in message


async def test_a_connection_that_never_set_a_role_is_not_an_administrator() -> None:
    """Regression: an unset role must refuse, not slip through as NULL (found in D4a testing)."""
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from tests.conftest import TEST_DATABASE_URL

    fresh = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)  # a brand-new connection
    try:
        async with fresh.connect() as conn:
            assert (
                await conn.scalar(text("SELECT current_setting('unibridge.actor_role', true)"))
                is None
            )
            assert await conn.scalar(text("SELECT unibridge_actor_may_decide_trust()")) is False
    finally:
        await fresh.dispose()


async def test_a_member_superseding_their_own_record_is_still_allowed(db: AsyncSession) -> None:
    world = await make_world(db)
    async with db.begin_nested():
        await db.execute(text("SELECT set_config('unibridge.actor_role', 'user', true)"))
        await db.execute(
            text("UPDATE membership_verifications SET state = 'superseded' WHERE id = :id"),
            {"id": world.record_id},
        )


async def test_new_history_records_start_trusted_by_code_flow_or_pending(db: AsyncSession) -> None:
    world = await make_world(db)
    message = await refused(
        db,
        "INSERT INTO membership_verifications (user_id, membership_id, university_id, method,"
        " domain, scope, email_hash, verified_at, state, source) SELECT user_id, membership_id,"
        " university_id, method, domain, scope, email_hash, verified_at, 'trusted',"
        " 'legacy_backfill' FROM membership_verifications WHERE id = :id",
        {"id": world.record_id},
        "admin",
    )
    # Stage D1: at runtime only a redeemed code-flow verification can be recorded at all (the
    # staff credential, without a session, is stopped even earlier by actor binding).
    assert "authenticated staff actor" in message or "only a redeemed" in message


async def test_subdomain_policy_is_fixed_outside_review(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    client = await stepped_up(make_client, world.admin)
    assert (
        await client.post(
            f"{API}/admin/email-domains/{world.domain.id}/subdomains", json={"allow": True}
        )
    ).status_code == 200
    await client.post(
        f"{API}/admin/email-domains/{world.domain.id}/evidence", json=evidence_body(world)
    )
    assert (
        await client.post(f"{API}/admin/email-domains/{world.domain.id}/approve")
    ).status_code == 200
    response = await client.post(
        f"{API}/admin/email-domains/{world.domain.id}/subdomains", json={"allow": False}
    )
    assert response.status_code == 409
    message = await refused(
        db,
        "UPDATE email_domains SET allow_subdomains = false WHERE id = :id",
        {"id": world.domain.id},
        "admin",
    )
    assert "only while a domain is pending review" in message


def _migration(name: str, filename: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, BACKEND / "alembic" / "versions" / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_0011_installs_exactly_the_model_rules() -> None:
    spec = importlib.util.spec_from_file_location(
        "m11", BACKEND / "alembic" / "versions" / "20261128_0011_staff_domain_review.py"
    )
    assert spec is not None and spec.loader is not None
    m11 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m11)
    # The security plan's 0015 replaced 0011's setting-based actor function (and the append-only
    # rule); it installs exactly the models' versions and restores 0011's on downgrade.
    m15 = _migration("m15", "20261201_0015_staff_authority.py")
    assert m15.ACTOR_FUNCTION == staff_models.ACTOR_FUNCTION
    assert m15.OLD_ACTOR_FUNCTION == m11.ACTOR_FUNCTION
    # Stage C's 0016 replaced two of 0015's functions and added the passkey ceremonies; it
    # installs exactly the models' versions and restores 0015's on downgrade.
    m16 = _migration("m16", "20261201_0016_staff_passkeys.py")
    replaced = {m16.OLD_BEGIN_FUNCTION, m16.OLD_USER_GUARD_FUNCTION}
    assert replaced <= set(m15.FUNCTIONS)
    assert m16.BEGIN_FUNCTION == staff_models.STAFF_BEGIN_FUNCTION
    assert m16.USER_GUARD_FUNCTION == staff_models.USER_GUARD_FUNCTION
    current = (
        staff_models.STAFF_BEGIN_FUNCTION,
        staff_models.USER_GUARD_FUNCTION,
        staff_models.MEMBERSHIP_TRUST_FUNCTION,
    )
    m17_replaced = _migration("m17r", "20261202_0017_protected_verification.py")
    assert [
        f
        for f in m15.FUNCTIONS
        if f not in replaced and f != m17_replaced.OLD_MEMBERSHIP_TRUST_FUNCTION
    ] == [f for f in staff_models.FUNCTIONS if f not in current]
    # Stage D's 0017 replaced 0015's membership trust check (and its trigger) and 0016's
    # university guard; it installs the models' versions and restores the old ones on downgrade.
    m17 = _migration("m17", "20261202_0017_protected_verification.py")
    stage_c = [f for f in m16.FUNCTIONS if f != m17.OLD_UNIVERSITY_GUARD_FUNCTION]
    assert m17.OLD_UNIVERSITY_GUARD_FUNCTION in m16.FUNCTIONS
    assert stage_c == [
        f for f in staff_models.STAGE_C_FUNCTIONS if f != staff_models.UNIVERSITY_GUARD_FUNCTION
    ]
    # D5's 0018 replaced 0017's university guard (publication holds); it installs the models'
    # version and restores 0017's on downgrade.
    m18 = _migration("m18", "20261205_0018_publication_holds.py")
    assert m18.OLD_UNIVERSITY_GUARD_FUNCTION == m17.UNIVERSITY_GUARD_FUNCTION
    # 0020 replaced it again (review-enforced validation), restoring 0018's on downgrade.
    m20 = _migration("m20", "20261205_0020_review_enforced_validation.py")
    assert m20.OLD_UNIVERSITY_GUARD_FUNCTION == m18.UNIVERSITY_GUARD_FUNCTION
    # 0021 replaced it again (holds read directory runs only, so a program review never masks
    # one), restoring 0020's on downgrade, and installed the academic program guards.
    m21 = _migration("m21", "20261209_0021_academic_programs.py")
    assert m21.OLD_UNIVERSITY_GUARD_FUNCTION == m20.UNIVERSITY_GUARD_FUNCTION
    assert m21.UNIVERSITY_GUARD_FUNCTION == staff_models.UNIVERSITY_GUARD_FUNCTION
    assert (m21.PROGRAM_GUARD_FUNCTION, m21.PROGRAM_PUBLICATION_CHECK_FUNCTION) == (
        staff_models.PROGRAM_FUNCTIONS
    )
    assert m21.PROGRAM_TRIGGERS == staff_models.PROGRAM_TRIGGERS
    assert m17.OLD_MEMBERSHIP_TRUST_FUNCTION in m15.FUNCTIONS
    assert m17.MEMBERSHIP_TRUST_FUNCTION == staff_models.MEMBERSHIP_TRUST_FUNCTION
    assert m17.OLD_MEMBERSHIP_TRUST_TRIGGER in m15.TRIGGERS
    assert m17.MEMBERSHIP_TRUST_TRIGGER in staff_models.TRIGGERS
    assert [t for t in m15.TRIGGERS if t != m17.OLD_MEMBERSHIP_TRUST_TRIGGER] == [
        t for t in staff_models.TRIGGERS if t != m17.MEMBERSHIP_TRUST_TRIGGER
    ]
    assert m16.TRIGGERS == staff_models.STAGE_C_TRIGGERS
    assert (*staff_models.STAGE_D_FUNCTIONS, *proof_models.FUNCTIONS) == m17.FUNCTIONS
    assert (*staff_models.STAGE_D_TRIGGERS, *proof_models.TRIGGERS) == m17.TRIGGERS
    assert m15.APPEND_ONLY_FUNCTION == safety_models.APPEND_ONLY_FUNCTION
    # D4c's 0012 replaced the domain transition function; it must restore 0011's on downgrade.
    # Stage D's 0017 replaced it again (and 0011's association check): the deployment marker.
    m12 = _migration("m12", "20261128_0012_member_verification.py")
    assert m12.DOMAIN_TRANSITION_0011 == m11.DOMAIN_TRANSITION_0011
    assert m17.OLD_DOMAIN_TRANSITION_FUNCTION == m12.DOMAIN_TRANSITION_0012
    assert m17.DOMAIN_TRANSITION_FUNCTION == domain_models.DOMAIN_TRANSITION_FUNCTION
    assert m17.OLD_ASSOCIATION_CHECK_FUNCTION == m11.ASSOCIATION_CHECK_0011
    assert m17.ASSOCIATION_CHECK_FUNCTION == domain_models.ASSOCIATION_CHECK_FUNCTION
    # D4d's 0013 replaced the verification state function; it must restore 0011's on downgrade.
    m13 = _migration("m13", "20261129_0013_verification_lifecycle.py")
    assert m13.VERIFICATION_STATE_0013 == membership_models.VERIFICATION_STATE_FUNCTION
    assert m13.VERIFICATION_STATE_0011 == m11.VERIFICATION_STATE_FUNCTION
    assert m13.MEMBERSHIP_CLOCK_FUNCTION == membership_models.MEMBERSHIP_CLOCK_FUNCTION
    assert m17.OLD_TEST_CLOCK_FUNCTION == m13.TEST_CLOCK_FUNCTION
    assert m17.TEST_CLOCK_FUNCTION == membership_models.TEST_CLOCK_FUNCTION


# --- Lifecycle through the API, audit and request ids ------------------------------------------


async def test_decisions_are_audited_with_the_request_id(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    client = await stepped_up(make_client, world.admin)
    await client.post(
        f"{API}/admin/email-domains/{world.domain.id}/evidence", json=evidence_body(world)
    )
    response = await client.post(
        f"{API}/admin/email-domains/{world.domain.id}/reject",
        json={"reason": "Not issued to students"},
        headers={"X-Request-ID": "req-d4a-reject-0001"},
    )
    assert response.status_code == 200 and response.json()["status"] == "rejected"
    event = await db.scalar(
        select(EmailDomainEvent).where(
            EmailDomainEvent.domain_id == world.domain.id, EmailDomainEvent.event == "rejected"
        )
    )
    assert event is not None
    assert (event.actor_id, event.actor_role, event.request_id) == (
        world.admin.id,
        "admin",
        "req-d4a-reject-0001",
    )
    assert event.reason == "Not issued to students"
    assert (
        await db.scalar(
            select(func.count()).where(
                AuditLog.target_id == world.domain.id, AuditLog.action == "email_domain.rejected"
            )
        )
        == 1
    )
    detail = (await client.get(f"{API}/admin/email-domains/{world.domain.id}")).json()
    assert [e["event"] for e in detail["events"]][-1] == "rejected"
    assert detail["evidence_items"][0]["qualifies"] is True


async def test_transitions_through_the_api(db: AsyncSession, make_client: ClientFactory) -> None:
    world = await make_world(db)
    client = await stepped_up(make_client, world.admin)
    base = f"{API}/admin/email-domains/{world.domain.id}"
    assert (
        await client.post(f"{base}/retire", json={"reason": "x" * 5})
    ).status_code == 409  # not approved
    assert (
        await client.post(f"{base}/reject", json={"reason": "no"})
    ).status_code == 422  # reason too short
    assert (await client.post(f"{base}/reject", json={"reason": "Not student mail"})).json()[
        "status"
    ] == "rejected"
    assert (await client.post(f"{base}/reopen")).json()["status"] == "pending_review"
    await client.post(f"{base}/evidence", json=evidence_body(world))
    assert (await client.post(f"{base}/approve")).json()["status"] == "approved"
    assert (await client.post(f"{base}/reopen")).status_code == 409
    assert (await client.post(f"{base}/retire", json={"reason": "New domain"})).json()[
        "status"
    ] == "retired"
    token = (await client.get(f"{base}/impact")).json()["preview_token"]
    final = await client.post(
        f"{base}/revoke",
        json={"reason": "Too late", "confirm_domain": "college.edu", "preview_token": token},
    )
    assert final.status_code == 409  # retired is final


async def test_adding_an_existing_live_domain_returns_it(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    client = await make_client(world.moderator)
    response = await client.post(f"{API}/admin/email-domains", json={"domain": "College.EDU"})
    assert response.status_code == 201 and response.json()["id"] == str(world.domain.id)
    assert await db.scalar(select(func.count()).where(EmailDomain.domain == "college.edu")) == 1


# --- Revocation takes effect immediately -------------------------------------------------------


async def test_revocation_removes_trust_on_the_very_next_request(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    admin = await stepped_up(make_client, world.admin)
    base = f"{API}/admin/email-domains/{world.domain.id}"
    await admin.post(f"{base}/evidence", json=evidence_body(world))
    assert (await admin.post(f"{base}/approve")).status_code == 200
    assert (await admin.post(f"{base}/links/{world.university.id}/approve")).status_code == 200

    student = await create_user(db, preferences={"discoverable": True})
    membership = await create_membership(db, student, world.university)
    await db.commit()
    student_client = await make_client(student)
    assert (await start(student_client, membership, "student@college.edu")).status_code == 201
    token, _ = await only_verification_email(db, "student@college.edu")
    assert (await confirm(student_client, token=token)).status_code == 200

    viewer = await make_client(world.member)
    search = "/students/search"
    assert str(student.id) in await ids(viewer, search, verified_only="true")
    impact = (await admin.get(f"{base}/impact")).json()
    assert impact["live_verifications"] >= 1
    revoked = await admin.post(
        f"{base}/revoke",
        json={
            "reason": "Mail system compromised",
            "confirm_domain": "COLLEGE.edu",
            "preview_token": impact["preview_token"],
        },
    )
    assert revoked.status_code == 200 and revoked.json()["suspended"] >= 1
    assert str(student.id) not in await ids(viewer, search, verified_only="true")
    mine = (await student_client.get(f"{API}/memberships")).json()
    item = mine[0] if isinstance(mine, list) else mine["items"][0]
    assert item["verification_status"] == "unverified"
    queue = (
        await admin.get(f"{API}/admin/verification-reviews", params={"state": "suspended"})
    ).json()
    assert any(row["user_id"] == str(student.id) for row in queue["items"])
    assert all("@" not in row["domain"] for row in queue["items"])


# --- Requests: aggregated and banded (D4-12) ---------------------------------------------------


async def test_request_groups_hide_requesters_and_band_small_counts(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    for n in range(2):
        await domains.request_domain(
            db, await create_user(db, email=f"few{n}@school.org"), world.university.id, "few.edu"
        )
    for n in range(3):
        await domains.request_domain(
            db, await create_user(db, email=f"many{n}@school.org"), world.university.id, "many.edu"
        )
    await db.commit()
    client = await make_client(world.moderator)
    items = {
        row["domain"]: row
        for row in (await client.get(f"{API}/admin/domain-requests")).json()["items"]
    }
    assert items["few.edu"]["requests"] is None and items["few.edu"]["few_requests"] is True
    assert items["many.edu"]["requests"] == 3 and items["many.edu"]["few_requests"] is False
    assert not any(k in items["many.edu"] for k in ("user_id", "user_ids", "email", "requester"))
    decided = await client.post(
        f"{API}/admin/domain-requests/decide",
        json={
            "domain": "many.edu",
            "university_id": str(world.university.id),
            "accepted": False,
            "decision": "not_institutional",
        },
    )
    assert decided.json()["decided"] == 3
    assert (
        await db.scalar(
            select(func.count()).where(
                DomainRequest.domain == "many.edu", DomainRequest.status == "open"
            )
        )
        == 0
    )


# --- Groups --------------------------------------------------------------------------------------


async def test_group_classification_is_explicit_and_audited(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    client = await make_client(world.admin)
    denied = await client.patch(
        f"{API}/admin/institution-groups/{world.group.id}",
        json={"kind": "district", "reason": "Board charter"},
    )
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "reauth_required"
    await staff_step_up(client, world.admin)
    response = await client.patch(
        f"{API}/admin/institution-groups/{world.group.id}",
        json={"kind": "district", "reason": "Board charter"},
    )
    assert response.status_code == 200 and response.json()["kind"] == "district"
    assert (
        await db.scalar(
            select(func.count()).where(
                AuditLog.target_id == world.group.id,
                AuditLog.action == "institution_group.classified",
            )
        )
        == 1
    )


# --- Rediscovery (D4-10) -------------------------------------------------------------------------


async def test_only_untouched_automatic_dismissals_are_rediscovered(db: AsyncSession) -> None:
    staff = await create_user(db, role=UserRole.ADMIN, email="directory.staff@unibridge.org")
    first = await ipeds.apply(
        db,
        FIXTURE,
        release="HD2023",
        actor=staff,
        dry_run_id=(await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=staff)).id,
    )
    await ipeds.rollback(db, first, staff)
    dismissed = (
        await db.scalars(
            select(EmailDomain).where(EmailDomain.status == EmailDomainStatus.REJECTED)
        )
    ).all()
    assert dismissed and all(d.dismissed_by_import_run_id == first.id for d in dismissed)
    # Staff look at one candidate after the dismissal: it must stay dismissed.
    touched = next(d for d in dismissed if d.domain == "stanford.edu")
    await domains.add_evidence(
        db,
        touched,
        staff,
        kind=DomainEvidenceKind.OTHER,
        reference="https://it.stanford.example",
        captured_at=NOW,
    )

    second = await ipeds.apply(
        db,
        FIXTURE,
        release="HD2023",
        actor=staff,
        dry_run_id=(await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=staff)).id,
    )
    await db.refresh(touched)
    assert touched.status is EmailDomainStatus.REJECTED
    others = [d for d in dismissed if d.id != touched.id]
    for domain in others:
        await db.refresh(domain)
        assert domain.status is EmailDomainStatus.DISCOVERED  # a candidate again, never trusted
        assert domain.import_run_id == second.id and domain.dismissed_by_import_run_id is None
    events = set(
        await db.scalars(
            select(EmailDomainEvent.event).where(EmailDomainEvent.domain_id == others[0].id)
        )
    )
    assert {"discovered", "rejected", "rediscovered"} <= {e.value for e in events}  # full history
    assert (
        await db.scalar(
            select(func.count()).where(EmailDomain.status == EmailDomainStatus.APPROVED)
        )
        == 0
    )


async def test_a_staff_rejection_is_never_undone_by_an_import(db: AsyncSession) -> None:
    world = await make_world(db)
    await domains.reject_domain(db, world.domain, world.admin, "Not student mail")
    assert world.domain.dismissed_by_import_run_id is None
    message = await refused(
        db,
        "UPDATE email_domains SET status = 'discovered' WHERE id = :id",
        {"id": world.domain.id},
        "admin",
    )
    assert "can be rediscovered" in message
    assert not await domains.rediscover_domain(
        db, world.domain, world.admin, import_run_id=world.domain.id
    )


# --- D4b additions: revocation safeguards and staff institution search ------------------------


async def approved_world(
    db: AsyncSession, make_client: ClientFactory
) -> tuple[World, httpx.AsyncClient]:
    world = await make_world(db)
    admin = await stepped_up(make_client, world.admin)
    base = f"{API}/admin/email-domains/{world.domain.id}"
    await admin.post(f"{base}/evidence", json=evidence_body(world))
    assert (await admin.post(f"{base}/approve")).status_code == 200
    assert (await admin.post(f"{base}/links/{world.university.id}/approve")).status_code == 200
    return world, admin


async def test_revocation_needs_the_exact_domain_typed_back(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world, admin = await approved_world(db, make_client)
    base = f"{API}/admin/email-domains/{world.domain.id}"
    token = (await admin.get(f"{base}/impact")).json()["preview_token"]
    for typed in ("college.ed", "other.edu", "college.edu.evil"):
        response = await admin.post(
            f"{base}/revoke",
            json={"reason": "Compromised", "confirm_domain": typed, "preview_token": token},
        )
        assert (
            response.status_code == 400
            and response.json()["error"]["code"] == "confirmation_mismatch"
        )
    missing = await admin.post(
        f"{base}/revoke", json={"reason": "Compromised", "preview_token": token}
    )
    assert missing.status_code == 422
    await db.refresh(world.domain)
    assert world.domain.status is EmailDomainStatus.APPROVED


async def test_a_stale_impact_preview_is_refused(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world, admin = await approved_world(db, make_client)
    base = f"{API}/admin/email-domains/{world.domain.id}"
    stale = (await admin.get(f"{base}/impact")).json()["preview_token"]
    other = await create_university(db, domains=())  # something changes after the preview
    await db.commit()
    assert (
        await admin.post(f"{base}/links", json={"university_id": str(other.id)})
    ).status_code == 201
    response = await admin.post(
        f"{base}/revoke",
        json={"reason": "Compromised", "confirm_domain": "college.edu", "preview_token": stale},
    )
    assert (
        response.status_code == 409 and response.json()["error"]["code"] == "impact_preview_stale"
    )
    retire = await admin.post(f"{base}/retire", json={"reason": "Replaced", "preview_token": stale})
    assert retire.status_code == 409
    fresh = (await admin.get(f"{base}/impact")).json()["preview_token"]
    assert fresh != stale
    ok = await admin.post(
        f"{base}/revoke",
        json={"reason": "Compromised", "confirm_domain": "college.edu", "preview_token": fresh},
    )
    assert ok.status_code == 200


async def test_detail_flags_rediscovery_rejections_and_import_links(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    world = await make_world(db)
    client = await make_client(world.moderator)
    detail = (await client.get(f"{API}/admin/email-domains/{world.domain.id}")).json()
    assert (detail["rediscovered"], detail["previously_rejected"]) == (False, False)
    assert detail["link_details"][0]["proposed_by_import"] is False


async def test_staff_search_includes_drafts_and_the_public_search_does_not(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from app.core.enums import DataSource, PublicationStatus

    world = await make_world(db)
    draft = University(
        slug="draft-college-999999",
        name="Draft Example College",
        data_source=DataSource.OFFICIAL,
        ipeds_unitid=999999,
        is_active=False,
        publication_status=PublicationStatus.DRAFT,
    )
    async with arranged_by_owner(db):  # an imported draft (stage C: directory data)
        db.add(draft)
    await db.commit()
    staff = await make_client(world.moderator)
    found = (await staff.get(f"{API}/admin/institutions", params={"q": "Draft Example"})).json()
    assert [i["id"] for i in found["items"]] == [str(draft.id)]
    assert found["items"][0]["publication_status"] == "draft"
    fields = {
        "id",
        "name",
        "city",
        "state",
        "ipeds_unitid",
        "publication_status",
        "operating_status",
    }
    assert set(found["items"][0]) == fields
    assert (await staff.get(f"{API}/admin/institutions", params={"q": "999999"})).json()[
        "total"
    ] == 1
    published_only = await staff.get(
        f"{API}/admin/institutions", params={"q": "Draft Example", "include_drafts": "false"}
    )
    assert published_only.json()["total"] == 0
    member = await make_client(world.member)
    assert (await member.get(f"{API}/universities", params={"q": "Draft Example"})).json()[
        "total"
    ] == 0
    assert (await member.get(f"{API}/admin/institutions")).status_code == 401  # no staff session
