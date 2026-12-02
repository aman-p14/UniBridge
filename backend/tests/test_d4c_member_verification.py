"""D4c: member domain-review requests, verification explanations, shared-domain badges, the
verification switch and the verification notifications. Fictional data only."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import rate_limit
from app.core.config import get_settings
from app.core.enums import (
    DataSource,
    DomainAssociationScope,
    DomainRequestDecision,
    DomainRequestStatus,
    EmailDomainStatus,
    InstitutionGroupKind,
    NotificationType,
    UserRole,
    VerificationDetail,
    VerificationRecordState,
)
from app.models.directory import InstitutionGroup
from app.models.domains import DomainRequest, EmailDomain
from app.models.membership import MembershipVerification, UniversityMembership
from app.models.notification import EmailOutbox, Notification
from app.models.safety import AuditLog
from app.models.university import University
from app.models.user import User
from app.models.verification_controls import VerificationControlEvent
from app.services import admin_domains, domains, verification_controls
from app.services.user_summaries import public_affiliations
from tests.conftest import ClientFactory
from tests.factories import (
    DEFAULT_PASSWORD,
    add_domain,
    arranged_by_owner,
    create_membership,
    create_university,
    create_user,
)
from tests.helpers_universities import API, only_verification_email
from tests.test_d2_domains import admin, approved_for
from tests.test_d2_trust import legacy
from tests.test_d4a_admin_domains import stepped_up
from tests.test_verification import confirm, start

# --- helpers -------------------------------------------------------------------------------------


async def verified_member(
    db: AsyncSession,
    make_client: ClientFactory,
    university: University,
    address: str,
) -> tuple[User, UniversityMembership, httpx.AsyncClient]:
    user = await create_user(db)
    membership = await create_membership(db, user, university)
    await db.commit()
    client = await make_client(user)
    started = await start(client, membership, address)
    assert started.status_code == 201, started.text
    _, code = await only_verification_email(db, address)
    done = await confirm(client, verification_id=started.json()["verification_id"], code=code)
    assert done.status_code == 200, done.text
    return user, membership, client


async def my_membership(client: httpx.AsyncClient, membership_id: Any) -> dict[str, Any]:
    rows = (await client.get(f"{API}/memberships")).json()
    return next(row for row in rows if row["id"] == str(membership_id))


async def notices(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    return (await client.get(f"{API}/notifications")).json()["items"]


async def stored_anywhere(db: AsyncSession, needle: str) -> list[str]:
    """Every text or JSON column in the database that contains ``needle``."""
    columns = (
        await db.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND data_type IN "
                "('text', 'character varying', 'json', 'jsonb')"
            )
        )
    ).all()
    hits = []
    for table, column in columns:
        found = await db.scalar(
            # Identifiers come from information_schema, never from input.
            text(f'SELECT count(*) FROM "{table}" WHERE "{column}"::text ILIKE :needle'),  # noqa: S608
            {"needle": f"%{needle}%"},
        )
        if found:
            hits.append(f"{table}.{column}")
    return hits


async def review_request(client: httpx.AsyncClient, university: Any, domain: str) -> httpx.Response:
    return await client.post(
        f"{API}/domain-requests",
        json={"university_id": str(getattr(university, "id", university)), "domain": domain},
    )


# --- D4c-1: member domain review requests ---------------------------------------------------------


async def test_a_review_request_needs_a_signed_in_member_with_a_confirmed_email(
    db: AsyncSession, client: httpx.AsyncClient, make_client: ClientFactory
) -> None:
    uni = await create_university(db, domains=())
    unconfirmed = await create_user(db, verified=False)
    await create_membership(db, unconfirmed, uni)
    await db.commit()
    assert (await review_request(client, uni, "fictional.example.net")).status_code == 401
    refused = await review_request(await make_client(unconfirmed), uni, "fictional.example.net")
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "email_not_verified"


async def test_a_review_request_needs_the_institution_among_my_affiliations(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    mine, other = await create_university(db, domains=()), await create_university(db, domains=())
    user = await create_user(db)
    await create_membership(db, user, mine)  # self-reported, not verified: that's enough
    await db.commit()
    client = await make_client(user)
    refused = await review_request(client, other, "fictional.example.net")
    assert refused.status_code == 404
    assert refused.json()["error"]["code"] == "membership_required"
    accepted = await review_request(client, mine, "fictional.example.net")
    assert accepted.status_code == 202 and accepted.json() == {"status": "received"}


async def test_only_a_domain_is_accepted_and_no_address_is_ever_stored(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_university(db, domains=())
    user = await create_user(db)
    await create_membership(db, user, uni)
    await db.commit()
    client = await make_client(user)
    for value in (
        "casey.fennick.d4c@fictional.example.net",  # an address: refused before processing
        "gmail.com",  # consumer provider
        "not a domain",
        "com",  # public suffix
    ):
        response = await review_request(client, uni, value)
        assert response.status_code == 400, value
        body = response.json()["error"]
        assert body["code"] == "domain_not_requestable"
        assert "casey" not in str(body).lower()
    assert await stored_anywhere(db, "casey.fennick.d4c") == []
    ok = await review_request(client, uni, "  Fictional.Example.NET. ")
    assert ok.status_code == 202
    request = await db.scalar(select(DomainRequest).where(DomainRequest.user_id == user.id))
    assert request is not None and request.domain == "fictional.example.net"


async def test_the_answer_is_identical_whatever_the_review_state(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Six requests in one test: lift the per-member daily limit (tested on its own below).
    monkeypatch.setitem(rate_limit.LIMITS, "domain_request_user", rate_limit.RateLimit(50, 86400))
    staff = await admin(db)
    uni = await create_university(db, domains=())
    user = await create_user(db)
    membership = await create_membership(db, user, uni)
    # One domain in every review state.
    await approved_for(db, staff, "approved.example.net", uni)
    rejected = await domains.discover_domain(
        db, "rejected.example.net", source=domains.EmailDomainSource.STAFF, actor=staff
    )
    await domains.reject_domain(db, rejected, staff, "Fictional: not institutional")
    pending = await domains.discover_domain(
        db, "pending.example.net", source=domains.EmailDomainSource.STAFF, actor=staff
    )
    await domains.start_review(db, pending, staff)
    revoked = await approved_for(db, staff, "revoked.example.net", uni)
    await domains.revoke_domain(db, revoked, staff, "Fictional: revoked for testing")
    await db.commit()
    client = await make_client(user)
    answers = set()
    for name in (
        "new.example.net",
        "approved.example.net",
        "rejected.example.net",
        "pending.example.net",
        "revoked.example.net",
        "new.example.net",  # asked again: deduplicated, same answer
    ):
        response = await review_request(client, uni, name)
        answers.add((response.status_code, response.text, response.headers.get("content-length")))
    assert len(answers) == 1, answers
    # A request grants nothing.
    fresh = await db.scalar(
        select(UniversityMembership)
        .where(UniversityMembership.id == membership.id)
        .execution_options(populate_existing=True)
    )
    assert fresh is not None and fresh.verified_at is None and fresh.verification_state is None
    new = await domains.live_domain(db, "new.example.net")
    assert new is not None and new.status is EmailDomainStatus.DISCOVERED
    open_new = await db.scalar(
        select(func.count())
        .select_from(DomainRequest)
        .where(DomainRequest.domain == "new.example.net", DomainRequest.user_id == user.id)
    )
    assert open_new == 1


async def test_review_requests_are_rate_limited_per_member(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_university(db, domains=())
    user = await create_user(db)
    await create_membership(db, user, uni)
    await db.commit()
    client = await make_client(user)
    for n in range(5):
        assert (await review_request(client, uni, f"r{n}.example.net")).status_code == 202
    limited = await review_request(client, uni, "r5.example.net")
    assert limited.status_code == 429
    assert limited.json()["error"]["details"]["retry_after_seconds"] > 0


async def test_an_unaccepted_domain_tells_my_client_it_can_be_reviewed(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_university(db, domains=())
    user = await create_user(db)
    membership = await create_membership(db, user, uni)
    await db.commit()
    client = await make_client(user)
    refused = await start(client, membership, "casey@unknown.example.net")
    assert refused.status_code == 400
    error = refused.json()["error"]
    assert error["code"] == "domain_not_accepted"
    assert error["details"] == {"domain": "unknown.example.net", "can_request_review": True}
    consumer = (await start(client, membership, "casey@gmail.com")).json()["error"]
    assert consumer["details"]["can_request_review"] is False
    assert "casey" not in str(error["details"])


async def test_review_requests_are_erased_with_the_account(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from app.services.account_deletion import delete_account

    uni = await create_university(db, domains=())
    user = await create_user(db)
    await create_membership(db, user, uni)
    await db.commit()
    assert (
        await review_request(await make_client(user), uni, "gone.example.net")
    ).status_code == 202
    user_id = user.id
    await delete_account(db, user, password=DEFAULT_PASSWORD, delete_content=False)
    await db.commit()
    left = await db.scalar(
        select(func.count()).select_from(DomainRequest).where(DomainRequest.user_id == user_id)
    )
    assert left == 0


# --- D4c-2: the verification switch ---------------------------------------------------------------


async def test_only_stepped_up_administrators_change_the_switch(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    moderator = await create_user(db, role=UserRole.MODERATOR)
    staff = await create_user(db, role=UserRole.ADMIN)
    member = await create_user(db)
    await db.commit()
    body = {"paused": True, "reason": "Fictional: incident drill"}
    # Stage C: a member has no staff session (401); a moderator isn't an administrator (403).
    for user, refused in ((member, 401), (moderator, 403)):
        client = await make_client(user)
        assert (await client.get(f"{API}/admin/verification-switch")).status_code == refused
        assert (
            await client.post(f"{API}/admin/verification-switch", json=body)
        ).status_code == refused
    not_stepped = await make_client(staff)
    needs = await not_stepped.post(f"{API}/admin/verification-switch", json=body)
    assert needs.status_code == 403 and needs.json()["error"]["code"] == "reauth_required"
    short = await (await stepped_up(make_client, staff)).post(
        f"{API}/admin/verification-switch", json={"paused": True, "reason": "x"}
    )
    assert short.status_code == 422
    client = await stepped_up(make_client, staff)
    changed = await client.post(
        f"{API}/admin/verification-switch", json=body, headers={"X-Request-ID": "d4c-switch-1"}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["paused"] is True and changed.json()["forced"] is False
    event = await db.scalar(select(VerificationControlEvent))
    assert event is not None and event.paused and event.actor_id == staff.id
    assert event.actor_role == "admin" and event.reason == "Fictional: incident drill"
    assert event.request_id
    audit = await db.scalar(select(AuditLog).where(AuditLog.action == "verification.paused"))
    assert audit is not None and audit.actor_id == staff.id and audit.request_id


async def test_while_paused_no_code_is_sent_and_a_pending_code_cant_be_confirmed(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    await approved_for(db, staff, "paused.example.net", uni)
    user = await create_user(db)
    membership = await create_membership(db, user, uni)
    await db.commit()
    client = await make_client(user)
    started = await start(client, membership, "casey@paused.example.net")
    assert started.status_code == 201
    token, code = await only_verification_email(db, "casey@paused.example.net")
    await verification_controls.set_paused(db, staff, paused=True, reason="Fictional pause")
    await db.commit()

    assert (await client.get(f"{API}/verification/availability")).json() == {"paused": True}
    blocked = await start(client, membership, "other@paused.example.net")
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "verification_paused"
    emails = await db.scalar(
        select(func.count())
        .select_from(EmailOutbox)
        .where(EmailOutbox.to_email == "other@paused.example.net")
    )
    assert emails == 0
    by_code = await confirm(client, verification_id=started.json()["verification_id"], code=code)
    by_link = await confirm(client, token=token)
    for response in (by_code, by_link):
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "verification_paused"
    attempts = await db.scalar(
        text("SELECT attempts FROM verification_requests WHERE id = :id"),
        {"id": started.json()["verification_id"]},
    )
    assert attempts == 0  # refused before an attempt was spent

    await verification_controls.set_paused(db, staff, paused=False, reason="Fictional resume")
    await db.commit()
    resumed = await confirm(client, verification_id=started.json()["verification_id"], code=code)
    assert resumed.status_code == 200 and resumed.json()["verification_status"] == "verified"


async def test_the_switch_never_touches_existing_trust_or_staff_decisions(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await approved_for(db, staff, "kept.example.net", uni)
    await db.commit()
    _, membership, client = await verified_member(db, make_client, uni, "casey@kept.example.net")
    await verification_controls.set_paused(db, staff, paused=True, reason="Fictional pause")
    await db.commit()
    assert (await my_membership(client, membership.id))["verification_status"] == "verified"
    # Staff can still revoke while new verifications are stopped.
    assert await domains.revoke_domain(db, domain, staff, "Fictional: revoked while paused") == 1
    await db.commit()
    assert (await my_membership(client, membership.id))["verification_detail"] == "suspended"


async def test_the_environment_can_force_verification_off_but_never_on(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    staff = await admin(db)
    monkeypatch.setattr(get_settings(), "verification_force_paused", True)
    assert await verification_controls.is_paused(db) is True
    state = await verification_controls.current_state(db)
    assert state.paused and state.forced
    monkeypatch.setattr(get_settings(), "verification_force_paused", False)
    await verification_controls.set_paused(db, staff, paused=True, reason="Fictional pause")
    assert await verification_controls.is_paused(db) is True  # off stays off


async def test_an_unreadable_switch_counts_as_paused(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(_db: AsyncSession) -> None:
        raise RuntimeError("fictional database failure")

    monkeypatch.setattr(verification_controls, "_latest", broken)
    assert await verification_controls.is_paused(db) is True
    with pytest.raises(verification_controls.VerificationPausedError):
        await verification_controls.assert_open(db)


async def test_the_switch_history_is_append_only(db: AsyncSession) -> None:
    staff = await admin(db)
    await verification_controls.set_paused(db, staff, paused=True, reason="Fictional pause")
    for statement in (
        update(VerificationControlEvent).values(reason="rewritten"),
        delete(VerificationControlEvent),
    ):
        with pytest.raises(DBAPIError):
            async with db.begin_nested():
                await db.execute(statement)


async def test_only_administrators_can_set_it_in_the_service(db: AsyncSession) -> None:
    moderator = await create_user(db, role=UserRole.MODERATOR)
    with pytest.raises(verification_controls.ForbiddenError):
        await verification_controls.set_paused(db, moderator, paused=True, reason="Fictional")


# --- D4c: my verification explained -------------------------------------------------------------


async def test_each_claim_is_explained_to_its_owner_and_status_keeps_its_meaning(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await approved_for(db, staff, "explain.example.net", uni)
    await db.commit()
    user, membership, client = await verified_member(
        db, make_client, uni, "casey@explain.example.net"
    )
    row = await my_membership(client, membership.id)
    assert (row["verification_status"], row["verification_detail"]) == ("verified", "verified")
    assert row["verification_scope"] == "institution"

    await domains.revoke_domain(db, domain, staff, "Fictional: revoked")
    await db.commit()
    row = await my_membership(client, membership.id)
    assert (row["verification_status"], row["verification_detail"]) == ("unverified", "suspended")
    assert row["verification_detail_reason"] == "domain_revoked"

    record = await db.scalar(
        select(MembershipVerification).where(MembershipVerification.membership_id == membership.id)
    )
    assert record is not None
    await domains.clear_verification(db, record, staff, "Fictional: cleared")
    await db.commit()
    row = await my_membership(client, membership.id)
    assert (row["verification_status"], row["verification_detail"]) == (
        "unverified",
        "needs_reverification",
    )
    assert row["verification_detail_reason"] == "staff_cleared"
    assert row["verification_scope"] is None

    # Pending (legacy) and never verified, for another member.
    other = await create_user(db)
    other_uni = await create_university(db, domains=())
    pending_membership, _ = await legacy(db, other, other_uni, "pending.example.net")
    plain_uni = await create_university(db, domains=())
    plain = await create_membership(db, other, plain_uni, is_primary=False)
    await db.commit()
    other_client = await make_client(other)
    pending_row = await my_membership(other_client, pending_membership.id)
    assert (pending_row["verification_status"], pending_row["verification_detail"]) == (
        "unverified",
        "pending_review",
    )
    assert (await my_membership(other_client, plain.id))["verification_detail"] == "unverified"
    # Never another member's claim.
    assert str(pending_membership.id) not in (await client.get(f"{API}/memberships")).text
    assert user.id != other.id


async def test_explanations_are_only_ever_shown_to_the_owner(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await approved_for(db, staff, "private.example.net", uni)
    await db.commit()
    user, membership, _ = await verified_member(db, make_client, uni, "casey@private.example.net")
    membership.is_public = True
    await domains.revoke_domain(db, domain, staff, "Fictional: revoked")
    await db.commit()
    viewer = await make_client(await create_user(db))
    profile = await viewer.get(f"{API}/profiles/{user.id}")
    text_body = profile.text
    for leaked in ("verification_detail", "suspended", "domain_revoked", "private.example.net"):
        assert leaked not in text_body, leaked


# --- D4c-3: shared-domain badges ----------------------------------------------------------------


async def shared_world(
    db: AsyncSession, make_client: ClientFactory, source: DataSource
) -> tuple[User, UniversityMembership, httpx.AsyncClient]:
    group = InstitutionGroup(
        name="Fictional Valley District", kind=InstitutionGroupKind.DISTRICT, data_source=source
    )
    async with arranged_by_owner(db):  # directory data (stage C)
        db.add(group)
    await db.flush()
    uni = await create_university(db, domains=())
    await add_domain(
        db,
        uni,
        f"district-{source.value.replace('_', '-')}.example.net",
        scope=DomainAssociationScope.SHARED,
        group_id=group.id,
    )
    await db.commit()
    user, membership, client = await verified_member(
        db, make_client, uni, f"casey@district-{source.value.replace('_', '-')}.example.net"
    )
    membership.is_public = True
    await db.commit()
    return user, membership, client


async def test_a_shared_domain_badge_names_the_group_and_grants_no_campus_trust(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user, membership, client = await shared_world(db, make_client, DataSource.ADMIN)
    badge = (await public_affiliations(db, [user.id]))[user.id][0]
    assert badge.verified and badge.verification_scope == "shared"
    assert badge.shared_group_name == "Fictional Valley District"
    mine = await my_membership(client, membership.id)
    assert mine["verification_scope"] == "shared"
    assert mine["shared_group_name"] == "Fictional Valley District"
    fresh = await db.scalar(
        select(UniversityMembership)
        .where(UniversityMembership.id == membership.id)
        .execution_options(populate_existing=True)
    )
    from datetime import UTC, datetime

    assert fresh is not None
    assert fresh.has_trusted_verification(datetime.now(UTC))
    assert not fresh.has_campus_trusted_verification(datetime.now(UTC))


async def test_a_group_from_demo_data_is_never_named(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user, _, _ = await shared_world(db, make_client, DataSource.DEMO_SEED)
    badge = (await public_affiliations(db, [user.id]))[user.id][0]
    assert badge.verification_scope == "shared" and badge.shared_group_name is None


async def test_an_untrusted_claim_has_no_scope_on_its_badge(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await approved_for(db, staff, "scope.example.net", uni)
    await db.commit()
    user, membership, _ = await verified_member(db, make_client, uni, "casey@scope.example.net")
    membership.is_public = True
    await domains.revoke_domain(db, domain, staff, "Fictional: revoked")
    await db.commit()
    badge = (await public_affiliations(db, [user.id]))[user.id][0]
    assert not badge.verified and badge.verification_scope is None
    assert badge.shared_group_name is None and badge.verified_domain is None


# --- D4c-5 / D4-11: notifications ---------------------------------------------------------------


async def test_declined_requesters_are_told_without_learning_about_each_other(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=(), name="Fictional Ridge College")
    first, second = await create_user(db), await create_user(db)
    for user in (first, second):
        await create_membership(db, user, uni)
    await db.commit()
    for user in (first, second):
        client = await make_client(user)
        assert (await review_request(client, uni, "ridge.example.net")).status_code == 202
    await admin_domains.decide_request_group(
        db,
        staff,
        domain="ridge.example.net",
        university_id=uni.id,
        accepted=False,
        decision=DomainRequestDecision.NOT_INSTITUTIONAL,
    )
    await db.commit()
    for user, other in ((first, second), (second, first)):
        items = await notices(await make_client(user))
        decided = [i for i in items if i["type"] == "domain_request_decided"]
        assert len(decided) == 1
        notice = decided[0]
        assert (
            notice["title"] == "We couldn't confirm ridge.example.net for Fictional Ridge College"
        )
        assert notice["actor"] is None
        assert set(notice["data"]) == {"outcome", "university_id", "domain"}
        assert str(other.id) not in str(notice) and str(staff.id) not in str(notice)
        assert "not_institutional" not in str(notice)


async def test_requesters_are_told_once_when_the_domain_and_their_link_are_approved(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=(), name="Fictional Lake College")
    user = await create_user(db)
    await create_membership(db, user, uni)
    await db.commit()
    client = await make_client(user)
    assert (await review_request(client, uni, "lake.example.net")).status_code == 202
    domain = await domains.live_domain(db, "lake.example.net")
    assert domain is not None
    await domains.start_review(db, domain, staff)
    from tests.test_d2_domains import evidence

    await evidence(db, staff, domain, university=uni)
    await domains.approve_domain(db, domain, staff)
    await db.commit()
    assert [i for i in await notices(client) if i["type"] == "domain_request_decided"] == []
    await domains.approve_association(db, domain, uni.id, staff)
    await db.commit()
    told = [i for i in await notices(client) if i["type"] == "domain_request_decided"]
    assert len(told) == 1
    assert (
        told[0]["title"]
        == "You can now verify your lake.example.net email for Fictional Lake College"
    )
    assert "enrollment" in told[0]["body"]
    request = await db.scalar(
        select(DomainRequest)
        .where(DomainRequest.user_id == user.id)
        .execution_options(populate_existing=True)
    )
    assert request is not None and request.accepted_notified_domain_id == domain.id
    assert request.status is DomainRequestStatus.OPEN  # staff still decide it in the queue


async def test_suspension_restoration_and_clearance_are_explained_neutrally(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=(), name="Fictional Hill College")
    domain = await approved_for(db, staff, "hill.example.net", uni)
    await db.commit()
    _, membership, client = await verified_member(db, make_client, uni, "casey@hill.example.net")
    await domains.revoke_domain(db, domain, staff, "SECRET-STAFF-REASON revoked")
    await db.commit()
    suspended = [i for i in await notices(client) if i["type"] == "verification_suspended"]
    assert len(suspended) == 1
    assert suspended[0]["title"] == (
        "Your hill.example.net email verification for Fictional Hill College is paused"
    )
    record = await db.scalar(
        select(MembershipVerification).where(MembershipVerification.membership_id == membership.id)
    )
    assert record is not None
    await domains.clear_verification(db, record, staff, "SECRET-STAFF-REASON cleared")
    await db.commit()
    cleared = [i for i in await notices(client) if i["type"] == "verification_cleared"]
    assert len(cleared) == 1
    assert cleared[0]["title"] == "Please verify your school email for Fictional Hill College again"
    everything = str(await notices(client))
    assert "SECRET-STAFF-REASON" not in everything and str(staff.id) not in everything


async def test_a_restored_historical_verification_is_announced(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=(), name="Fictional Bay College")
    user = await create_user(db)
    membership, _ = await legacy(db, user, uni, "bay.example.net")
    await approved_for(db, staff, "bay.example.net", uni)
    await db.commit()
    client = await make_client(user)
    restored = [i for i in await notices(client) if i["type"] == "verification_restored"]
    assert len(restored) == 1
    assert restored[0]["title"] == (
        "Your bay.example.net email verification for Fictional Bay College is active again"
    )
    assert (await my_membership(client, membership.id))["verification_detail"] == "verified"


async def test_new_notification_types_are_stored(db: AsyncSession) -> None:
    user = await create_user(db)
    for type_ in (
        NotificationType.DOMAIN_REQUEST_DECIDED,
        NotificationType.VERIFICATION_SUSPENDED,
        NotificationType.VERIFICATION_RESTORED,
        NotificationType.VERIFICATION_CLEARED,
    ):
        db.add(Notification(user_id=user.id, type=type_, data={}))
    await db.flush()
    assert VerificationDetail.NEEDS_REVERIFICATION.value == "needs_reverification"
    assert VerificationRecordState.CLEARED.value == "cleared"
    assert EmailDomain.__tablename__ == "email_domains"


# --- D4c-1: declined, later approved -------------------------------------------------------------


async def _requested(
    db: AsyncSession, make_client: ClientFactory, uni: University, domain: str
) -> tuple[User, httpx.AsyncClient]:
    user = await create_user(db)
    await create_membership(db, user, uni)
    await db.commit()
    client = await make_client(user)
    assert (await review_request(client, uni, domain)).status_code == 202
    return user, client


async def test_a_declined_requester_is_told_once_when_the_link_is_later_approved(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from tests.test_d2_domains import evidence

    staff = await admin(db)
    uni = await create_university(db, domains=(), name="Fictional Glen College")
    user, client = await _requested(db, make_client, uni, "glen.example.net")
    await admin_domains.decide_request_group(
        db,
        staff,
        domain="glen.example.net",
        university_id=uni.id,
        accepted=False,
        decision=DomainRequestDecision.INSUFFICIENT_EVIDENCE,
    )
    domain = await domains.live_domain(db, "glen.example.net")
    assert domain is not None
    await domains.start_review(db, domain, staff)
    await evidence(db, staff, domain, university=uni)
    await domains.approve_domain(db, domain, staff)
    await domains.approve_association(db, domain, uni.id, staff)
    # Idempotent: telling again changes nothing.
    from app.services import verification_notices

    assert await verification_notices.domain_now_accepted(db, domain) == 0
    await db.commit()
    decided = [i for i in await notices(client) if i["type"] == "domain_request_decided"]
    assert [i["data"]["outcome"] for i in decided] == ["accepted", "declined"]
    accepted = decided[0]
    assert (
        accepted["title"]
        == "You can now verify your glen.example.net email for Fictional Glen College"
    )
    for leaked in ("declin", "insufficient", "evidence", str(staff.id)):
        assert leaked not in (accepted["title"] + (accepted["body"] or "")).lower()
    assert accepted["actor"] is None
    # Nothing is verified by this.
    mine = (await client.get(f"{API}/memberships")).json()[0]
    assert (
        mine["verification_status"] == "unverified" and mine["verification_detail"] == "unverified"
    )
    assert user.id is not None


async def test_requesters_who_left_the_institution_are_not_told(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from tests.test_d2_domains import evidence

    staff = await admin(db)
    uni = await create_university(db, domains=())
    user, client = await _requested(db, make_client, uni, "left.example.net")
    membership = await db.scalar(
        select(UniversityMembership).where(UniversityMembership.user_id == user.id)
    )
    assert membership is not None
    await db.delete(membership)
    domain = await domains.live_domain(db, "left.example.net")
    assert domain is not None
    await domains.start_review(db, domain, staff)
    await evidence(db, staff, domain, university=uni)
    await domains.approve_domain(db, domain, staff)
    await domains.approve_association(db, domain, uni.id, staff)
    await db.commit()
    assert [i for i in await notices(client) if i["type"] == "domain_request_decided"] == []


# --- D4c-2: requests for revoked domains and reconsideration -----------------------------------


async def revoked_domain(db: AsyncSession, staff: User, uni: University, name: str) -> EmailDomain:
    domain = await approved_for(db, staff, name, uni)
    await domains.revoke_domain(db, domain, staff, "Fictional: mail system compromised")
    await db.commit()
    return domain


async def test_a_request_for_a_revoked_domain_creates_nothing_actionable(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    uni = await create_university(db, domains=())
    revoked = await revoked_domain(db, staff, uni, "gone.example.net")
    user, _ = await _requested(db, make_client, uni, "gone.example.net")
    records = (
        await db.scalars(select(EmailDomain).where(EmailDomain.domain == "gone.example.net"))
    ).all()
    assert [r.id for r in records] == [revoked.id]  # no new candidate
    request = await db.scalar(select(DomainRequest).where(DomainRequest.user_id == user.id))
    assert request is not None and request.email_domain_id == revoked.id
    staff_client = await make_client(staff)
    groups = (
        await staff_client.get(f"{API}/admin/domain-requests", params={"q": "gone.example.net"})
    ).json()["items"]
    assert len(groups) == 1
    assert groups[0]["reconsideration"] is True and groups[0]["candidate_status"] == "revoked"
    assert str(user.id) not in str(groups)


async def test_staff_and_imports_cant_recreate_a_revoked_domain(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from tests.test_d2_domains import refused

    staff = await admin(db)
    moderator = await create_user(db, role=UserRole.MODERATOR)
    uni = await create_university(db, domains=())
    await revoked_domain(db, staff, uni, "gone2.example.net")
    for user in (moderator, staff):
        client = await make_client(user)
        response = await client.post(
            f"{API}/admin/email-domains", json={"domain": "gone2.example.net"}
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "domain_revoked"
    with pytest.raises(domains.ConflictError, match="must reconsider"):
        await domains.discover_domain(
            db, "gone2.example.net", source=domains.EmailDomainSource.IPEDS_WEBSITE
        )
    # The database refuses it too, without the administrator acting role (the test's outer
    # transaction still carries the role the revocation set, so clear it first).
    await db.execute(text("SELECT set_config('unibridge.actor_role', '', true)"))
    message = await refused(
        db,
        lambda: db.execute(
            text(
                "INSERT INTO email_domains (id, domain, status, source, allow_subdomains) "
                "VALUES (gen_random_uuid(), 'gone2.example.net', 'discovered', 'staff', false)"
            )
        ),
    )
    assert "reconsideration" in message


async def test_reconsideration_is_explicit_audited_and_needs_fresh_evidence(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from tests.test_d2_domains import evidence

    staff = await create_user(db, role=UserRole.ADMIN)
    moderator = await create_user(db, role=UserRole.MODERATOR)
    uni = await create_university(db, domains=())
    revoked = await revoked_domain(db, staff, uni, "back.example.net")
    await db.commit()
    user, _client = await _requested(db, make_client, uni, "back.example.net")
    path = f"{API}/admin/email-domains/{revoked.id}/reconsider"
    body = {"reason": "Fictional: the institution replaced its mail system"}
    assert (await (await make_client(moderator)).post(path, json=body)).status_code == 403
    not_stepped = await (await make_client(staff)).post(path, json=body)
    assert not_stepped.status_code == 403
    assert not_stepped.json()["error"]["code"] == "reauth_required"
    client = await stepped_up(make_client, staff)
    created = await client.post(path, json=body)
    assert created.status_code == 201, created.text
    fresh = created.json()
    assert fresh["id"] != str(revoked.id) and fresh["status"] == "pending_review"
    assert fresh["evidence"] == 0 and fresh["approved_links"] == 0
    assert [link["status"] for link in fresh["link_details"]] == ["proposed"]
    old = await db.scalar(
        select(EmailDomain)
        .where(EmailDomain.id == revoked.id)
        .execution_options(populate_existing=True)
    )
    assert old is not None and old.status is EmailDomainStatus.REVOKED  # history kept
    audit = await db.scalar(select(AuditLog).where(AuditLog.action == "email_domain.reconsidered"))
    assert audit is not None and audit.actor_id == staff.id and audit.request_id
    request = await db.scalar(
        select(DomainRequest)
        .where(DomainRequest.user_id == user.id)
        .execution_options(populate_existing=True)
    )
    assert request is not None and str(request.email_domain_id) == fresh["id"]
    # A second reconsideration of the old record is refused.
    again = await client.post(path, json=body)
    assert again.status_code == 409
    # Approval needs fresh evidence on the new record.
    approve = await client.post(f"{API}/admin/email-domains/{fresh['id']}/approve")
    assert approve.status_code == 409 and approve.json()["error"]["code"] == "evidence_required"
    new = await domains.live_domain(db, "back.example.net")
    assert new is not None
    await evidence(db, staff, new, university=uni)
    await db.commit()
    assert (
        await client.post(f"{API}/admin/email-domains/{fresh['id']}/approve")
    ).status_code == 200


async def test_reconsideration_never_restores_suspended_verifications(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from tests.test_d2_domains import evidence

    staff = await admin(db)
    uni = await create_university(db, domains=())
    domain = await approved_for(db, staff, "suspend.example.net", uni)
    await db.commit()
    _, membership, client = await verified_member(db, make_client, uni, "casey@suspend.example.net")
    await domains.revoke_domain(db, domain, staff, "Fictional: revoked")
    fresh = await domains.reconsider_domain(db, domain, staff, "Fictional: reconsidered")
    await domains.propose_association(db, fresh, uni.id, actor=staff)
    await evidence(db, staff, fresh, university=uni)
    await domains.approve_domain(db, fresh, staff)
    await domains.approve_association(db, fresh, uni.id, staff)
    await db.commit()
    row = await my_membership(client, membership.id)
    assert row["verification_detail"] == "suspended" and row["verification_status"] == "unverified"


def _head_revision() -> str:
    from alembic.script import ScriptDirectory

    from tests.test_migrations import _alembic_config

    head = ScriptDirectory.from_config(_alembic_config()).get_current_head()
    assert head is not None
    return head


HEAD_REVISION = _head_revision()


# --- Migration 0012 -----------------------------------------------------------------------------


async def test_migration_0012_downgrade_refuses_to_drop_switch_history_or_new_notices() -> None:
    from sqlalchemy import text as sql

    from tests.test_migrations import _fresh_migrated_engine, _run_alembic

    engine = await _fresh_migrated_engine()
    try:
        async with engine.begin() as conn:
            await conn.execute(
                sql(
                    "INSERT INTO verification_control_events (paused, reason) "
                    "VALUES (true, 'Fictional drill')"
                )
            )
        with pytest.raises(RuntimeError, match="verification switch history: 1"):
            async with engine.begin() as conn:
                await conn.run_sync(_run_alembic, "downgrade", "0011")
        async with engine.connect() as conn:
            assert (
                await conn.scalar(sql("SELECT version_num FROM alembic_version")) == HEAD_REVISION
            )
    finally:
        await engine.dispose()

    engine = await _fresh_migrated_engine()
    try:
        async with engine.begin() as conn:
            user_id = await conn.scalar(
                sql(
                    "INSERT INTO users (email, email_canonical, password_hash, role, status, "
                    "age_confirmed_at, terms_accepted_at) "
                    "VALUES ('n@example.net', 'n@example.net', 'x', 'user', 'active', "
                    "now(), now()) "
                    "RETURNING id"
                )
            )
            await conn.execute(
                sql(
                    "INSERT INTO notifications (user_id, type, data) "
                    "VALUES (:u, 'verification_cleared', '{}'::jsonb)"
                ),
                {"u": user_id},
            )
        with pytest.raises(RuntimeError, match="notifications of the new types: 1"):
            async with engine.begin() as conn:
                await conn.run_sync(_run_alembic, "downgrade", "0011")
        async with engine.begin() as conn:
            await conn.execute(sql("DELETE FROM notifications"))
        async with engine.begin() as conn:
            await conn.run_sync(_run_alembic, "downgrade", "0011")
        async with engine.connect() as conn:
            assert await conn.scalar(sql("SELECT version_num FROM alembic_version")) == "0011"
            assert (
                await conn.scalar(sql("SELECT to_regclass('verification_control_events')")) is None
            )
        async with engine.begin() as conn:
            await conn.run_sync(_run_alembic, "upgrade", "head")
        async with engine.connect() as conn:
            assert (
                await conn.scalar(sql("SELECT version_num FROM alembic_version")) == HEAD_REVISION
            )
    finally:
        await engine.dispose()


async def test_migration_0012_downgrade_refuses_while_a_reconsideration_exists() -> None:
    from sqlalchemy import text as sql

    from tests.test_migrations import _fresh_migrated_engine, _run_alembic

    engine = await _fresh_migrated_engine()
    try:
        async with engine.begin() as conn:
            domain_id = await conn.scalar(
                sql(
                    "INSERT INTO email_domains (id, domain, status, source, allow_subdomains) "
                    "VALUES (gen_random_uuid(), 'mig.example.net', 'discovered', 'staff', false) "
                    "RETURNING id"
                )
            )
            await conn.execute(
                sql(
                    "INSERT INTO email_domain_events (id, domain_id, event) "
                    "VALUES (gen_random_uuid(), :d, 'reconsidered')"
                ),
                {"d": domain_id},
            )
        with pytest.raises(RuntimeError, match="reconsiderations of revoked domains: 1"):
            async with engine.begin() as conn:
                await conn.run_sync(_run_alembic, "downgrade", "0011")
    finally:
        await engine.dispose()
