"""D4d-8: real multi-connection tests of confirmation vs pause, domain revocation, link revocation
and retirement, and of individual restores vs revocation, in both orders. Runs on a freshly
migrated database (so the triggers are the migration's), with separate connections and real
PostgreSQL transactions. The second transaction is started only after PostgreSQL reports it
blocked on a lock held by the first (``pg_locks``), so each ordering is deterministic.
Fictional data only."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.enums import (
    DomainEvidenceKind,
    EmailDomainSource,
    UserRole,
    VerificationState,
)
from app.core.exceptions import AppError, ConflictError
from app.models.domains import EmailDomain
from app.models.membership import MembershipVerification, UniversityMembership, VerificationRequest
from app.models.user import User
from app.services import domains, verification, verification_controls
from app.services.identity import normalize_institutional_email
from tests.factories import create_membership, create_university, create_user
from tests.test_migrations import _fresh_migrated_engine


@dataclass
class World:
    admin: User
    member: User
    university_id: uuid.UUID
    domain_id: uuid.UUID
    membership_id: uuid.UUID
    proof: verification.Proof


def session(engine: AsyncEngine) -> AsyncSession:
    return AsyncSession(engine, expire_on_commit=False)


async def approve_new(
    db: AsyncSession, admin: User, name: str, university_id: uuid.UUID
) -> EmailDomain:
    domain = await domains.discover_domain(
        db, name, source=EmailDomainSource.STAFF, university_id=university_id, actor=admin
    )
    await domains.start_review(db, domain, admin)
    await domains.add_evidence(
        db,
        domain,
        admin,
        kind=DomainEvidenceKind.STUDENT_IT_DOCUMENTATION,
        reference=f"https://it.{name}/email",
        captured_at=datetime.now(UTC),
        university_id=university_id,
    )
    await domains.approve_domain(db, domain, admin)
    await domains.approve_association(db, domain, university_id, admin)
    return domain


async def make_world(engine: AsyncEngine, tag: str) -> World:
    async with session(engine) as db:
        admin = await create_user(db, role=UserRole.ADMIN)
        member = await create_user(db)
        uni = await create_university(db, domains=())
        name = f"{tag}-{uuid.uuid4().hex[:8]}.example.net"
        domain = await approve_new(db, admin, name, uni.id)
        membership = await create_membership(db, member, uni)
        await db.commit()
        await verification.start_verification(
            db, member, membership.id, normalize_institutional_email(f"casey@{name}")
        )
        request = await db.scalar(
            select(VerificationRequest).where(VerificationRequest.membership_id == membership.id)
        )
        assert request is not None
        # Stage D1: the code the member received (derived from the owner-only proof).
        await db.execute(text("SET LOCAL ROLE unibridge_owner"))
        code = await db.scalar(
            text(
                "SELECT unibridge_verification_code(secret) FROM verification_proofs "
                "WHERE request_id = :r"
            ),
            {"r": request.id},
        )
        proof = verification.Proof(verification_id=request.id, code=code)
        await db.commit()
        return World(admin, member, uni.id, domain.id, membership.id, proof)


async def wait_until_blocked(engine: AsyncEngine) -> bool:
    """Up to 5 seconds for PostgreSQL to report a lock wait."""
    async with engine.connect() as conn:
        for _ in range(250):
            waiting = await conn.scalar(text("SELECT count(*) FROM pg_locks WHERE NOT granted"))
            if waiting:
                return True
            await asyncio.sleep(0.02)
    return False


Step = Callable[[AsyncSession], Awaitable[Any]]


async def interleave(engine: AsyncEngine, first: Step, second: Step) -> tuple[Any, Any]:
    """Run ``first`` (uncommitted), start ``second`` in another connection, prove it's blocked
    on ``first``'s locks, commit ``first``, then let ``second`` finish and commit. Returns each
    step's result (or the exception it raised)."""
    s1, s2 = session(engine), session(engine)
    try:
        first_result = await first(s1)

        async def run_second() -> Any:
            try:
                result = await second(s2)
                await s2.commit()
                return result
            except Exception as exc:
                await s2.rollback()
                return exc

        task = asyncio.create_task(run_second())
        assert await wait_until_blocked(engine), "the second operation should wait for the first"
        assert not task.done()
        await s1.commit()
        second_result = await asyncio.wait_for(task, timeout=10)
        return first_result, second_result
    finally:
        await s1.close()
        await s2.close()


async def membership_state(
    engine: AsyncEngine, membership_id: uuid.UUID
) -> VerificationState | None:
    async with session(engine) as db:
        return await db.scalar(
            select(UniversityMembership.verification_state).where(
                UniversityMembership.id == membership_id
            )
        )


def confirm(world: World) -> Step:
    return lambda db: verification.complete_verification(db, world.member, world.proof)


def pause(world: World) -> Step:
    return lambda db: verification_controls.set_paused(
        db, world.admin, paused=True, reason="Fictional concurrency test"
    )


def revoke_domain(world: World, domain_id: uuid.UUID | None = None) -> Step:
    async def step(db: AsyncSession) -> int:
        domain = await db.get(EmailDomain, domain_id or world.domain_id)
        assert domain is not None
        return await domains.revoke_domain(db, domain, world.admin, "Fictional: compromised")

    return step


def revoke_link(world: World) -> Step:
    async def step(db: AsyncSession) -> int:
        domain = await db.get(EmailDomain, world.domain_id)
        assert domain is not None
        return await domains.revoke_association(
            db, domain, world.university_id, world.admin, "Fictional: wrong link"
        )

    return step


def retire(world: World) -> Step:
    async def step(db: AsyncSession) -> None:
        domain = await db.get(EmailDomain, world.domain_id)
        assert domain is not None
        await domains.retire_domain(db, domain, world.admin, "Fictional: no longer issued")

    return step


def refused_as(result: Any, code: str) -> bool:
    return isinstance(result, AppError) and result.code == code


@pytest.fixture
async def migrated() -> Any:
    engine = await _fresh_migrated_engine()
    try:
        yield engine
    finally:
        await engine.dispose()


# --- Confirmation vs pause ---------------------------------------------------------------------


async def test_a_pause_committed_first_refuses_a_confirmation(migrated: AsyncEngine) -> None:
    world = await make_world(migrated, "pause1")
    _, second = await interleave(migrated, pause(world), confirm(world))
    assert refused_as(second, "verification_paused")
    assert await membership_state(migrated, world.membership_id) is None


async def test_a_confirmation_committed_first_survives_a_later_pause(migrated: AsyncEngine) -> None:
    world = await make_world(migrated, "pause2")
    first, second = await interleave(migrated, confirm(world), pause(world))
    assert not isinstance(second, Exception) and second.paused
    assert await membership_state(migrated, world.membership_id) is VerificationState.TRUSTED
    assert first is not None


# --- Confirmation vs domain revocation, link revocation, retirement ---------------------------


async def test_a_domain_revocation_committed_first_refuses_a_confirmation(
    migrated: AsyncEngine,
) -> None:
    world = await make_world(migrated, "rev1")
    _, second = await interleave(migrated, revoke_domain(world), confirm(world))
    assert refused_as(second, "domain_not_accepted")
    assert await membership_state(migrated, world.membership_id) is None


async def test_a_confirmation_committed_first_is_then_suspended_by_the_revocation(
    migrated: AsyncEngine,
) -> None:
    world = await make_world(migrated, "rev2")
    _, suspended = await interleave(migrated, confirm(world), revoke_domain(world))
    assert suspended == 1
    assert await membership_state(migrated, world.membership_id) is VerificationState.SUSPENDED


async def test_a_link_revocation_committed_first_refuses_a_confirmation(
    migrated: AsyncEngine,
) -> None:
    world = await make_world(migrated, "link1")
    _, second = await interleave(migrated, revoke_link(world), confirm(world))
    assert refused_as(second, "domain_not_accepted")
    assert await membership_state(migrated, world.membership_id) is None


async def test_a_confirmation_committed_first_is_then_suspended_by_the_link_revocation(
    migrated: AsyncEngine,
) -> None:
    world = await make_world(migrated, "link2")
    _, suspended = await interleave(migrated, confirm(world), revoke_link(world))
    assert suspended == 1
    assert await membership_state(migrated, world.membership_id) is VerificationState.SUSPENDED


async def test_a_retirement_committed_first_refuses_a_confirmation(migrated: AsyncEngine) -> None:
    world = await make_world(migrated, "ret1")
    _, second = await interleave(migrated, retire(world), confirm(world))
    assert refused_as(second, "domain_not_accepted")


# --- Individual restore vs revocation -----------------------------------------------------------


async def restorable(engine: AsyncEngine, tag: str) -> tuple[World, uuid.UUID, uuid.UUID]:
    """A trusted claim, its domain revoked (claim suspended), then reconsidered and approved."""
    world = await make_world(engine, tag)
    async with session(engine) as db:
        await verification.complete_verification(db, world.member, world.proof)
        await db.commit()
        domain = await db.get(EmailDomain, world.domain_id)
        assert domain is not None
        await domains.revoke_domain(db, domain, world.admin, "Fictional: compromised")
        await db.commit()
        again = await domains.reconsider_domain(db, domain, world.admin, "Fictional: replaced")
        await domains.propose_association(db, again, world.university_id, actor=world.admin)
        await domains.add_evidence(
            db,
            again,
            world.admin,
            kind=DomainEvidenceKind.STUDENT_IT_DOCUMENTATION,
            reference=f"https://it.{again.domain}/email",
            captured_at=datetime.now(UTC),
            university_id=world.university_id,
        )
        await domains.approve_domain(db, again, world.admin)
        await domains.approve_association(db, again, world.university_id, world.admin)
        await db.commit()
        record_id = await db.scalar(
            select(UniversityMembership.current_verification_id).where(
                UniversityMembership.id == world.membership_id
            )
        )
        assert record_id is not None
        return world, record_id, again.id


def restore(world: World, record_id: uuid.UUID) -> Step:
    async def step(db: AsyncSession) -> None:
        record = await db.get(MembershipVerification, record_id)
        assert record is not None
        await domains.restore_verification(db, record, world.admin)

    return step


async def test_a_revocation_committed_first_refuses_an_individual_restore(
    migrated: AsyncEngine,
) -> None:
    world, record_id, again_id = await restorable(migrated, "rst1")
    _, second = await interleave(
        migrated, revoke_domain(world, again_id), restore(world, record_id)
    )
    assert isinstance(second, ConflictError) and second.code == "fresh_verification_required"
    assert await membership_state(migrated, world.membership_id) is VerificationState.SUSPENDED


async def test_a_restore_committed_first_is_then_suspended_by_the_revocation(
    migrated: AsyncEngine,
) -> None:
    world, record_id, again_id = await restorable(migrated, "rst2")
    _, suspended = await interleave(
        migrated, restore(world, record_id), revoke_domain(world, again_id)
    )
    assert suspended == 1
    assert await membership_state(migrated, world.membership_id) is VerificationState.SUSPENDED


# --- No deadlocks without synchronization ------------------------------------------------------


async def test_unsynchronized_confirmations_and_revocations_never_deadlock_or_leave_trust(
    migrated: AsyncEngine,
) -> None:
    worlds = [await make_world(migrated, f"race{n}") for n in range(8)]

    async def run(step: Step) -> Any:
        async with session(migrated) as db:
            try:
                result = await step(db)
                await db.commit()
                return result
            except Exception as exc:
                await db.rollback()
                return exc

    for world in worlds:
        confirmed, revoked = await asyncio.gather(run(confirm(world)), run(revoke_domain(world)))
        assert not isinstance(revoked, Exception), revoked  # the revocation always succeeds
        if isinstance(confirmed, Exception):
            assert refused_as(confirmed, "domain_not_accepted"), confirmed
        state = await membership_state(migrated, world.membership_id)
        # Whatever the order, nothing is trusted through a revoked domain.
        assert state is not VerificationState.TRUSTED
