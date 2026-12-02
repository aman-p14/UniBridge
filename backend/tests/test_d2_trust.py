"""D2: the single trust policy, historical-verification restoration (D2-3), suspension (PD-4),
shared-domain claim limits (PD-13), community access, and API compatibility."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DomainAssociationScope,
    DomainEvidenceKind,
    EmailDomainSource,
    InstitutionGroupKind,
    MembershipRelationship,
    UserRole,
    VerificationMethod,
    VerificationRecordSource,
    VerificationRecordState,
    VerificationScope,
    VerificationState,
    VerificationStateReason,
    VerificationStatus,
)
from app.core.exceptions import ConflictError
from app.core.security import keyed_digest
from app.models.directory import InstitutionGroup
from app.models.membership import MembershipVerification, UniversityMembership
from app.models.safety import SanctionedIdentifier
from app.models.university import University
from app.models.user import User
from app.services import domains, trust
from app.services.user_summaries import build_affiliation_badge
from app.services.visibility import in_university_community
from tests.conftest import ClientFactory
from tests.factories import arranged_by_owner, create_membership, create_university, create_user
from tests.helpers_universities import API, create_utd, only_verification_email
from tests.test_d2_domains import admin, evidence, reviewed_domain
from tests.test_verification import confirm, start

NOW = datetime.now(UTC)


# --- One policy, two forms -------------------------------------------------------------------


CASES = [
    # state, scope, expired, alumni, trusted, campus-trusted
    (VerificationState.TRUSTED, VerificationScope.INSTITUTION, False, False, True, True),
    (VerificationState.TRUSTED, VerificationScope.SHARED, False, False, True, False),
    (VerificationState.TRUSTED, VerificationScope.INSTITUTION, True, False, False, False),
    # D4d-1 replaced D2's "alumni count forever": an expired claim with no relationship recorded
    # at verification (as here) earns no alumni extension, whatever the member says now.
    (VerificationState.TRUSTED, VerificationScope.INSTITUTION, True, True, False, False),
    (
        VerificationState.PENDING_DOMAIN_REVIEW,
        VerificationScope.LEGACY_UNREVIEWED,
        False,
        False,
        False,
        False,
    ),
    (
        VerificationState.PENDING_DOMAIN_REVIEW,
        VerificationScope.LEGACY_UNREVIEWED,
        True,
        True,
        False,
        False,
    ),
    (VerificationState.SUSPENDED, VerificationScope.INSTITUTION, False, False, False, False),
    (VerificationState.SUSPENDED, VerificationScope.INSTITUTION, False, True, False, False),
]


@pytest.mark.parametrize(("state", "scope", "expired", "alumni", "trusted", "campus"), CASES)
async def test_python_and_sql_forms_of_the_policy_agree(
    db: AsyncSession,
    state: VerificationState,
    scope: VerificationScope,
    expired: bool,
    alumni: bool,
    trusted: bool,
    campus: bool,
) -> None:
    user = await create_user(db)
    uni = await create_university(db)
    relationship = MembershipRelationship.ALUMNI if alumni else MembershipRelationship.ENROLLED
    membership = await create_membership(
        db,
        user,
        uni,
        relationship=relationship,
        verified=True,
        verification_state=state,
        verification_scope=scope,
    )
    if expired:
        membership.verification_expires_at = NOW - timedelta(days=1)
        await db.flush()
    assert trust.is_trusted(membership, NOW) is trusted
    assert trust.is_campus_trusted(membership, NOW) is campus
    for clause, expected in (
        (trust.trusted_clause, trusted),
        (trust.campus_trusted_clause, campus),
    ):
        sql = await db.scalar(
            select(
                exists().where(
                    UniversityMembership.id == membership.id, clause(UniversityMembership)
                )
            )
        )
        assert sql is expected


async def test_the_api_reports_pending_and_suspended_as_unverified(db: AsyncSession) -> None:
    user = await create_user(db)
    uni = await create_university(db)
    m = await create_membership(db, user, uni, verified=True)
    assert trust.verification_status(m, NOW) is VerificationStatus.VERIFIED
    for state in (VerificationState.PENDING_DOMAIN_REVIEW, VerificationState.SUSPENDED):
        m.verification_state = state
        assert trust.verification_status(m, NOW) is VerificationStatus.UNVERIFIED
        badge = build_affiliation_badge(m, uni, None, NOW)
        assert (
            badge.verified is False and badge.verified_domain is None and badge.verified_at is None
        )
    m.verification_state = VerificationState.TRUSTED
    m.verification_expires_at = NOW - timedelta(days=1)
    assert trust.verification_status(m, NOW) is VerificationStatus.EXPIRED


# --- Community access (privacy) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("state", "scope", "granted"),
    [
        (VerificationState.TRUSTED, VerificationScope.INSTITUTION, True),
        (VerificationState.TRUSTED, VerificationScope.SHARED, False),
        (VerificationState.PENDING_DOMAIN_REVIEW, VerificationScope.LEGACY_UNREVIEWED, False),
        (VerificationState.SUSPENDED, VerificationScope.INSTITUTION, False),
    ],
)
async def test_only_campus_trusted_verification_grants_community_access(
    db: AsyncSession, state: VerificationState, scope: VerificationScope, granted: bool
) -> None:
    uni = await create_university(db)
    viewer, owner = await create_user(db), await create_user(db)
    await create_membership(
        db, viewer, uni, verified=True, verification_state=state, verification_scope=scope
    )
    await create_membership(db, owner, uni)
    assert await in_university_community(db, viewer.id, owner.id) is granted


# --- Code-flow verification writes history -----------------------------------------------------


async def test_a_completed_verification_is_recorded_and_supersedes_the_previous(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    user = await create_user(db)
    membership = await create_membership(db, user, utd)
    client = await make_client(user)
    records = []
    for address in ("first@utdallas.edu", "second@utdallas.edu"):
        assert (await start(client, membership, address)).status_code == 201
        token, _ = await only_verification_email(db, address)
        assert (await confirm(client, token=token)).status_code == 200
        await db.refresh(membership)
        assert membership.verification_state is VerificationState.TRUSTED
        assert membership.verification_scope is VerificationScope.INSTITUTION
        record = await db.get(MembershipVerification, membership.current_verification_id)
        assert record is not None and record.source is VerificationRecordSource.CODE_FLOW
        assert record.email_hash == membership.verified_email_hash and "@" not in record.domain
        records.append(record.id)
    first = await db.get(MembershipVerification, records[0], populate_existing=True)
    assert first is not None and first.state is VerificationRecordState.SUPERSEDED


async def test_a_shared_domain_verifies_the_mailbox_not_the_campus(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    district = InstitutionGroup(name="Example District", kind=InstitutionGroupKind.DISTRICT)
    async with arranged_by_owner(db):  # directory data (stage C)
        db.add(district)
    await db.flush()
    campus = await create_university(db, domains=())
    domain = await reviewed_domain(db, staff, "district.edu")
    await evidence(db, staff, domain, group=district)
    await domains.approve_domain(db, domain, staff)
    await domains.propose_association(
        db,
        domain,
        campus.id,
        scope=DomainAssociationScope.SHARED,
        group_id=district.id,
        actor=staff,
    )
    await domains.approve_association(db, domain, campus.id, staff)
    await db.commit()

    user = await create_user(db)
    membership = await create_membership(db, user, campus)
    client = await make_client(user)
    assert (await start(client, membership, "me@district.edu")).status_code == 201
    token, _ = await only_verification_email(db, "me@district.edu")
    assert (await confirm(client, token=token)).status_code == 200
    await db.refresh(membership)
    assert membership.verification_scope is VerificationScope.SHARED
    assert membership.has_trusted_verification(NOW)  # the mailbox: badge shows the domain
    assert not membership.has_campus_trusted_verification(NOW)  # not this campus


# --- Historical verifications (D2-3) ----------------------------------------------------------


async def legacy(
    db: AsyncSession,
    user: User,
    university: University,
    domain: str = "college.edu",
    *,
    expired: bool = False,
    relationship: MembershipRelationship = MembershipRelationship.ENROLLED,
    address: str | None = None,
) -> tuple[UniversityMembership, MembershipVerification]:
    """A pre-D2 verification as migration 0008 leaves it: preserved, pending review."""
    verified_at = NOW - timedelta(days=400 if expired else 30)
    expires_at = verified_at + timedelta(days=365)
    email_hash = keyed_digest(address or f"{user.id}@{domain}", purpose="institutional-email")
    membership = await create_membership(db, user, university, relationship=relationship)
    record = MembershipVerification(
        user_id=user.id,
        membership_id=membership.id,
        university_id=university.id,
        method=VerificationMethod.INSTITUTIONAL_EMAIL,
        domain=domain,
        scope=VerificationScope.LEGACY_UNREVIEWED,
        email_hash=email_hash,
        verified_at=verified_at,
        expires_at=expires_at,
        state=VerificationRecordState.PENDING_DOMAIN_REVIEW,
        state_reason=VerificationStateReason.LEGACY_UNREVIEWED,
        source=VerificationRecordSource.LEGACY_BACKFILL,
    )
    async with arranged_by_owner(db):  # a migration's backfill (stage D1: owner-only)
        db.add(record)
        await db.flush()
    membership.verified_at = verified_at
    membership.verification_expires_at = expires_at
    membership.verification_method = VerificationMethod.INSTITUTIONAL_EMAIL
    membership.verified_domain = domain
    membership.verified_email_hash = email_hash
    membership.verification_state = VerificationState.PENDING_DOMAIN_REVIEW
    membership.verification_scope = VerificationScope.LEGACY_UNREVIEWED
    membership.current_verification_id = record.id
    await db.flush()
    return membership, record


async def approve(db: AsyncSession, staff: User, university: University, name: str = "college.edu"):  # type: ignore[no-untyped-def]
    domain = await reviewed_domain(db, staff, name, university)
    await evidence(db, staff, domain, university=university)
    await domains.approve_domain(db, domain, staff)
    return domain, await domains.approve_association(db, domain, university.id, staff)


async def test_a_valid_legacy_verification_is_restored_when_its_domain_is_approved(
    db: AsyncSession,
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    membership, record = await legacy(db, await create_user(db), uni)
    assert not membership.has_trusted_verification(NOW)  # pending: nothing granted
    domain, (restored, fresh) = await approve(db, staff, uni)
    assert (restored, fresh) == (1, 0)
    assert record.state is VerificationRecordState.TRUSTED and record.email_domain_id == domain.id
    assert membership.verification_state is VerificationState.TRUSTED
    assert membership.verification_scope is VerificationScope.INSTITUTION
    # verified_at, domain and hash are exactly what they were.
    assert (
        membership.verified_at == record.verified_at and membership.verified_domain == "college.edu"
    )


async def test_restoration_requires_every_condition(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    other_uni = await create_university(db, domains=())

    ok, _ = await legacy(db, await create_user(db), uni)
    expired, _ = await legacy(db, await create_user(db), uni, expired=True)
    expired_alum, _ = await legacy(
        db, await create_user(db), uni, expired=True, relationship=MembershipRelationship.ALUMNI
    )
    # The same mailbox is verified by another account (at another institution).
    shared_address = "shared.person@college.edu"
    conflicted, _ = await legacy(db, await create_user(db), uni, address=shared_address)
    await legacy(db, await create_user(db), other_uni, address=shared_address)
    # A sanctioned (banned) address.
    sanctioned, sanctioned_record = await legacy(db, await create_user(db), uni)
    db.add(
        SanctionedIdentifier(
            kind="institutional_email",
            identifier_hmac=sanctioned_record.email_hash,
            reason_code="ban",
        )
    )
    # A different domain: not part of this review at all.
    elsewhere, elsewhere_record = await legacy(db, await create_user(db), uni, domain="other.edu")
    await db.flush()

    _, (restored, fresh) = await approve(db, staff, uni)
    # D4d-1: a legacy record has no relationship recorded at verification, so an expired one is
    # never kept as a historical alumni verification: that alum must verify again too.
    assert (restored, fresh) == (1, 4)
    assert ok.verification_state is VerificationState.TRUSTED
    for membership in (expired, expired_alum, conflicted, sanctioned):
        assert membership.verification_state is VerificationState.PENDING_DOMAIN_REVIEW
        record = await db.get(MembershipVerification, membership.current_verification_id)
        assert record is not None
        assert record.state_reason is VerificationStateReason.NEEDS_FRESH_VERIFICATION
    assert elsewhere.verification_state is VerificationState.PENDING_DOMAIN_REVIEW
    assert elsewhere_record.state_reason is VerificationStateReason.LEGACY_UNREVIEWED


async def test_a_stale_history_record_is_not_restored(db: AsyncSession) -> None:
    """The record must still be the membership's current, completed claim."""
    staff = await admin(db)
    uni = await create_university(db, domains=())
    membership, _record = await legacy(db, await create_user(db), uni)
    membership.verified_email_hash = keyed_digest(
        "someone-else@college.edu", purpose="institutional-email"
    )
    await db.flush()
    _, (restored, fresh) = await approve(db, staff, uni)
    assert (restored, fresh) == (0, 1)
    assert membership.verification_state is VerificationState.PENDING_DOMAIN_REVIEW


# --- Suspension, restore and clear (PD-4) ------------------------------------------------------


async def test_revoking_a_domain_suspends_its_verifications_everywhere(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    membership, record = await legacy(db, await create_user(db), uni)
    domain, _ = await approve(db, staff, uni)
    assert membership.has_trusted_verification(NOW)
    assert await domains.revoke_domain(db, domain, staff, "Compromised mail system") == 1
    await db.refresh(membership)
    await db.refresh(record)
    assert membership.verification_state is VerificationState.SUSPENDED
    assert record.state is VerificationRecordState.SUSPENDED
    assert record.state_reason is VerificationStateReason.DOMAIN_REVOKED
    assert not membership.has_trusted_verification(NOW)
    assert membership.verified_at is not None  # history kept
    # Restoring needs an approved domain again; the revoked record is final.
    with pytest.raises(ConflictError, match="verify again"):
        await domains.restore_verification(db, record, staff)
    # D4c-2: the revoked name comes back only through an administrator's reconsideration, as a
    # new record with new evidence; approving it doesn't restore anyone by itself.
    with pytest.raises(ConflictError, match="must reconsider"):
        await reviewed_domain(db, staff, "college.edu", uni)
    fresh = await domains.reconsider_domain(db, domain, staff, "Mail system replaced")
    await domains.propose_association(db, fresh, uni.id, actor=staff)
    await evidence(db, staff, fresh, university=uni)
    await domains.approve_domain(db, fresh, staff)
    await domains.approve_association(db, fresh, uni.id, staff)
    await db.refresh(membership)
    assert membership.verification_state is VerificationState.SUSPENDED
    await domains.restore_verification(db, record, staff)
    assert membership.verification_state is VerificationState.TRUSTED
    assert record.state_reason is VerificationStateReason.STAFF_RESTORED


async def test_revoking_an_association_suspends_only_that_institution(db: AsyncSession) -> None:
    staff = await admin(db)
    district = InstitutionGroup(name="Example District", kind=InstitutionGroupKind.DISTRICT)
    async with arranged_by_owner(db):  # directory data (stage C)
        db.add(district)
    await db.flush()
    north, south = await create_university(db, domains=()), await create_university(db, domains=())
    north_m, _ = await legacy(db, await create_user(db), north, "district.edu")
    south_m, _ = await legacy(db, await create_user(db), south, "district.edu")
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
    assert north_m.verification_scope is VerificationScope.SHARED
    assert await domains.revoke_association(db, domain, north.id, staff, "Wrong district") == 1
    await db.refresh(north_m)
    await db.refresh(south_m)
    assert north_m.verification_state is VerificationState.SUSPENDED
    assert south_m.verification_state is VerificationState.TRUSTED


async def test_retiring_a_domain_suspends_nothing(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    membership, _ = await legacy(db, await create_user(db), uni)
    domain, _ = await approve(db, staff, uni)
    await domains.retire_domain(db, domain, staff, "Replaced")
    await db.refresh(membership)
    assert membership.verification_state is VerificationState.TRUSTED
    assert await domains.accepted_domain(db, uni.id, "college.edu") is None  # no renewals


async def test_clearing_keeps_history_and_frees_the_claim(db: AsyncSession) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    membership, record = await legacy(db, await create_user(db), uni)
    await domains.clear_verification(db, record, staff)
    assert record.state is VerificationRecordState.CLEARED
    assert membership.verified_at is None and membership.verification_state is None
    assert membership.verified_email_hash is None and membership.current_verification_id is None
    assert await db.get(MembershipVerification, record.id) is not None


async def test_review_actions_are_admin_only(db: AsyncSession) -> None:
    moderator = await create_user(db, role=UserRole.MODERATOR)
    uni = await create_university(db, domains=())
    _, record = await legacy(db, await create_user(db), uni)
    from app.core.exceptions import ForbiddenError

    with pytest.raises(ForbiddenError):
        await domains.clear_verification(db, record, moderator)


# --- API compatibility ------------------------------------------------------------------------


def test_the_api_contract_is_unchanged() -> None:
    """The OpenAPI documents equal the frontend's snapshots: the public API (apart from the
    development-only outbox, which the test settings enable) and, since stage C, the staff
    service. Regenerate with ``python -m app.scripts.export_openapi``."""
    from app.scripts.export_openapi import FRONTEND, specs

    for name, current in specs().items():
        snapshot = json.loads((FRONTEND / name).read_text())
        assert current["paths"] == snapshot["paths"], name
        # Subset: the test settings also enable the development-only outbox's schemas.
        schemas, expected = current["components"]["schemas"], snapshot["components"]["schemas"]
        assert {k: schemas[k] for k in expected} == expected, name


async def test_my_affiliations_keep_their_shape_for_a_pending_claim(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    uni = await create_university(db, domains=())
    await legacy(db, user, uni)
    await db.commit()
    client = await make_client(user)
    body = (await client.get(f"{API}/memberships")).json()
    item = body[0] if isinstance(body, list) else body["items"][0]
    assert item["verification_status"] == "unverified"
    # The internal trust state never leaves the server. D4-1/D4c added ``verification_scope``
    # and ``verification_detail``: a pending claim has no scope and says it's being reviewed.
    assert "verification_state" not in item
    assert item["verification_scope"] is None
    assert item["verification_detail"] == "pending_review"


async def test_an_unapproved_domain_is_refused_at_start(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await reviewed_domain(db, staff, "college.edu", uni)
    await evidence(db, staff, domain, kind=DomainEvidenceKind.WEBSITE_MATCH, university=uni)
    await db.commit()
    user = await create_user(db)
    membership = await create_membership(db, user, uni)
    client = await make_client(user)
    response = await start(client, membership, "me@college.edu")
    assert response.status_code == 400 and response.json()["error"]["code"] == "domain_not_accepted"
    assert domain.source is EmailDomainSource.STAFF


# --- Shared-domain members: institutional, not campus-specific (Decision 3) --------------------


async def shared_member(db: AsyncSession, university: University) -> User:
    from tests.helpers_profiles import make_member

    user = await make_member(db, university, verified=True)
    membership = await db.scalar(
        select(UniversityMembership).where(UniversityMembership.user_id == user.id)
    )
    assert membership is not None
    membership.verification_scope = VerificationScope.SHARED
    await db.flush()
    return user


async def test_a_shared_domain_member_is_discoverable_and_counts_as_email_verified_generally(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from tests.test_discovery import ids

    uni = await create_university(db)
    member = await shared_member(db, uni)
    viewer = await create_user(db)
    await db.commit()
    client = await make_client(viewer)
    everyone = await ids(client, "/students/search")
    assert str(member.id) in everyone  # ordinary discovery: unchanged
    # "Verified school email only" without a campus: the district mailbox counts.
    assert str(member.id) in await ids(client, "/students/search", verified_only="true")
    # Within a selected campus it doesn't: the campus is self-reported.
    in_campus = await ids(
        client, "/students/search", university_id=str(uni.id), verified_only="true"
    )
    assert str(member.id) not in in_campus
    assert str(member.id) in await ids(client, "/students/search", university_id=str(uni.id))
    # The campus's student list shows verified members by default: not this one.
    assert str(member.id) not in await ids(client, f"/universities/{uni.id}/students")


async def test_a_shared_domain_member_can_connect_like_anyone_else(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_university(db)
    member = await shared_member(db, uni)
    other = await create_user(db, preferences={"discoverable": True})
    await db.commit()
    to_member = (
        await (await make_client(other)).get(f"{API}/connections/status/{member.id}")
    ).json()
    from_member = (
        await (await make_client(member)).get(f"{API}/connections/status/{other.id}")
    ).json()
    assert to_member["can_request"] is True
    assert from_member["can_request"] is True


async def test_a_shared_domain_member_is_not_counted_or_admitted_for_a_campus(
    db: AsyncSession,
) -> None:
    from app.services.eligibility import verified_contributor_counts

    uni = await create_university(db)
    member = await shared_member(db, uni)
    owner = await create_user(db)
    await create_membership(db, owner, uni)
    assert (await verified_contributor_counts(db, NOW, [uni.id])).get(uni.id, 0) == 0
    assert await in_university_community(db, member.id, owner.id) is False


async def test_blocks_still_apply_to_shared_domain_members(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from tests.helpers_profiles import block
    from tests.test_discovery import ids

    uni = await create_university(db)
    member = await shared_member(db, uni)
    viewer = await create_user(db)
    await block(db, member, viewer)
    await db.commit()
    client = await make_client(viewer)
    assert str(member.id) not in await ids(client, "/students/search", verified_only="true")
    status = (await client.get(f"{API}/connections/status/{member.id}")).json()
    assert status["can_request"] is False


@pytest.mark.parametrize("campus_selected", [False, True])
@pytest.mark.parametrize("scope", [VerificationScope.INSTITUTION, VerificationScope.SHARED])
async def test_the_verified_filter_agrees_in_python_and_sql(
    db: AsyncSession, scope: VerificationScope, campus_selected: bool
) -> None:
    user = await create_user(db)
    uni = await create_university(db)
    membership = await create_membership(db, user, uni, verified=True, verification_scope=scope)
    python = trust.matches_verified_filter(membership, NOW, campus_selected=campus_selected)
    sql = await db.scalar(
        select(
            exists().where(
                UniversityMembership.id == membership.id,
                trust.verified_filter_clause(UniversityMembership, campus_selected=campus_selected),
            )
        )
    )
    assert python is sql is (scope is VerificationScope.INSTITUTION or not campus_selected)
