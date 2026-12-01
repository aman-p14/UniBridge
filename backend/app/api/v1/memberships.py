"""Membership (university affiliation) endpoints and institutional email verification."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession, VerifiedUser
from app.core import rate_limit
from app.core.exceptions import NotFoundError
from app.schemas.membership import MembershipOut
from app.schemas.memberships import (
    MembershipCreate,
    MembershipUpdate,
    VerificationConfirm,
    VerificationDelivery,
    VerificationEmailRequest,
    VerificationStarted,
)
from app.services import email_delivery, verification_controls
from app.services import memberships as memberships_service
from app.services import verification as verification_service
from app.services.identity import normalize_institutional_email
from app.services.membership_reads import list_user_memberships_out

router = APIRouter(tags=["memberships"])


@router.get("/memberships", summary="List my university affiliations")
async def list_memberships(db: DbSession, user: CurrentUser) -> list[MembershipOut]:
    """Primary first, then by relationship."""
    return await list_user_memberships_out(db, user.id)


@router.post(
    "/memberships", status_code=status.HTTP_201_CREATED, summary="Add a university affiliation"
)
async def create_membership(
    payload: MembershipCreate, db: DbSession, user: CurrentUser
) -> MembershipOut:
    """The first affiliation becomes primary. A pending (suggested) university is allowed
    only for its suggester."""
    membership = await memberships_service.create_membership(db, user, payload)
    await db.commit()
    return membership


@router.patch("/memberships/{membership_id:uuid}", summary="Update one of my affiliations")
async def update_membership(
    membership_id: uuid.UUID, payload: MembershipUpdate, db: DbSession, user: CurrentUser
) -> MembershipOut:
    """Partial update; ``university_id`` is immutable. ``is_primary: true`` switches the
    primary affiliation. Changing the relationship keeps verification evidence."""
    membership = await memberships_service.update_membership(db, user, membership_id, payload)
    await db.commit()
    return membership


@router.delete(
    "/memberships/{membership_id:uuid}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove one of my affiliations",
)
async def delete_membership(membership_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Promotes the best remaining affiliation to primary if this one was primary."""
    await memberships_service.delete_membership(db, user.id, membership_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/memberships/{membership_id:uuid}/verify-email",
    status_code=status.HTTP_201_CREATED,
    summary="Email a verification code to my university address",
)
async def start_verification(
    membership_id: uuid.UUID, payload: VerificationEmailRequest, db: DbSession, user: VerifiedUser
) -> VerificationStarted:
    """The address must belong to one of the university's accepted domains. Earlier pending
    requests for this affiliation are superseded."""
    await rate_limit.check("membership_verification_user", user.id)
    address = normalize_institutional_email(payload.email)
    await rate_limit.check("membership_verification_address", address.identity_hash)
    started = await verification_service.start_verification(db, user, membership_id, address)
    await db.commit()
    return started


@router.get(
    "/verifications/{verification_id:uuid}/delivery",
    summary="Where my verification code email is",
)
async def verification_delivery(
    verification_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> VerificationDelivery:
    """Only for the member who asked for it (anyone else: 404). Coarse and neutral: it never
    says why an address couldn't be reached (D4e-5)."""
    await rate_limit.check("verification_delivery_user", user.id)
    status_ = await email_delivery.verification_delivery(db, user.id, verification_id)
    if status_ is None:
        raise NotFoundError("Verification not found.", code="verification_not_found")
    return VerificationDelivery(status=status_)  # type: ignore[arg-type]


@router.post("/verifications/confirm", summary="Confirm my university email")
async def confirm_verification(
    payload: VerificationConfirm, db: DbSession, user: CurrentUser
) -> MembershipOut:
    """Confirm with the emailed link ``token``, or ``verification_id`` + ``code`` (at most 5
    attempts per code)."""
    await rate_limit.check("verification_confirm_user", user.id)
    # D4c-2: refuse while verification is paused, before a code attempt is spent.
    await verification_controls.assert_open(db)
    if payload.token is not None:
        pending = await verification_service.claim_by_token(db, user.id, payload.token)
    else:
        assert payload.verification_id is not None and payload.code is not None
        pending = await verification_service.consume_code_attempt(
            db, user.id, payload.verification_id
        )
        await db.commit()  # the attempt counts even if the code turns out to be wrong
        verification_service.check_code(pending, payload.code)
    membership = await verification_service.complete_verification(db, user, pending)
    await db.commit()
    return membership
