"""Institutional email verification for memberships (link token + 6-digit code).

* The address is validated strictly and must match a domain that is approved **and** whose
  association with the membership's institution is approved (``domains.accepted_domain``; exact,
  or a true subdomain only where that domain allows it). Confirmation re-checks that exact domain
  and association. The address is never stored: requests keep the domain and a keyed HMAC of the
  canonical address.
* Stage D1 (security plan): the database issues, delivers and checks the proof
  (``app.models.verification_proof``). This service never sees the code or the link token: the
  email is queued with placeholders the email worker fills in after the database releases them
  for the address the request was issued to. Confirmation redeems the proof in the database,
  which counts every code attempt durably (a rolled-back guess still counts).
* A completed verification is recorded in ``membership_verifications`` (history) and becomes the
  membership's current, ``trusted`` claim; the previous current record is ``superseded``. The
  database accepts that record only for exactly what was redeemed in the same transaction.
* A new request supersedes earlier pending ones for the same membership. The code is always
  sent, even when another account already verified the address; that conflict surfaces only
  at confirmation, as a generic ``institutional_email_in_use`` error.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db_errors import CONSTRAINT_ERRORS, conflict_from_integrity_error
from app.core.enums import (
    DomainAssociationScope,
    NotificationType,
    VerificationMethod,
    VerificationRecordSource,
    VerificationRecordState,
    VerificationScope,
    VerificationState,
)
from app.core.exceptions import (
    AppError,
    BadRequestError,
    ConflictError,
    InvalidTokenError,
    NotFoundError,
)
from app.db.types import uuid7
from app.models.membership import MembershipVerification, UniversityMembership, VerificationRequest
from app.models.profile import StudentProfile
from app.models.university import University
from app.models.user import User
from app.schemas.membership import MembershipOut
from app.schemas.memberships import VerificationStarted
from app.services import coordination, verification_controls
from app.services.accounts import is_sanctioned_identifier
from app.services.audit import record_audit
from app.services.domains import AcceptedDomain, accepted_domain, blocked_reason
from app.services.email import (
    VERIFICATION_CODE_SLOT,
    VERIFICATION_TOKEN_SLOT,
    enqueue_email,
    mask_email,
    membership_verification_email,
)
from app.services.identity import InstitutionalEmail
from app.services.memberships import get_membership_out, get_owned_membership
from app.services.notifications import notify

SANCTIONED_KIND = "institutional_email"
_IN_USE_CONSTRAINT = "uq_university_memberships_university_id_verified_email_hash"


class VerificationNotFoundError(NotFoundError):
    message = "This verification doesn't exist. Request a new code to try again."


class TooManyAttemptsError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "too_many_attempts"
    message = "Too many incorrect codes. Request a new code to try again."


@dataclass(frozen=True)
class PendingVerification:
    id: uuid.UUID
    membership_id: uuid.UUID
    email_domain: str
    email_hash: str
    email_domain_id: uuid.UUID | None = None
    scope: DomainAssociationScope | None = None
    group_id: uuid.UUID | None = None


class TooManyCodesError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"
    message = "Too many verification codes were requested. Try again later."


def _domain_not_accepted(university_name: str, domain: str | None = None) -> BadRequestError:
    """``details`` (D4c) tell the member's own client which domain it was and whether they can
    ask UniBridge to review it. Only the domain, never the address, and nothing about the
    domain's review state: the answer is the same for unknown, pending, rejected or revoked."""
    details = None
    if domain is not None:
        details = {"domain": domain, "can_request_review": blocked_reason(domain) is None}
    return BadRequestError(
        f"Use your {university_name} email address. This email domain isn't accepted "
        f"for {university_name}.",
        code="domain_not_accepted",
        details=details,
    )


def _email_in_use() -> ConflictError:
    code, message = CONSTRAINT_ERRORS[_IN_USE_CONSTRAINT]
    return ConflictError(message, code=code)


async def start_verification(
    db: AsyncSession, user: User, membership_id: uuid.UUID, address: InstitutionalEmail
) -> VerificationStarted:
    """Create a verification request for the caller's membership and email the code + link."""
    # D4c-2 / D4d-8: before anything is created or sent, holding the switch lock until commit.
    await verification_controls.assert_open(db, coordinate=True)
    # Locking the membership serializes concurrent requests, so the later one supersedes.
    membership = await get_owned_membership(db, user.id, membership_id, for_update=True)
    university = await db.get(University, membership.university_id)
    assert university is not None  # FK (ON DELETE RESTRICT)
    accepted = await accepted_domain(db, university.id, address.domain)
    if accepted is None:
        raise _domain_not_accepted(university.name, address.domain)

    settings = get_settings()
    # Stage D1: the database creates the request and its proof; nothing it returns reveals the
    # link token or the code.
    try:
        async with db.begin_nested():
            issued = (
                await db.execute(
                    text(
                        "SELECT verification_id, expires_at FROM unibridge_verification_issue("
                        ":user, :membership, :address, :email_hash, :domain_id, :ttl, :attempts)"
                    ),
                    {
                        "user": user.id,
                        "membership": membership.id,
                        "address": address.address,
                        "email_hash": address.identity_hash,
                        "domain_id": accepted.domain_id,
                        "ttl": settings.membership_verification_ttl_minutes,
                        "attempts": settings.membership_verification_max_attempts,
                    },
                )
            ).one()
    except DBAPIError as exc:
        raise _issue_refusal(exc, university.name, address.domain) from None
    verification_id, expires_at = issued.verification_id, issued.expires_at

    display_name = await db.scalar(
        select(StudentProfile.display_name).where(StudentProfile.user_id == user.id)
    )
    await enqueue_email(
        db,
        to_email=address.address,
        # Placeholders: only the email worker, as the mailer role, receives the code and token.
        content=membership_verification_email(
            display_name or "there",
            university.name,
            VERIFICATION_TOKEN_SLOT,
            VERIFICATION_CODE_SLOT,
        ),
        category="membership_verification",
        user_id=user.id,
        # D4e: never delivered after the code expires, and re-checked just before every attempt
        # (used, superseded, paused or revoked codes aren't sent).
        deliver_by=expires_at,
        verification_request_id=verification_id,
    )
    return VerificationStarted(
        verification_id=verification_id,
        masked_email=mask_email(address.address),
        expires_at=expires_at,
    )


def _issue_refusal(exc: DBAPIError, university_name: str, domain: str) -> AppError:
    message = str(exc.orig)
    if "paused" in message:
        return verification_controls.VerificationPausedError()
    if "too many verification codes" in message:
        return TooManyCodesError()
    if "no such membership" in message:
        return NotFoundError("Affiliation not found.", code="membership_not_found")
    return _domain_not_accepted(university_name, domain)


@dataclass(frozen=True)
class Proof:
    """What the member sent: the emailed link token, or the request id and code."""

    token: str | None = None
    verification_id: uuid.UUID | None = None
    code: str | None = None


async def redeem(db: AsyncSession, user_id: uuid.UUID, proof: Proof) -> PendingVerification:
    """Check the proof in the database and mark the request used, for this transaction's
    verification record only. A wrong code counts as an attempt even if this transaction is
    rolled back (the database's counter isn't transactional)."""
    if proof.token is not None:
        row = (
            await db.execute(
                text("SELECT * FROM unibridge_verification_redeem_token(:user, :token)"),
                {"user": user_id, "token": proof.token},
            )
        ).one()
    else:
        row = (
            await db.execute(
                text("SELECT * FROM unibridge_verification_redeem_code(:user, :request, :code)"),
                {"user": user_id, "request": proof.verification_id, "code": proof.code},
            )
        ).one()
    match row.outcome:
        case "verified":
            request = await db.get(VerificationRequest, row.verification_id)
            assert request is not None
            return _pending(request)
        case "not_found":
            raise VerificationNotFoundError()
        case "too_many_attempts":
            raise TooManyAttemptsError()
        case "paused":
            raise verification_controls.VerificationPausedError()
        case "invalid_code":
            raise BadRequestError(
                "That code isn't right. Check the latest verification email and try again.",
                code="invalid_code",
                details={"attempts_remaining": row.attempts_remaining},
            )
        case _:  # invalid_token, not_pending: used, superseded or expired
            raise InvalidTokenError()


async def complete_verification(db: AsyncSession, user: User, proof: Proof) -> MembershipOut:
    """Redeem the member's proof, then record verification evidence on the membership."""
    # D4c-2: a code sent before the switch was turned off can't be confirmed while it's off.
    # D4d-8: the shared switch lock is held until commit (see app.services.coordination).
    await verification_controls.assert_open(db, coordinate=True)
    pending = await redeem(db, user.id, proof)
    university_id = await db.scalar(
        select(UniversityMembership.university_id).where(
            UniversityMembership.id == pending.membership_id,
            UniversityMembership.user_id == user.id,
        )
    )
    if university_id is None:
        raise InvalidTokenError()
    university = await db.get(University, university_id)
    assert university is not None

    def still_accepted(accepted: AcceptedDomain | None) -> bool:
        # The same domain and association approved at start must still be approved now.
        return accepted is not None and (
            pending.email_domain_id is None or accepted.domain_id == pending.email_domain_id
        )

    accepted = await accepted_domain(db, university.id, pending.email_domain)
    if not still_accepted(accepted):
        raise _domain_not_accepted(university.name)
    assert accepted is not None
    # D4d-8: hold the domain and link against a concurrent revocation or retirement, then read
    # their approval again: a decision committed before these locks is seen, and one that starts
    # after them waits for this confirmation (lock order: switch, domain, link, membership).
    await coordination.lock_domain(db, accepted.domain_id, share=True)
    await coordination.lock_link(db, accepted.domain_id, university.id, share=True)
    accepted = await accepted_domain(db, university.id, pending.email_domain)
    if not still_accepted(accepted):
        raise _domain_not_accepted(university.name)
    assert accepted is not None
    membership = await db.scalar(
        select(UniversityMembership)
        .where(
            UniversityMembership.id == pending.membership_id,
            UniversityMembership.user_id == user.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if membership is None:
        raise InvalidTokenError()
    if await is_sanctioned_identifier(db, SANCTIONED_KIND, pending.email_hash):
        raise _email_in_use()

    # The request was marked used by ``redeem`` (stage D1); a failure from here on rolls that
    # back with the rest of the transaction, so the request stays pending.
    now = datetime.now(UTC)
    valid_days = get_settings().membership_verification_valid_days
    expires_at = now + timedelta(days=valid_days)
    scope = _scope(accepted)
    previous_record_id = membership.current_verification_id
    try:
        async with db.begin_nested():
            record = MembershipVerification(
                id=uuid7(),
                user_id=user.id,
                membership_id=membership.id,
                university_id=university.id,
                method=VerificationMethod.INSTITUTIONAL_EMAIL,
                domain=pending.email_domain,
                email_domain_id=accepted.domain_id,
                scope=scope,
                group_id=accepted.group_id if scope is VerificationScope.SHARED else None,
                email_hash=pending.email_hash,
                verified_at=now,
                expires_at=expires_at,
                state=VerificationRecordState.TRUSTED,
                source=VerificationRecordSource.CODE_FLOW,
                # D4d: what the member said they were when the mailbox was checked; the alumni
                # extension later depends on it, and nothing can change it afterwards.
                relationship_at_verification=membership.relationship_type,
            )
            db.add(record)
            await db.flush()
            await db.execute(
                update(UniversityMembership)
                .where(
                    UniversityMembership.id == membership.id,
                    UniversityMembership.user_id == user.id,
                )
                .values(
                    verified_at=now,
                    verification_expires_at=expires_at,
                    verification_method=VerificationMethod.INSTITUTIONAL_EMAIL,
                    verified_domain=pending.email_domain,
                    verified_email_hash=pending.email_hash,
                    verification_state=VerificationState.TRUSTED,
                    verification_scope=scope,
                    verification_relationship=membership.relationship_type,
                    current_verification_id=record.id,
                )
                .execution_options(synchronize_session=False)
            )
            if previous_record_id is not None:
                await db.execute(
                    update(MembershipVerification)
                    .where(
                        MembershipVerification.id == previous_record_id,
                        MembershipVerification.state != VerificationRecordState.CLEARED,
                    )
                    .values(state=VerificationRecordState.SUPERSEDED, state_changed_at=now)
                    .execution_options(synchronize_session=False)
                )
    except IntegrityError as exc:  # the address already verifies another account here
        raise conflict_from_integrity_error(exc) from exc

    await notify(
        db,
        user_id=user.id,
        type_=NotificationType.VERIFICATION_COMPLETED,
        entity_type="membership",
        entity_id=membership.id,
        data={"membership_id": str(membership.id), "university_id": str(university.id)},
    )
    await record_audit(
        db,
        actor_id=user.id,
        action="membership.verified",
        target_type="membership",
        target_id=membership.id,
        details={"university_id": str(university.id), "domain": pending.email_domain},
    )
    return await get_membership_out(db, user.id, membership.id)


def _scope(accepted: AcceptedDomain) -> VerificationScope:
    """A shared district/system domain proves that mailbox, not the campus (PD-13)."""
    if accepted.scope is DomainAssociationScope.SHARED:
        return VerificationScope.SHARED
    return VerificationScope.INSTITUTION


def _pending(request: VerificationRequest) -> PendingVerification:
    return PendingVerification(
        id=request.id,
        membership_id=request.membership_id,
        email_domain=request.email_domain,
        email_hash=request.email_hash,
        email_domain_id=request.email_domain_id,
        scope=request.scope,
        group_id=request.group_id,
    )
