"""Institutional email verification for memberships (link token + 6-digit code).

* The address is validated strictly and must match a domain that is approved **and** whose
  association with the membership's institution is approved (``domains.accepted_domain``; exact,
  or a true subdomain only where that domain allows it). Confirmation re-checks that exact domain
  and association. The address is never stored: requests keep the domain and a keyed HMAC of the
  canonical address.
* A completed verification is recorded in ``membership_verifications`` (history) and becomes the
  membership's current, ``trusted`` claim; the previous current record is ``superseded``.
* A new request supersedes earlier pending ones for the same membership. The code is always
  sent, even when another account already verified the address; that conflict surfaces only
  at confirmation, as a generic ``institutional_email_in_use`` error.
* Code attempts are consumed with a guarded UPDATE that the route commits *before* comparing,
  so wrong guesses count even though the request then fails.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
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
from app.core.security import (
    constant_time_equals,
    generate_numeric_code,
    generate_token,
    hash_token,
    keyed_digest,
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
from app.services.email import enqueue_email, mask_email, membership_verification_email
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
    code_hash: str
    attempts: int
    email_domain_id: uuid.UUID | None = None
    scope: DomainAssociationScope | None = None
    group_id: uuid.UUID | None = None


def _code_digest(code: str, verification_id: uuid.UUID) -> str:
    return keyed_digest(code, purpose=f"membership-verification-code:{verification_id}")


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

    now = datetime.now(UTC)
    settings = get_settings()
    await db.execute(
        update(VerificationRequest)
        .where(
            VerificationRequest.membership_id == membership.id,
            VerificationRequest.user_id == user.id,
            VerificationRequest.verified_at.is_(None),
            VerificationRequest.superseded_at.is_(None),
        )
        .values(superseded_at=now)
        .execution_options(synchronize_session=False)
    )
    verification_id = uuid7()
    token = generate_token()
    code = generate_numeric_code(6)
    expires_at = now + timedelta(minutes=settings.membership_verification_ttl_minutes)
    db.add(
        VerificationRequest(
            id=verification_id,
            user_id=user.id,
            membership_id=membership.id,
            email_domain=address.domain,
            email_hash=address.identity_hash,
            token_hash=hash_token(token),
            code_hash=_code_digest(code, verification_id),
            expires_at=expires_at,
            email_domain_id=accepted.domain_id,
            scope=accepted.scope,
            group_id=accepted.group_id,
        )
    )
    await db.flush()

    display_name = await db.scalar(
        select(StudentProfile.display_name).where(StudentProfile.user_id == user.id)
    )
    await enqueue_email(
        db,
        to_email=address.address,
        content=membership_verification_email(
            display_name or "there", university.name, token, code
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


async def claim_by_token(db: AsyncSession, user_id: uuid.UUID, token: str) -> PendingVerification:
    """Find and lock a pending request by its link token (it must be the caller's)."""
    request = await db.scalar(
        select(VerificationRequest)
        .where(VerificationRequest.token_hash == hash_token(token))
        .with_for_update()
    )
    if request is None:
        raise InvalidTokenError()
    if request.user_id != user_id:
        raise VerificationNotFoundError()
    if (
        request.verified_at is not None
        or request.superseded_at is not None
        or request.expires_at <= datetime.now(UTC)
    ):
        raise InvalidTokenError()
    return _pending(request)


async def consume_code_attempt(
    db: AsyncSession, user_id: uuid.UUID, verification_id: uuid.UUID
) -> PendingVerification:
    """Atomically spend one code attempt. The caller must commit before comparing the code."""
    max_attempts = get_settings().membership_verification_max_attempts
    request = await db.scalar(
        update(VerificationRequest)
        .where(
            VerificationRequest.id == verification_id,
            VerificationRequest.user_id == user_id,
            VerificationRequest.verified_at.is_(None),
            VerificationRequest.superseded_at.is_(None),
            VerificationRequest.expires_at > func.now(),
            VerificationRequest.attempts < max_attempts,
        )
        .values(attempts=VerificationRequest.attempts + 1)
        .returning(VerificationRequest)
        .execution_options(populate_existing=True)
    )
    if request is not None:
        return _pending(request)

    # Nothing consumed: explain why without revealing other users' requests.
    current = await db.scalar(
        select(VerificationRequest).where(
            VerificationRequest.id == verification_id, VerificationRequest.user_id == user_id
        )
    )
    if current is None:
        raise VerificationNotFoundError()
    still_pending = (
        current.verified_at is None
        and current.superseded_at is None
        and current.expires_at > datetime.now(UTC)
    )
    if still_pending and current.attempts >= max_attempts:
        raise TooManyAttemptsError()
    raise InvalidTokenError()


def check_code(pending: PendingVerification, code: str) -> None:
    if not constant_time_equals(_code_digest(code, pending.id), pending.code_hash):
        remaining = max(0, get_settings().membership_verification_max_attempts - pending.attempts)
        raise BadRequestError(
            "That code isn't right. Check the latest verification email and try again.",
            code="invalid_code",
            details={"attempts_remaining": remaining},
        )


async def complete_verification(
    db: AsyncSession, user: User, pending: PendingVerification
) -> MembershipOut:
    """Record verification evidence on the membership and mark the request verified."""
    # D4c-2: a code sent before the switch was turned off can't be confirmed while it's off.
    # D4d-8: the shared switch lock is held until commit (see app.services.coordination).
    await verification_controls.assert_open(db, coordinate=True)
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

    now = datetime.now(UTC)
    # The guarded transition on the request is the gate: a concurrent confirm of the same
    # request waits on its row lock, then matches 0 rows. Any later failure (e.g. the 409
    # below) rolls this back with the rest of the transaction, so the request stays pending.
    marked = await db.scalar(
        update(VerificationRequest)
        .where(
            VerificationRequest.id == pending.id,
            VerificationRequest.user_id == user.id,
            VerificationRequest.verified_at.is_(None),
            VerificationRequest.superseded_at.is_(None),
            VerificationRequest.expires_at > func.now(),
        )
        .values(verified_at=now)
        .returning(VerificationRequest.id)
        .execution_options(synchronize_session=False)
    )
    if marked is None:  # superseded, used or expired concurrently
        raise InvalidTokenError()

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
        code_hash=request.code_hash,
        attempts=request.attempts,
        email_domain_id=request.email_domain_id,
        scope=request.scope,
        group_id=request.group_id,
    )
