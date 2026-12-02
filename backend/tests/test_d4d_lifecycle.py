"""D4d: alumni verification and trust lifecycle. Relationship at verification, the alumni
extension (Python and SQL agree), campus isolation, retired/revoked/reconsidered domains, staff
restores, the owner's explanation, expiry notices, the review filter and migration 0013.
Fictional data only."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import exists, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    MembershipRelationship,
    NotificationType,
    VerificationRecordState,
    VerificationScope,
    VerificationState,
)
from app.core.exceptions import ConflictError
from app.models.membership import MembershipVerification, UniversityMembership
from app.models.notification import Notification
from app.models.university import University
from app.services import domains, trust
from app.services.eligibility import verified_contributor_count_stmt
from app.services.user_summaries import public_affiliations
from app.services.verification_expiry import notify_expired_verifications
from tests.conftest import ClientFactory
from tests.factories import create_membership, create_university, create_user
from tests.helpers_universities import API
from tests.test_d2_domains import admin, approved_for, evidence
from tests.test_d4c_member_verification import HEAD_REVISION, my_membership

ALUMNI = MembershipRelationship.ALUMNI
ENROLLED = MembershipRelationship.ENROLLED
APPLIED = MembershipRelationship.APPLIED


async def backdate(
    db: AsyncSession, membership: UniversityMembership, expires_at: datetime
) -> None:
    """Move a verification's clock into the past (the test clock is on in tests: conftest)."""
    verified_at = expires_at - timedelta(days=365)
    await db.execute(
        text(
            "UPDATE membership_verifications SET verified_at = :v, expires_at = :e "
            "WHERE id = (SELECT current_verification_id FROM university_memberships WHERE id = :m)"
        ),
        {"v": verified_at, "e": expires_at, "m": membership.id},
    )
    await db.execute(
        text(
            "UPDATE university_memberships SET verified_at = :v, verification_expires_at = :e "
            "WHERE id = :m"
        ),
        {"v": verified_at, "e": expires_at, "m": membership.id},
    )
    await db.commit()


async def fresh(db: AsyncSession, membership_id: Any) -> UniversityMembership:
    row = await db.scalar(
        select(UniversityMembership)
        .where(UniversityMembership.id == membership_id)
        .execution_options(populate_existing=True)
    )
    assert row is not None
    return row


async def set_relationship(
    client: httpx.AsyncClient, membership_id: Any, relationship: MembershipRelationship
) -> None:
    response = await client.patch(
        f"{API}/memberships/{membership_id}", json={"relationship": relationship.value}
    )
    assert response.status_code == 200, response.text


async def verified_as(
    db: AsyncSession,
    make_client: ClientFactory,
    relationship: MembershipRelationship,
    name: str,
) -> tuple[UniversityMembership, httpx.AsyncClient, University]:
    staff = await admin(db)
    uni = await create_university(db, domains=(), name=f"Fictional {name} College")
    await approved_for(db, staff, f"{name}.example.net", uni)
    user = await create_user(db)
    membership = await create_membership(db, user, uni, relationship=relationship)
    await db.commit()
    client = await make_client(user)
    from tests.helpers_universities import only_verification_email
    from tests.test_verification import confirm, start

    address = f"casey@{name}.example.net"
    started = await start(client, membership, address)
    assert started.status_code == 201, started.text
    _, code = await only_verification_email(db, address)
    done = await confirm(client, verification_id=started.json()["verification_id"], code=code)
    assert done.status_code == 200, done.text
    return await fresh(db, membership.id), client, uni


# --- Sub-batch 1: what's recorded ----------------------------------------------------------------


async def test_the_relationship_is_recorded_at_confirmation(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    for relationship, name in ((ENROLLED, "rec1"), (APPLIED, "rec2")):
        membership, _, _ = await verified_as(db, make_client, relationship, name)
        record = await db.get(MembershipVerification, membership.current_verification_id)
        assert record is not None
        assert record.relationship_at_verification is relationship
        assert membership.verification_relationship is relationship


async def test_the_clock_and_recorded_relationship_cant_be_rewritten(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    membership, _, _ = await verified_as(db, make_client, ENROLLED, "clock")
    await db.execute(text("SELECT set_config('unibridge.test_clock', '', true)"))
    statements = [
        "UPDATE university_memberships SET verification_expires_at = now() + interval '9 years' "
        "WHERE id = :m",
        "UPDATE university_memberships SET verification_relationship = 'alumni' WHERE id = :m",
        "UPDATE membership_verifications SET expires_at = now() + interval '9 years' "
        "WHERE membership_id = :m",
        "UPDATE membership_verifications SET relationship_at_verification = 'alumni' "
        "WHERE membership_id = :m",
    ]
    for sql in statements:
        with pytest.raises(DBAPIError, match=r"change only with a new verification|are fixed"):
            async with db.begin_nested():
                await db.execute(text(sql), {"m": membership.id})


async def test_a_legacy_record_cant_carry_a_relationship(db: AsyncSession) -> None:
    from tests.test_d2_trust import legacy

    user = await create_user(db)
    uni = await create_university(db, domains=())
    _, record = await legacy(db, user, uni)
    # Legacy records are the owner's to write (stage D1); the rule binds the owner too.
    with pytest.raises(DBAPIError, match="only a code-flow verification records a relationship"):
        async with db.begin_nested():
            await db.execute(text("SET LOCAL ROLE unibridge_owner"))
            await db.execute(
                text(
                    "INSERT INTO membership_verifications (id, user_id, membership_id, "
                    "university_id, method, domain, scope, email_hash, verified_at, expires_at, "
                    "state, source, relationship_at_verification) SELECT gen_random_uuid(), "
                    "user_id, membership_id, university_id, method, 'x.example.net', scope, "
                    "'h', verified_at, expires_at, 'pending_domain_review', 'legacy_backfill', "
                    "'enrolled' FROM membership_verifications WHERE id = :r"
                ),
                {"r": record.id},
            )


# --- Sub-batch 2: the policy, in Python and SQL ---------------------------------------------------

NOW = datetime.now(UTC)
EXPIRIES = {
    "none": None,
    "future": NOW + timedelta(days=30),
    "past-in-grace": NOW - timedelta(days=365),
    "past-beyond-grace": NOW - timedelta(days=365 * 5 + 30),
}


def expected(
    state: VerificationState,
    expiry: str,
    at_verification: MembershipRelationship | None,
    now_rel: MembershipRelationship,
    scope: VerificationScope,
) -> tuple[bool, bool, bool, bool]:
    """An independent statement of D4d-2/3: (active, extended, trusted, campus)."""
    trusted_state = state is VerificationState.TRUSTED
    active = trusted_state and expiry in ("none", "future")
    extended = (
        trusted_state
        and expiry == "past-in-grace"
        and at_verification in (ENROLLED, ALUMNI)
        and now_rel is ALUMNI
    )
    campus = active and scope is not VerificationScope.SHARED
    return active, extended, active or extended, campus


async def test_python_and_sql_agree_on_every_combination(db: AsyncSession) -> None:
    uni = await create_university(db, domains=())
    rows = []
    combos = itertools.product(
        (
            VerificationState.TRUSTED,
            VerificationState.PENDING_DOMAIN_REVIEW,
            VerificationState.SUSPENDED,
        ),
        EXPIRIES,
        (None, ENROLLED, ALUMNI, APPLIED),
        (ENROLLED, ALUMNI),
        (VerificationScope.INSTITUTION, VerificationScope.SHARED),
    )
    for state, expiry, at_verification, now_rel, scope in combos:
        user = await create_user(db)
        m = await create_membership(db, user, uni, relationship=now_rel)
        m.verified_at = NOW - timedelta(days=400)
        m.verification_expires_at = EXPIRIES[expiry]
        m.verification_state = state
        m.verification_scope = scope
        m.verification_relationship = at_verification
        rows.append((m, expected(state, expiry, at_verification, now_rel, scope)))
    await db.flush()
    checked = 0
    for m, (active, extended, trusted, campus) in rows:
        now = datetime.now(UTC)
        python = (
            trust.is_active(m, now),
            trust.is_alumni_extended(m, now),
            trust.is_trusted(m, now),
            trust.is_campus_trusted(m, now),
        )
        sql = []
        for clause in (
            trust.active_clause,
            trust.alumni_extended_clause,
            trust.trusted_clause,
            trust.campus_trusted_clause,
        ):
            sql.append(
                bool(
                    await db.scalar(
                        select(
                            exists().where(
                                UniversityMembership.id == m.id, clause(UniversityMembership)
                            )
                        )
                    )
                )
            )
        assert python == tuple(sql) == (active, extended, trusted, campus), (
            m.verification_state,
            m.verification_expires_at,
            m.verification_relationship,
            m.relationship_type,
            m.verification_scope,
        )
        checked += 1
    assert checked == 3 * 4 * 4 * 2 * 2


async def test_grace_boundaries_agree_including_leap_days(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert trust.add_years(datetime(2024, 2, 29, tzinfo=UTC), 5) == datetime(
        2029, 2, 28, tzinfo=UTC
    )
    assert (
        await db.scalar(
            text("SELECT (timestamptz '2024-02-29 00:00+00' + make_interval(5))::date::text")
        )
        == "2029-02-28"
    )
    uni = await create_university(db, domains=())
    for years in (5, 1):
        monkeypatch.setattr(get_settings(), "alumni_grace_years", years)
        for offset, inside in ((timedelta(minutes=-5), True), (timedelta(minutes=5), False)):
            now = datetime.now(UTC)
            ends = now - offset  # the extension ends 5 minutes from now, or ended 5 minutes ago
            expires_at = trust.add_years(ends, -years)
            user = await create_user(db)
            m = await create_membership(db, user, uni, relationship=ALUMNI)
            m.verified_at = expires_at - timedelta(days=365)
            m.verification_expires_at = expires_at
            m.verification_state = VerificationState.TRUSTED
            m.verification_scope = VerificationScope.INSTITUTION
            m.verification_relationship = ENROLLED
            await db.flush()
            in_sql = await db.scalar(
                select(
                    exists().where(
                        UniversityMembership.id == m.id,
                        trust.alumni_extended_clause(UniversityMembership),
                    )
                )
            )
            assert trust.is_alumni_extended(m, datetime.now(UTC)) is inside, (years, offset)
            assert bool(in_sql) is inside, (years, offset)


def test_the_grace_period_can_be_lowered_but_never_raised() -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(alumni_grace_years=6)
    assert Settings(alumni_grace_years=2).alumni_grace_years == 2


# --- Abuse: legacy records and relationship edits -------------------------------------------------


async def test_switching_to_alum_never_revives_a_legacy_or_applicant_verification(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from tests.test_d2_trust import legacy

    # Legacy (nothing recorded), restored as trusted, now expired; the member switches to alum.
    staff = await admin(db)
    uni = await create_university(db, domains=())
    old_user = await create_user(db)
    old, _ = await legacy(db, old_user, uni, "legacy.example.net")
    await approved_for(db, staff, "legacy.example.net", uni)
    await db.commit()
    old = await fresh(db, old.id)
    assert old.verification_state is VerificationState.TRUSTED
    assert old.verification_relationship is None
    await backdate(db, old, datetime.now(UTC) - timedelta(days=30))
    await set_relationship(await make_client(old_user), old.id, ALUMNI)
    old = await fresh(db, old.id)
    assert not trust.is_trusted(old, datetime.now(UTC))
    # Verified as an applicant: never extended either.
    applicant, client, _ = await verified_as(db, make_client, APPLIED, "applicant")
    expiry = datetime.now(UTC) - timedelta(days=30)
    await backdate(db, applicant, expiry)
    await set_relationship(client, applicant.id, ALUMNI)
    applicant = await fresh(db, applicant.id)
    assert not trust.is_trusted(applicant, datetime.now(UTC))
    assert applicant.verification_expires_at == expiry  # the edit didn't touch the clock
    row = await my_membership(client, applicant.id)
    assert (row["verification_status"], row["verification_detail"]) == ("expired", "expired")


async def test_an_eligible_alum_is_historical_not_current_and_the_edit_never_moves_the_clock(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    membership, client, uni = await verified_as(db, make_client, ENROLLED, "alum")
    expiry = datetime.now(UTC) - timedelta(days=30)
    await backdate(db, membership, expiry)
    await set_relationship(client, membership.id, ALUMNI)
    membership = await fresh(db, membership.id)
    now = datetime.now(UTC)
    assert membership.verification_expires_at == expiry
    assert trust.is_alumni_extended(membership, now) and not trust.is_active(membership, now)
    row = await my_membership(client, membership.id)
    assert row["verification_status"] == "expired" and row["verification_detail"] == "extended"
    assert row["verification_extended_until"].startswith(str(expiry.year + 5))
    # Switching back to student ends the historical standing at once; switching again restores
    # it only within the same, unchanged window.
    await set_relationship(client, membership.id, ENROLLED)
    assert not trust.is_trusted(await fresh(db, membership.id), datetime.now(UTC))
    await set_relationship(client, membership.id, ALUMNI)
    again = await fresh(db, membership.id)
    assert again.verification_expires_at == expiry
    assert trust.is_alumni_extended(again, datetime.now(UTC))
    assert uni.id == again.university_id


# --- D4d-3: campus isolation and accurate counts -----------------------------------------------


async def test_a_historical_alumni_verification_unlocks_nothing_campus_specific(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    from app.services.visibility import trusted_verification_clause

    membership, client, uni = await verified_as(db, make_client, ENROLLED, "campus")
    membership.is_public = True
    await db.commit()
    user_id = membership.user_id
    prefs = await db.scalar(
        text("SELECT 1 FROM user_preferences WHERE user_id = :u"), {"u": user_id}
    )
    assert prefs == 1
    await db.execute(
        text(
            "UPDATE user_preferences SET discoverable = true, accepts_connection_requests = true "
            "WHERE user_id = :u"
        ),
        {"u": user_id},
    )
    await db.commit()

    async def counted() -> int:
        rows = (
            await db.execute(verified_contributor_count_stmt(datetime.now(UTC), [uni.id]))
        ).all()
        return rows[0][1] if rows else 0

    async def campus_sql() -> bool:
        return bool(
            await db.scalar(
                select(
                    exists().where(
                        UniversityMembership.id == membership.id,
                        trusted_verification_clause(UniversityMembership),
                    )
                )
            )
        )

    assert await counted() == 1 and await campus_sql()  # current verification counts
    await backdate(db, membership, datetime.now(UTC) - timedelta(days=30))
    await set_relationship(client, membership.id, ALUMNI)
    m = await fresh(db, membership.id)
    now = datetime.now(UTC)
    assert trust.is_trusted(m, now) and not trust.is_campus_trusted(m, now)
    assert not trust.matches_verified_filter(m, now, campus_selected=False)
    assert not trust.matches_verified_filter(m, now, campus_selected=True)
    assert await counted() == 0 and not await campus_sql()
    badge = (await public_affiliations(db, [user_id]))[user_id][0]
    assert badge.verified and badge.verification_basis == "historical"
    assert badge.verification_current is False


# --- D4d-5/6: retired, revoked, reconsidered; staff restores -----------------------------------


async def test_retired_keeps_historical_revoked_suspends_and_reconsideration_restores_nothing(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    kept, kept_client, _ = await verified_as(db, make_client, ENROLLED, "retired")
    await backdate(db, kept, datetime.now(UTC) - timedelta(days=30))
    await set_relationship(kept_client, kept.id, ALUMNI)
    retired = await domains.live_domain(db, "retired.example.net")
    assert retired is not None
    await domains.retire_domain(db, retired, staff, "Fictional: school stopped issuing it")
    await db.commit()
    assert trust.is_alumni_extended(await fresh(db, kept.id), datetime.now(UTC))

    gone, gone_client, uni = await verified_as(db, make_client, ENROLLED, "revoked")
    await backdate(db, gone, datetime.now(UTC) - timedelta(days=30))
    await set_relationship(gone_client, gone.id, ALUMNI)
    revoked = await domains.live_domain(db, "revoked.example.net")
    assert revoked is not None
    await domains.revoke_domain(db, revoked, staff, "Fictional: compromised")
    await db.commit()
    gone = await fresh(db, gone.id)
    assert gone.verification_state is VerificationState.SUSPENDED
    assert not trust.is_trusted(gone, datetime.now(UTC))  # revocation beats the extension
    # Reconsidered and approved again: still suspended until an individual restore.
    fresh_domain = await domains.reconsider_domain(db, revoked, staff, "Fictional: replaced")
    await domains.propose_association(db, fresh_domain, uni.id, actor=staff)
    await evidence(db, staff, fresh_domain, university=uni)
    await domains.approve_domain(db, fresh_domain, staff)
    await domains.approve_association(db, fresh_domain, uni.id, staff)
    await db.commit()
    assert (await fresh(db, gone.id)).verification_state is VerificationState.SUSPENDED
    # The review filter finds it; the individual restore applies the alumni rule.
    staff_client = await make_client(staff)
    listed = await staff_client.get(
        f"{API}/admin/verification-reviews", params={"state": "suspended", "restorable": True}
    )
    assert str(gone.id) in str([i["membership_id"] for i in listed.json()["items"]])
    record = await db.get(MembershipVerification, gone.current_verification_id)
    assert record is not None
    await domains.restore_verification(db, record, staff)
    await db.commit()
    restored = await fresh(db, gone.id)
    assert trust.is_alumni_extended(restored, datetime.now(UTC))
    assert restored.verification_expires_at == record.expires_at  # restore never extends


async def test_a_restore_refuses_an_expired_claim_that_isnt_extension_eligible(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    staff = await admin(db)
    membership, client, uni = await verified_as(db, make_client, APPLIED, "norestore")
    await backdate(db, membership, datetime.now(UTC) - timedelta(days=30))
    await set_relationship(client, membership.id, ALUMNI)
    domain = await domains.live_domain(db, "norestore.example.net")
    assert domain is not None
    await domains.revoke_domain(db, domain, staff, "Fictional: compromised")
    fresh_domain = await domains.reconsider_domain(db, domain, staff, "Fictional: replaced")
    await domains.propose_association(db, fresh_domain, uni.id, actor=staff)
    await evidence(db, staff, fresh_domain, university=uni)
    await domains.approve_domain(db, fresh_domain, staff)
    await domains.approve_association(db, fresh_domain, uni.id, staff)
    record = await db.get(MembershipVerification, membership.current_verification_id)
    assert record is not None
    with pytest.raises(ConflictError, match="expired"):
        await domains.restore_verification(db, record, staff)


# --- D4d-7: expiry notices ------------------------------------------------------------------------


async def test_one_privacy_safe_notice_per_expired_verification(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    plain, plain_client, _ = await verified_as(db, make_client, ENROLLED, "expplain")
    alum, alum_client, _ = await verified_as(db, make_client, ENROLLED, "expalum")
    ancient, _, _ = await verified_as(db, make_client, ENROLLED, "expold")
    await backdate(db, plain, datetime.now(UTC) - timedelta(hours=2))
    await backdate(db, alum, datetime.now(UTC) - timedelta(hours=2))
    await backdate(db, ancient, datetime.now(UTC) - timedelta(days=90))
    await set_relationship(alum_client, alum.id, ALUMNI)
    now = datetime.now(UTC)
    assert await notify_expired_verifications(db, now) == 2  # the 90-day-old one is marked only
    assert await notify_expired_verifications(db, now) == 0  # idempotent
    await db.commit()
    count = await db.scalar(
        select(text("count(*)"))
        .select_from(Notification)
        .where(Notification.type == NotificationType.VERIFICATION_EXPIRED)
    )
    assert count == 2
    plain_notes = (await plain_client.get(f"{API}/notifications")).json()["items"]
    expired = next(n for n in plain_notes if n["type"] == "verification_expired")
    assert expired["title"] == (
        "Your expplain.example.net email verification for Fictional expplain College has expired"
    )
    alum_notes = (await alum_client.get(f"{API}/notifications")).json()["items"]
    ended = next(n for n in alum_notes if n["type"] == "verification_expired")
    assert ended["title"].endswith("has ended")
    assert "past verification until" in ended["body"]
    assert "still have that mailbox" in ended["body"]
    assert ended["actor"] is None
    marked = await db.scalar(
        select(MembershipVerification.expiry_notified_at).where(
            MembershipVerification.membership_id == ancient.id
        )
    )
    assert marked is not None


# --- Migration 0013 -------------------------------------------------------------------------------


async def test_migration_0013_downgrade_refuses_while_relationships_are_recorded() -> None:
    from sqlalchemy import text as sql

    from tests.test_migrations import _fresh_migrated_engine, _run_alembic

    engine = await _fresh_migrated_engine()
    try:
        async with engine.begin() as conn:
            await conn.run_sync(_run_alembic, "downgrade", "0012")
        async with engine.begin() as conn:
            await conn.run_sync(_run_alembic, "upgrade", "head")
            # 0015 re-inserts its marker as deployed (fail closed); this is a test database.
            await conn.execute(sql("UPDATE unibridge_deployment SET deployed = false"))
        async with engine.begin() as conn:
            user_id = await conn.scalar(
                sql(
                    "INSERT INTO users (email, email_canonical, password_hash, role, status, "
                    "age_confirmed_at, terms_accepted_at) VALUES ('n@example.net', "
                    "'n@example.net', 'x', 'user', 'active', now(), now()) RETURNING id"
                )
            )
            await conn.execute(
                sql(
                    "INSERT INTO notifications (user_id, type, data) "
                    "VALUES (:u, 'verification_expired', '{}'::jsonb)"
                ),
                {"u": user_id},
            )
        with pytest.raises(RuntimeError, match="expiry notices: 1"):
            async with engine.begin() as conn:
                await conn.run_sync(_run_alembic, "downgrade", "0012")
        async with engine.connect() as conn:
            version = await conn.scalar(sql("SELECT version_num FROM alembic_version"))
            # The whole downgrade (0014 included) rolled back: still at head.
            assert version == HEAD_REVISION
    finally:
        await engine.dispose()


def test_record_states_are_unchanged() -> None:
    assert VerificationRecordState.SUSPENDED.value == "suspended"
