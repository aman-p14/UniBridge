"""Checks made immediately before every delivery attempt, and the retry policy (D4e).

A verification email is sent only if, *at that moment*, its code is still the member's pending
code (not used, superseded or expired), verification isn't paused (D4c-2), and the domain and
the institution's link still accept it (not revoked or retired). Anything else is not sent:
``expired`` (past its deadline) or ``cancelled`` (invalidated). Every email honors its
``deliver_by`` deadline.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import EmailStatus
from app.models.membership import UniversityMembership, VerificationRequest
from app.models.notification import EmailOutbox
from app.services import verification_controls
from app.services.domains import accepted_domain

# Backoff for temporary failures (seconds), with +/-20% jitter; bounded by the deadline and
# EMAIL_MAX_ATTEMPTS.
BACKOFF = (30, 60, 120, 300, 900, 1800)


def next_retry(attempts: int, now: datetime, deliver_by: datetime | None) -> datetime | None:
    """When to try again after ``attempts`` failed tries, or None to stop."""
    if attempts >= get_settings().email_max_attempts:
        return None
    base = BACKOFF[min(attempts - 1, len(BACKOFF) - 1)] if attempts >= 1 else BACKOFF[0]
    retry = now + timedelta(seconds=base * random.uniform(0.8, 1.2))  # noqa: S311 - jitter
    if deliver_by is not None and retry >= deliver_by:
        return None
    return retry


async def blocker(
    db: AsyncSession, row: EmailOutbox, now: datetime
) -> tuple[EmailStatus, str] | None:
    """Why this row must not be sent now, as ``(final status, failure class)``, or None."""
    if row.deliver_by is not None and row.deliver_by <= now:
        return EmailStatus.EXPIRED, "deadline_passed"
    if row.verification_request_id is None:
        return None
    request = await db.get(VerificationRequest, row.verification_request_id)
    if request is None:
        return EmailStatus.CANCELLED, "verification_gone"
    if request.verified_at is not None:
        return EmailStatus.CANCELLED, "verification_used"
    if request.superseded_at is not None:
        return EmailStatus.CANCELLED, "verification_superseded"
    if request.expires_at <= now:
        return EmailStatus.EXPIRED, "code_expired"
    if await verification_controls.is_paused(db):
        return EmailStatus.CANCELLED, "verification_paused"
    university_id = await db.scalar(
        select(UniversityMembership.university_id).where(
            UniversityMembership.id == request.membership_id
        )
    )
    accepted = (
        await accepted_domain(db, university_id, request.email_domain) if university_id else None
    )
    if accepted is None or (
        request.email_domain_id is not None and accepted.domain_id != request.email_domain_id
    ):
        return EmailStatus.CANCELLED, "domain_not_accepted"
    return None


ADDRESS_PROBLEMS = frozenset({"bounced_hard", "complained", "recipient_suppressed"})


def member_status(row: EmailOutbox | None) -> str:
    """The coarse, neutral delivery state shown to the member who asked for the code (D4e-5)."""
    if row is None:
        return "sent"  # pruned after retention: it was finished long ago
    failure = row.failure_class or ""
    if row.status in (EmailStatus.PENDING, EmailStatus.SENDING):
        return "delayed" if row.last_error else "sending"
    if row.status is EmailStatus.SUPPRESSED or failure in ADDRESS_PROBLEMS:
        return "undeliverable"
    if row.status is EmailStatus.FAILED:
        if failure.startswith("permanent_recipient"):
            return "undeliverable"
        return "not_sent"
    if row.status is EmailStatus.EXPIRED:
        return "not_sent" if failure == "deadline_passed" else "closed"
    if row.status is EmailStatus.CANCELLED:
        return "closed"
    return "delayed" if failure == "bounced_soft" else "sent"


async def verification_delivery(
    db: AsyncSession, user_id: object, verification_id: object
) -> str | None:
    """None if this verification isn't the caller's (or doesn't exist)."""
    owner = await db.scalar(
        select(VerificationRequest.user_id).where(VerificationRequest.id == verification_id)
    )
    if owner is None or owner != user_id:
        return None
    row = await db.scalar(
        select(EmailOutbox)
        .where(EmailOutbox.verification_request_id == verification_id)
        .order_by(EmailOutbox.created_at.desc())
        .limit(1)
    )
    return member_status(row)
