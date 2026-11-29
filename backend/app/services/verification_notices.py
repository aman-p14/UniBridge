"""Notifications about a member's own school-email verification (D4-11, D4c-5).

Privacy rules, the same for every notice here:
* only the member concerned is told, and never who else asked, how many people asked, which
  staff member acted, the evidence, or the reasons staff recorded;
* ``data`` holds IDs and fixed codes only (the domain name is the member's own); titles are
  rendered at read time (``notification_feed``);
* no ``actor_id``: staff identities stay out of the member's notification center.

Request outcomes (D4-11, D4c-1):
* "declined" is told once, when staff decline the request group (``declined_notified_at``);
* "you can now verify" is told once per newly approved link between the domain and the
  requester's institution (``accepted_notified_domain_id``), only when the domain **and** that link
  are approved (a staff "accept" means "under review", never trusted). Requesters who were declined
  earlier are told too, without any mention of the earlier decision. Only requesters who still
  have the institution among their affiliations are told. Nothing here grants verification.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DomainAssociationStatus,
    DomainRequestOutcome,
    DomainRequestStatus,
    EmailDomainStatus,
    NotificationType,
)
from app.models.domains import DomainRequest, EmailDomain, EmailDomainInstitution
from app.models.membership import UniversityMembership
from app.services.notifications import notify


async def _notify_outcome(
    db: AsyncSession, request: DomainRequest, outcome: DomainRequestOutcome
) -> None:
    await notify(
        db,
        user_id=request.user_id,
        type_=NotificationType.DOMAIN_REQUEST_DECIDED,
        entity_type="domain_request",
        entity_id=request.id,
        data={
            "outcome": outcome.value,
            "university_id": str(request.university_id),
            "domain": request.domain,
        },
    )


async def requests_declined(db: AsyncSession, requests: Sequence[DomainRequest]) -> int:
    now = datetime.now(UTC)
    told = 0
    for request in requests:
        if request.declined_notified_at is not None:
            continue
        request.declined_notified_at = now
        await _notify_outcome(db, request, DomainRequestOutcome.DECLINED)
        told += 1
    await db.flush()
    return told


async def domain_now_accepted(
    db: AsyncSession, domain: EmailDomain, university_ids: Iterable[uuid.UUID] | None = None
) -> int:
    """Tell everyone who asked for ``domain`` at an institution whose link to this domain record
    is now approved (and the domain too). Call after approving the domain or one of its links."""
    if domain.status is not EmailDomainStatus.APPROVED:
        return 0
    approved = select(EmailDomainInstitution.university_id).where(
        EmailDomainInstitution.domain_id == domain.id,
        EmailDomainInstitution.status == DomainAssociationStatus.APPROVED,
    )
    if university_ids is not None:
        approved = approved.where(EmailDomainInstitution.university_id.in_(list(university_ids)))
    still_affiliated = (
        select(UniversityMembership.id)
        .where(
            UniversityMembership.user_id == DomainRequest.user_id,
            UniversityMembership.university_id == DomainRequest.university_id,
        )
        .exists()
    )
    requests = (
        await db.scalars(
            select(DomainRequest)
            .where(
                DomainRequest.domain == domain.domain,
                DomainRequest.university_id.in_(approved),
                DomainRequest.status.in_(
                    (
                        DomainRequestStatus.OPEN,
                        DomainRequestStatus.ACCEPTED,
                        DomainRequestStatus.DECLINED,
                    )
                ),
                DomainRequest.accepted_notified_domain_id.is_distinct_from(domain.id),
                still_affiliated,
            )
            .with_for_update(of=DomainRequest)
        )
    ).all()
    for request in requests:
        request.accepted_notified_domain_id = domain.id
        await _notify_outcome(db, request, DomainRequestOutcome.ACCEPTED)
    await db.flush()
    return len(requests)


async def _membership_notice(
    db: AsyncSession,
    type_: NotificationType,
    *,
    user_id: uuid.UUID,
    membership_id: uuid.UUID,
    university_id: uuid.UUID,
    domain: str,
) -> None:
    await notify(
        db,
        user_id=user_id,
        type_=type_,
        entity_type="membership",
        entity_id=membership_id,
        data={
            "membership_id": str(membership_id),
            "university_id": str(university_id),
            "domain": domain,
        },
    )


async def verification_suspended(db: AsyncSession, **ids: object) -> None:
    await _membership_notice(db, NotificationType.VERIFICATION_SUSPENDED, **ids)  # type: ignore[arg-type]


async def verification_restored(db: AsyncSession, **ids: object) -> None:
    await _membership_notice(db, NotificationType.VERIFICATION_RESTORED, **ids)  # type: ignore[arg-type]


async def verification_cleared(db: AsyncSession, **ids: object) -> None:
    await _membership_notice(db, NotificationType.VERIFICATION_CLEARED, **ids)  # type: ignore[arg-type]
