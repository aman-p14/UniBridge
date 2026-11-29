"""One in-app notice when a verification's normal validity ends (D4d-7).

Runs as a maintenance job (every ~10 minutes, ``app.workers.maintenance``). Trust never waits for
it: the policy compares timestamps at read time (``app.services.trust``). Each verification is
claimed by a single ``UPDATE ... RETURNING`` on ``expiry_notified_at``, so overlapping sweeps
can't notify twice.

Only the member's current, trusted claim is notified. The notice says whether the verification
now stands as a historical alumni verification (and until when) or has simply expired; it names
the domain and the school, never anything staff recorded. Verifications that expired more than
``BACKLOG`` ago when first seen are marked without a notice (no stale notices on first deploy).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import NotificationType, VerificationRecordState
from app.models.membership import MembershipVerification, UniversityMembership
from app.services import trust
from app.services.notifications import notify
from app.workers.maintenance import register

BATCH = 500
BACKLOG = timedelta(days=30)


async def notify_expired_verifications(db: AsyncSession, now: datetime) -> int:
    current = select(UniversityMembership.current_verification_id).where(
        UniversityMembership.current_verification_id.is_not(None)
    )
    due = (
        select(MembershipVerification.id)
        .where(
            MembershipVerification.state == VerificationRecordState.TRUSTED,
            MembershipVerification.expires_at <= now,
            MembershipVerification.expiry_notified_at.is_(None),
            MembershipVerification.id.in_(current),
        )
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    )
    claimed = (
        await db.execute(
            update(MembershipVerification)
            .where(MembershipVerification.id.in_(due))
            .values(expiry_notified_at=now)
            .returning(
                MembershipVerification.user_id,
                MembershipVerification.membership_id,
                MembershipVerification.university_id,
                MembershipVerification.domain,
                MembershipVerification.relationship_at_verification,
                MembershipVerification.expires_at,
            )
            .execution_options(synchronize_session=False)
        )
    ).all()
    told = 0
    for user_id, membership_id, university_id, domain, recorded, expires_at in claimed:
        if expires_at < now - BACKLOG:
            continue
        relationship_now = await db.scalar(
            select(UniversityMembership.relationship_type).where(
                UniversityMembership.id == membership_id
            )
        )
        extended = relationship_now is not None and trust.alumni_extension_eligible(
            recorded, relationship_now, expires_at, now
        )
        ends = trust.extension_ends_at(expires_at) if extended else None
        await notify(
            db,
            user_id=user_id,
            type_=NotificationType.VERIFICATION_EXPIRED,
            entity_type="membership",
            entity_id=membership_id,
            data={
                "membership_id": str(membership_id),
                "university_id": str(university_id),
                "domain": domain,
                "extended_until": ends.isoformat() if ends else None,
            },
        )
        told += 1
    return told


@register
async def expired_verification_notices(db: AsyncSession, now: datetime) -> None:
    await notify_expired_verifications(db, now)
