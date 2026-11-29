"""Member-facing domain review requests and verification availability (D4c)."""

from __future__ import annotations

from fastapi import APIRouter, Request, status

from app.api.dependencies import CurrentUser, DbSession, VerifiedUser
from app.core import rate_limit
from app.core.rate_limit import client_ip
from app.schemas.memberships import (
    DomainReviewReceived,
    DomainReviewRequest,
    VerificationAvailability,
)
from app.services import domain_review_requests, verification_controls

router = APIRouter(tags=["memberships"])


@router.post(
    "/domain-requests",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ask UniBridge to review my school's email domain",
)
async def request_domain_review(
    payload: DomainReviewRequest, request: Request, db: DbSession, user: VerifiedUser
) -> DomainReviewReceived:
    """The domain only (never an address). Needs an affiliation with the institution, verified
    or not. Always ``202 {"status": "received"}``, whatever the domain's review state; it never
    grants verification. Rate-limited per member and per network."""
    await rate_limit.check("domain_request_user", user.id)
    await rate_limit.check("domain_request_ip", client_ip(request))
    await domain_review_requests.submit(db, user, payload.university_id, payload.domain)
    await db.commit()
    return DomainReviewReceived()


@router.get(
    "/verification/availability",
    summary="Whether school-email verification is available right now",
)
async def verification_availability(db: DbSession, user: CurrentUser) -> VerificationAvailability:
    """Lets the app say "paused" up front instead of after the member types an address."""
    return VerificationAvailability(paused=await verification_controls.is_paused(db))
