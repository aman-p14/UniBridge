"""D2: email-domain lifecycle, evidence, associations, shared domains, append-only history,
demo-fixture isolation and member domain requests."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DomainAssociationScope,
    DomainAssociationStatus,
    DomainEvidenceKind,
    DomainRequestDecision,
    DomainRequestStatus,
    EmailDomainSource,
    EmailDomainStatus,
    InstitutionGroupKind,
    UserRole,
)
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError
from app.models.directory import InstitutionGroup
from app.models.domains import (
    DomainRequest,
    EmailDomain,
    EmailDomainEvent,
    EmailDomainEvidence,
    EmailDomainInstitution,
)
from app.models.safety import AuditLog
from app.models.university import University
from app.models.user import User
from app.services import domains, staff_context
from tests.factories import arranged_by_owner, create_university, create_user
from tests.test_production_data import env

NOW = datetime(2026, 11, 1, tzinfo=UTC)


async def admin(db: AsyncSession) -> User:
    return await create_user(db, role=UserRole.ADMIN)


async def refused(db: AsyncSession, action: Callable[[], Awaitable[Any]]) -> str:
    """Run a write that the database must refuse, inside a savepoint; return the error text."""
    with pytest.raises(DBAPIError) as caught:
        async with db.begin_nested():
            await action()
            await db.flush()
    return str(caught.value.orig)


async def reviewed_domain(
    db: AsyncSession, staff: User, name: str, university: University | None = None
) -> EmailDomain:
    domain = await domains.discover_domain(
        db,
        name,
        source=EmailDomainSource.STAFF,
        university_id=university.id if university else None,
        actor=staff,
    )
    await domains.start_review(db, domain, staff)
    return domain


async def evidence(
    db: AsyncSession,
    staff: User,
    domain: EmailDomain,
    *,
    kind: DomainEvidenceKind = DomainEvidenceKind.STUDENT_IT_DOCUMENTATION,
    university: University | None = None,
    group: InstitutionGroup | None = None,
) -> EmailDomainEvidence:
    return await domains.add_evidence(
        db,
        domain,
        staff,
        kind=kind,
        reference=f"https://it.{domain.domain}/student-email",
        captured_at=NOW,
        university_id=university.id if university else None,
        group_id=group.id if group else None,
    )


async def approved_for(
    db: AsyncSession, staff: User, name: str, university: University
) -> EmailDomain:
    domain = await reviewed_domain(db, staff, name, university)
    await evidence(db, staff, domain, university=university)
    await domains.approve_domain(db, domain, staff)
    await domains.approve_association(db, domain, university.id, staff)
    return domain


# --- Publication is not trust ---------------------------------------------------------------


async def test_discovered_and_pending_domains_are_never_accepted(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await domains.discover_domain(
        db, "College.EDU", source=EmailDomainSource.IPEDS_WEBSITE, university_id=uni.id
    )
    assert domain.domain == "college.edu" and domain.status is EmailDomainStatus.DISCOVERED
    assert await domains.accepted_domain(db, uni.id, "college.edu") is None
    await domains.start_review(db, domain, staff)
    assert await domains.accepted_domain(db, uni.id, "college.edu") is None
    assert await domains.accepted_domain_names(db, uni.id) == []


async def test_an_approved_domain_needs_an_approved_association_too(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await reviewed_domain(db, staff, "college.edu", uni)
    await evidence(db, staff, domain, university=uni)
    await domains.approve_domain(db, domain, staff)
    assert await domains.accepted_domain(db, uni.id, "college.edu") is None  # association proposed
    await domains.approve_association(db, domain, uni.id, staff)
    accepted = await domains.accepted_domain(db, uni.id, "college.edu")
    assert accepted is not None and accepted.scope is DomainAssociationScope.INSTITUTION


async def test_an_institution_can_have_several_approved_domains(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    await approved_for(db, staff, "college.edu", uni)
    await approved_for(db, staff, "student.college.edu", uni)
    assert await domains.accepted_domain_names(db, uni.id) == ["college.edu", "student.college.edu"]
    accepted = await domains.accepted_domain(db, uni.id, "student.college.edu")
    assert accepted is not None and accepted.domain == "student.college.edu"  # longest wins


# --- Evidence (PD-14) -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kind",
    [
        DomainEvidenceKind.WEBSITE_MATCH,
        DomainEvidenceKind.EDU_REGISTRATION,
        DomainEvidenceKind.DNS_MX,
    ],
)
async def test_website_registration_and_dns_never_approve(
    db: AsyncSession, kind: DomainEvidenceKind
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await reviewed_domain(db, staff, "college.edu", uni)
    row = await evidence(db, staff, domain, kind=kind, university=uni)
    assert row.qualifies is False
    with pytest.raises(ConflictError, match="institution-authored evidence"):
        await domains.approve_domain(db, domain, staff)


async def test_the_database_refuses_approval_without_evidence(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await reviewed_domain(db, staff, "college.edu", uni)

    async def approve_directly() -> None:
        domain.status = EmailDomainStatus.APPROVED
        domain.approved_at = NOW

    await staff_context.begin(db, staff)  # an administrator: the evidence rule still holds
    assert "needs institution-authored evidence" in await refused(db, approve_directly)
    await db.refresh(domain)

    async def insert_approved() -> None:
        db.add(
            EmailDomain(
                domain="other.edu",
                status=EmailDomainStatus.APPROVED,
                source=EmailDomainSource.STAFF,
                approved_at=NOW,
            )
        )

    assert "starts discovered or pending_review" in await refused(db, insert_approved)


async def test_association_evidence_must_be_about_that_institution(db: AsyncSession) -> None:
    staff = await admin(db)
    uni, other = await create_university(db, domains=()), await create_university(db, domains=())
    domain = await reviewed_domain(db, staff, "college.edu", uni)
    await evidence(db, staff, domain, university=other)  # about a different institution
    await domains.approve_domain(db, domain, staff)
    with pytest.raises(ConflictError, match="this institution"):
        await domains.approve_association(db, domain, uni.id, staff)

    async def approve_directly() -> None:
        association = await db.get(EmailDomainInstitution, (domain.id, uni.id))
        assert association is not None
        association.status = DomainAssociationStatus.APPROVED
        association.approved_at = NOW

    await staff_context.begin(db, staff)  # an administrator: the evidence rule still holds
    assert "association needs institution-authored evidence" in await refused(db, approve_directly)


async def test_superseded_evidence_no_longer_counts(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await reviewed_domain(db, staff, "college.edu", uni)
    original = await evidence(db, staff, domain, university=uni)
    assert await domains.has_qualifying_evidence(db, domain, university_id=uni.id)
    await domains.add_evidence(
        db,
        domain,
        staff,
        kind=DomainEvidenceKind.OTHER,
        reference="https://it.college.edu/archived",
        captured_at=NOW,
        university_id=uni.id,
        supersedes=original,
        summary="The page was withdrawn.",
    )
    assert not await domains.has_qualifying_evidence(db, domain, university_id=uni.id)


async def test_evidence_never_holds_email_addresses(db: AsyncSession) -> None:
    staff = await admin(db)
    domain = await reviewed_domain(db, staff, "college.edu")
    with pytest.raises(BadRequestError, match="email addresses"):
        await domains.add_evidence(
            db,
            domain,
            staff,
            kind=DomainEvidenceKind.INSTITUTIONAL_CONFIRMATION,
            reference="Email from registrar",
            captured_at=NOW,
            summary="Confirmed by jane.doe@college.edu",
        )


async def test_only_staff_review_and_only_admins_approve(db: AsyncSession) -> None:
    member = await create_user(db)
    moderator = await create_user(db, role=UserRole.MODERATOR)
    domain = await domains.discover_domain(db, "college.edu", source=EmailDomainSource.STAFF)
    with pytest.raises(ForbiddenError):
        await domains.start_review(db, domain, member)
    await domains.start_review(db, domain, moderator)
    await evidence(db, moderator, domain)
    with pytest.raises(ForbiddenError):
        await domains.approve_domain(db, domain, moderator)


# --- Lifecycle (D2-8) -------------------------------------------------------------------------


async def test_rejected_is_distinct_reopenable_and_audited(db: AsyncSession) -> None:
    staff = await admin(db)
    domain = await reviewed_domain(db, staff, "college.edu")
    with pytest.raises(BadRequestError):
        await domains.reject_domain(db, domain, staff, "  ")
    await domains.reject_domain(db, domain, staff, "Not issued to students")
    assert domain.status is EmailDomainStatus.REJECTED and domain.status_reason
    await domains.reopen_domain(db, domain, staff)
    assert domain.status is EmailDomainStatus.PENDING_REVIEW
    events = list(
        await db.scalars(
            select(EmailDomainEvent.event)
            .where(EmailDomainEvent.domain_id == domain.id)
            .order_by(EmailDomainEvent.created_at, EmailDomainEvent.id)
        )
    )
    assert [e.value for e in events] == ["discovered", "review_started", "rejected", "reopened"]
    audited = await db.scalar(
        select(func.count()).where(
            AuditLog.target_id == domain.id, AuditLog.action == "email_domain.rejected"
        )
    )
    assert audited == 1


@pytest.mark.parametrize(
    ("start", "target"),
    [
        ("discovered", "approved"),
        ("rejected", "approved"),
        ("retired", "approved"),
        ("revoked", "approved"),
        ("revoked", "retired"),
        ("retired", "pending_review"),
        ("approved", "pending_review"),
    ],
)
async def test_the_database_refuses_disallowed_transitions(
    db: AsyncSession, start: str, target: str
) -> None:
    # Reach ``start`` through allowed steps (as a demo fixture, so no evidence is needed), as
    # an administrator: this test is about the transition rules, not the role rule.
    await staff_context.begin(db, await admin(db))
    domain = EmailDomain(
        domain="college.edu",
        status=EmailDomainStatus.PENDING_REVIEW,
        source=EmailDomainSource.DEMO_SEED,
    )
    db.add(domain)
    await db.flush()
    path = {
        "discovered": [],
        "rejected": [("rejected", {"status_reason": "x"})],
        "approved": [("approved", {"approved_at": NOW})],
        "retired": [("approved", {"approved_at": NOW}), ("retired", {"retired_at": NOW})],
        "revoked": [
            ("approved", {"approved_at": NOW}),
            ("revoked", {"revoked_at": NOW, "status_reason": "x"}),
        ],
    }
    if start == "discovered":
        db.add(
            EmailDomain(
                domain="fresh.edu",
                status=EmailDomainStatus.DISCOVERED,
                source=EmailDomainSource.STAFF,
            )
        )
        await db.flush()
        domain = await db.scalar(select(EmailDomain).where(EmailDomain.domain == "fresh.edu"))
        assert domain is not None
    for status, fields in path[start]:
        sets = "".join(f", {k} = :{k}" for k in fields)  # fixed column names from this test
        await db.execute(
            text(f"UPDATE email_domains SET status = :s{sets} WHERE id = :id"),  # noqa: S608
            {"s": status, "id": domain.id, **fields},
        )

    async def move() -> None:
        await db.execute(
            text(
                "UPDATE email_domains SET status = :s, approved_at = now(), status_reason = 'x', "
                "retired_at = now(), revoked_at = now() WHERE id = :id"
            ),
            {"s": target, "id": domain.id},
        )

    assert "is not allowed" in await refused(db, move)


async def test_retiring_keeps_history_and_revoking_is_final(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await approved_for(db, staff, "college.edu", uni)
    await domains.retire_domain(db, domain, staff, "Moved to a new domain")
    assert domain.status is EmailDomainStatus.RETIRED and domain.retired_at is not None
    assert await domains.accepted_domain(db, uni.id, "college.edu") is None
    # A retired record stays; the name can be reviewed again as a new record.
    again = await domains.discover_domain(db, "college.edu", source=EmailDomainSource.STAFF)
    assert again.id != domain.id and again.status is EmailDomainStatus.DISCOVERED
    with pytest.raises(ConflictError):
        await domains.retire_domain(db, domain, staff, "again")


# --- Single-institution and shared domains (PD-3, PD-13) ------------------------------------


async def test_an_institution_domain_has_exactly_one_institution(db: AsyncSession) -> None:
    staff = await admin(db)
    a, b = await create_university(db, domains=()), await create_university(db, domains=())
    domain = await approved_for(db, staff, "college.edu", a)
    await domains.propose_association(db, domain, b.id, actor=staff)
    await evidence(db, staff, domain, university=b)
    with pytest.raises(DBAPIError, match="one institution"):
        async with db.begin_nested():
            await domains.approve_association(db, domain, b.id, staff)


async def test_a_shared_domain_serves_a_whole_group_and_nothing_else(db: AsyncSession) -> None:
    staff = await admin(db)
    district = InstitutionGroup(name="Example College District", kind=InstitutionGroupKind.DISTRICT)
    other_group = InstitutionGroup(name="Another System", kind=InstitutionGroupKind.SYSTEM)
    async with arranged_by_owner(db):  # directory data (stage C)
        db.add_all([district, other_group])
    await db.flush()
    north, south, outside = [await create_university(db, domains=()) for _ in range(3)]
    domain = await reviewed_domain(db, staff, "district.edu")
    await evidence(db, staff, domain, group=district)
    await domains.approve_domain(db, domain, staff)
    for uni in (north, south):
        await domains.propose_association(
            db,
            domain,
            uni.id,
            scope=DomainAssociationScope.SHARED,
            group_id=district.id,
            actor=staff,
        )
        await domains.approve_association(db, domain, uni.id, staff)
    for uni in (north, south):
        accepted = await domains.accepted_domain(db, uni.id, "district.edu")
        assert accepted is not None and accepted.scope is DomainAssociationScope.SHARED
        assert accepted.group_id == district.id

    # A different group, or a single-institution association, can't join a shared domain.
    await domains.propose_association(
        db,
        domain,
        outside.id,
        scope=DomainAssociationScope.SHARED,
        group_id=other_group.id,
        actor=staff,
    )
    await evidence(db, staff, domain, group=other_group)
    with pytest.raises(DBAPIError, match="one group"):
        async with db.begin_nested():
            await domains.approve_association(db, domain, outside.id, staff)


async def test_a_shared_association_needs_a_group(db: AsyncSession) -> None:
    uni = await create_university(db, domains=())
    domain = EmailDomain(
        domain="district.edu", status=EmailDomainStatus.DISCOVERED, source=EmailDomainSource.STAFF
    )
    db.add(domain)
    await db.flush()

    async def shared_without_group() -> None:
        db.add(
            EmailDomainInstitution(
                domain_id=domain.id,
                university_id=uni.id,
                scope=DomainAssociationScope.SHARED,
                status=DomainAssociationStatus.PROPOSED,
            )
        )

    assert "shared_has_group" in await refused(db, shared_without_group)


# --- Append-only evidence and events (D2-5) ---------------------------------------------------


async def test_evidence_and_events_are_append_only_in_the_database(db: AsyncSession) -> None:
    staff = await admin(db)
    domain = await reviewed_domain(db, staff, "college.edu")
    row = await evidence(db, staff, domain)
    for statement in (
        "UPDATE email_domain_evidence SET reference = 'edited' WHERE id = :id",
        "DELETE FROM email_domain_evidence WHERE id = :id",
    ):

        async def write(sql: str = statement) -> None:
            await db.execute(text(sql), {"id": row.id})

        # Two walls: no runtime role has the privilege, and the trigger stops even the owner.
        assert "permission denied" in await refused(db, write)
        async with arranged_by_owner(db):
            assert "append-only" in await refused(db, write)
    for statement in (
        "UPDATE email_domain_events SET reason = 'edited' WHERE domain_id = :id",
        "DELETE FROM email_domain_events WHERE domain_id = :id",
    ):

        async def write(sql: str = statement) -> None:
            await db.execute(text(sql), {"id": domain.id})

        assert "permission denied" in await refused(db, write)
        async with arranged_by_owner(db):
            assert "append-only" in await refused(db, write)


async def test_a_deliberate_maintenance_transaction_can_purge_history(db: AsyncSession) -> None:
    """The documented retention procedure: only the maintenance database role deletes history.
    The old per-transaction setting no longer opens anything."""
    staff = await admin(db)
    domain = await reviewed_domain(db, staff, "college.edu")

    async def purge_with_the_old_setting() -> None:
        await db.execute(text("SET LOCAL unibridge.audit_maintenance = 'on'"))
        await db.execute(
            text("DELETE FROM email_domain_events WHERE domain_id = :id"), {"id": domain.id}
        )

    assert "permission denied" in await refused(db, purge_with_the_old_setting)
    async with arranged_by_owner(db):
        assert "append-only" in await refused(db, purge_with_the_old_setting)
    async with db.begin_nested():
        await db.execute(text("SET LOCAL ROLE unibridge_maintenance"))
        await db.execute(
            text("DELETE FROM email_domain_events WHERE domain_id = :id"), {"id": domain.id}
        )
    remaining = await db.scalar(select(func.count()).where(EmailDomainEvent.domain_id == domain.id))
    assert remaining == 0


async def test_the_legacy_domain_table_is_read_only(db: AsyncSession) -> None:
    uni = await create_university(db, domains=())

    async def write() -> None:
        await db.execute(
            text(
                "INSERT INTO legacy_university_email_domains (university_id, domain) "
                "VALUES (:u, 'legacy.edu')"
            ),
            {"u": uni.id},
        )

    assert "permission denied" in await refused(db, write)
    async with arranged_by_owner(db):  # even the owner: the trigger
        assert "read-only" in await refused(db, write)


# --- Demo fixtures (D2-6) ---------------------------------------------------------------------


@pytest.mark.parametrize("environment", ["staging", "production"])
async def test_demo_fixtures_are_refused_in_deployed_environments(
    monkeypatch: pytest.MonkeyPatch, db: AsyncSession, environment: str
) -> None:
    from app.services.production_data import DemoDataRefusedError

    monkeypatch.setattr(domains, "get_settings", lambda: env(environment))
    uni = await create_university(db, domains=())
    with pytest.raises(DemoDataRefusedError):
        async with arranged_by_owner(db):  # the seed's identity
            await domains.approve_demo_fixture(db, "demo.edu", uni.id)
    assert await db.scalar(select(func.count()).where(EmailDomain.domain == "demo.edu")) == 0


async def test_demo_fixtures_work_locally_and_are_marked(db: AsyncSession) -> None:
    uni = await create_university(db, domains=())
    async with arranged_by_owner(db):  # the seed's identity
        domain = await domains.approve_demo_fixture(db, "demo.edu", uni.id)
    assert (
        domain.source is EmailDomainSource.DEMO_SEED and domain.status is EmailDomainStatus.APPROVED
    )
    assert await domains.accepted_domain(db, uni.id, "demo.edu") is not None


async def test_a_reviewed_domain_is_never_turned_into_a_fixture(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await reviewed_domain(db, staff, "college.edu", uni)
    async with arranged_by_owner(db):  # the seed's identity
        result = await domains.approve_demo_fixture(db, "college.edu", uni.id)
    assert (
        result.source is EmailDomainSource.STAFF
        and result.status is EmailDomainStatus.PENDING_REVIEW
    )

    async def relabel() -> None:
        await db.execute(text("SET LOCAL ROLE unibridge_staff"))  # the public role can't update
        domain.source = EmailDomainSource.DEMO_SEED

    assert "only changes from legacy to demo_seed" in await refused(db, relabel)


# --- Member requests ----------------------------------------------------------------------------


async def test_a_member_request_stores_only_the_domain_and_trusts_nothing(db: AsyncSession) -> None:
    user = await create_user(db)
    uni = await create_university(db, domains=())
    request = await domains.request_domain(db, user, uni.id, "Students.College.edu")
    assert request.domain == "students.college.edu" and request.status is DomainRequestStatus.OPEN
    columns = set(DomainRequest.__table__.columns.keys())
    assert not {"email", "address", "note", "message"} & columns
    domain = await db.get(EmailDomain, request.email_domain_id)
    assert domain is not None and domain.status is EmailDomainStatus.DISCOVERED
    assert await domains.accepted_domain(db, uni.id, "students.college.edu") is None
    # Asking again returns the same open request.
    assert (await domains.request_domain(db, user, uni.id, "students.college.edu")).id == request.id


@pytest.mark.parametrize(
    "domain", ["gmail.com", "outlook.com", "edu.us", "k12.tx.us", "not a domain", "x@college.edu"]
)
async def test_consumer_providers_and_public_suffixes_are_refused(
    db: AsyncSession, domain: str
) -> None:
    user = await create_user(db)
    uni = await create_university(db, domains=())
    with pytest.raises(BadRequestError):
        await domains.request_domain(db, user, uni.id, domain)


async def test_deciding_a_request_is_staff_only_and_audited(db: AsyncSession) -> None:
    user, staff = await create_user(db), await admin(db)
    uni = await create_university(db, domains=())
    request = await domains.request_domain(db, user, uni.id, "college.edu")
    with pytest.raises(ForbiddenError):
        await domains.decide_domain_request(
            db, request, user, accepted=True, decision=DomainRequestDecision.APPROVED
        )
    await domains.decide_domain_request(
        db, request, staff, accepted=False, decision=DomainRequestDecision.NOT_INSTITUTIONAL
    )
    assert request.status is DomainRequestStatus.DECLINED and request.decided_at is not None
    with pytest.raises(ConflictError):
        await domains.decide_domain_request(
            db, request, staff, accepted=True, decision=DomainRequestDecision.APPROVED
        )


# --- Demo fixtures can't be used in deployed databases (Decision 1) ---------------------------


async def deployed_connection(db: AsyncSession) -> None:
    """Stage D2: deployed is the owner-written marker (no session setting decides it). Marks this
    test's database deployed (rolled back with the test), then writes with the staff credential,
    which may update domains (the public role may only insert them)."""
    async with arranged_by_owner(db):
        await db.execute(text("UPDATE unibridge_deployment SET deployed = true"))
    await db.execute(text("SET LOCAL ROLE unibridge_staff"))


async def test_deployed_connections_refuse_every_demo_fixture_write(db: AsyncSession) -> None:
    uni = await create_university(db, domains=())
    pending = EmailDomain(
        domain="pending-demo.edu",
        status=EmailDomainStatus.PENDING_REVIEW,
        source=EmailDomainSource.LEGACY,
    )
    db.add(pending)
    await db.flush()

    async def insert_fixture() -> None:
        await deployed_connection(db)
        db.add(
            EmailDomain(
                domain="forged.edu",
                status=EmailDomainStatus.APPROVED,
                source=EmailDomainSource.DEMO_SEED,
                approved_at=NOW,
            )
        )

    async def relabel_and_approve() -> None:
        await deployed_connection(db)
        pending.source = EmailDomainSource.DEMO_SEED
        pending.status = EmailDomainStatus.APPROVED
        pending.approved_at = NOW

    for action in (insert_fixture, relabel_and_approve):
        assert "not allowed in a deployed database" in await refused(db, action)
        await db.refresh(pending)

    # An existing fixture's association can't be approved without evidence there either.
    async with arranged_by_owner(db):  # the seed's identity
        fixture = await domains.approve_demo_fixture(db, "fixture.edu", uni.id)
    other = await create_university(db, domains=())
    staff = await admin(db)

    async def link_without_evidence() -> None:
        # Even an administrator, in a deployed database, needs evidence for a fixture's link.
        # (The session opens first: a deployed database refuses development sessions.)
        await staff_context.begin(db, staff)
        await deployed_connection(db)
        db.add(
            EmailDomainInstitution(
                domain_id=fixture.id,
                university_id=other.id,
                scope=DomainAssociationScope.INSTITUTION,
                status=DomainAssociationStatus.PROPOSED,
            )
        )
        await db.flush()
        association = await db.get(EmailDomainInstitution, (fixture.id, other.id))
        assert association is not None
        association.status = DomainAssociationStatus.APPROVED
        association.approved_at = NOW

    assert "needs institution-authored evidence" in await refused(db, link_without_evidence)


@pytest.mark.parametrize("environment", ["staging", "production"])
async def test_a_fixture_never_verifies_anyone_in_a_deployed_environment(
    monkeypatch: pytest.MonkeyPatch, db: AsyncSession, environment: str
) -> None:
    uni = await create_university(db, domains=())
    async with arranged_by_owner(db):  # e.g. a direct write
        await domains.approve_demo_fixture(db, "fixture.edu", uni.id)
    assert await domains.accepted_domain(db, uni.id, "fixture.edu") is not None
    monkeypatch.setattr(domains, "get_settings", lambda: env(environment))
    assert await domains.accepted_domain(db, uni.id, "fixture.edu") is None
    assert await domains.accepted_domain_names(db, uni.id) == []


# --- A re-reviewed domain starts from nothing (Decision 2) ------------------------------------


async def test_old_approvals_never_carry_over_to_a_new_review(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    old = await approved_for(db, staff, "college.edu", uni)
    await domains.retire_domain(db, old, staff, "Replaced")
    new = await domains.discover_domain(db, "COLLEGE.edu.", source=EmailDomainSource.STAFF)
    assert new.id != old.id and new.domain == old.domain  # same normalized name, new record
    # The old record keeps its approved association as history, but it grants nothing.
    old_link = await db.get(EmailDomainInstitution, (old.id, uni.id))
    assert old_link is not None and old_link.status is DomainAssociationStatus.APPROVED
    assert await domains.accepted_domain(db, uni.id, "college.edu") is None
    await domains.start_review(db, new, staff)
    with pytest.raises(ConflictError, match="institution-authored evidence"):
        await domains.approve_domain(db, new, staff)  # the old evidence belongs to the old record
    await evidence(db, staff, new, university=uni)
    await domains.approve_domain(db, new, staff)
    assert await domains.accepted_domain(db, uni.id, "college.edu") is None  # no link yet
    await domains.propose_association(db, new, uni.id, actor=staff)
    await domains.approve_association(db, new, uni.id, staff)
    accepted = await domains.accepted_domain(db, uni.id, "college.edu")
    assert accepted is not None and accepted.domain_id == new.id


async def test_only_one_actionable_record_per_domain(db: AsyncSession) -> None:
    db.add(
        EmailDomain(
            domain="college.edu",
            status=EmailDomainStatus.DISCOVERED,
            source=EmailDomainSource.STAFF,
        )
    )
    await db.flush()

    async def duplicate() -> None:
        db.add(
            EmailDomain(
                domain="college.edu",
                status=EmailDomainStatus.DISCOVERED,
                source=EmailDomainSource.STAFF,
            )
        )

    assert "uq_email_domains_live_domain" in await refused(db, duplicate)
