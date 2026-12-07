"""Outbox worker: delivers queued emails and runs periodic maintenance.

Run standalone (recommended in production):

    python -m app.workers.email_worker

or in-process with the API (development default, ``RUN_EMAIL_WORKER=true``).

Delivery runs as the mailer role (security plan, stage D1: ``MAILER_DATABASE_URL``), the only
role that receives a verification code, and only for the address it was issued to; the worker
fills it into the queued email just before sending. Maintenance runs as the public role.

Delivery is at-least-once: rows are claimed with ``FOR UPDATE SKIP LOCKED`` and a lease
(``locked_until``). A crashed worker's rows are reclaimed when the lease expires. Any number of
workers can run in parallel.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import envelope
from app.core.config import get_settings
from app.core.enums import EmailStatus, SuppressionReason
from app.core.exceptions import AppError
from app.core.logging import configure_logging
from app.db.session import get_mailer_sessionmaker, get_sessionmaker
from app.models.notification import EmailOutbox
from app.models.ops import RateLimitBucket
from app.models.user import AuthToken, UserSession
from app.services import email as email_service
from app.services import email_delivery, email_suppression, email_transport
from app.services.identity import normalize_institutional_email

logger = logging.getLogger("app.email_worker")

BATCH_SIZE = 20
LEASE = timedelta(minutes=5)
MAINTENANCE_EVERY = timedelta(minutes=10)
OUTBOX_RETENTION = timedelta(days=14)  # D4e-8: outbox metadata at most 14 days
FINAL_STATES = (
    EmailStatus.SENT,
    EmailStatus.FAILED,
    EmailStatus.SUPPRESSED,
    EmailStatus.EXPIRED,
    EmailStatus.CANCELLED,
)


def _scrub(row: EmailOutbox) -> None:
    """Drop address and content once an email is finished (they must not outlive their use)."""
    row.to_email = None
    row.subject = None
    row.body_text = None
    row.body_html = None


async def _deliver(email: email_transport.OutgoingEmail) -> None:
    """Hand one message to the configured transport (patched in tests)."""
    await email_transport.send(email)


async def claim_batch() -> list[uuid.UUID]:
    """Claim due rows (pending, or 'sending' whose lease expired) and return their ids."""
    async with get_mailer_sessionmaker()() as db:
        due = (
            select(EmailOutbox.id)
            .where(
                or_(
                    and_(
                        EmailOutbox.status == EmailStatus.PENDING,
                        EmailOutbox.next_attempt_at <= func.now(),
                    ),
                    and_(
                        EmailOutbox.status == EmailStatus.SENDING,
                        EmailOutbox.locked_until < func.now(),
                    ),
                )
            )
            .order_by(EmailOutbox.next_attempt_at)
            .limit(BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )
        ids = list(
            (
                await db.execute(
                    update(EmailOutbox)
                    .where(EmailOutbox.id.in_(due.scalar_subquery()))
                    .values(
                        status=EmailStatus.SENDING,
                        locked_until=datetime.now(UTC) + LEASE,
                        attempts=EmailOutbox.attempts + 1,
                    )
                    .returning(EmailOutbox.id)
                )
            ).scalars()
        )
        await db.commit()
        return ids


async def _finish(row: EmailOutbox, status: EmailStatus, failure_class: str | None) -> None:
    """A final state: record why, release the lease and clear the recipient and content
    (D4e-3), except sent mail where local development keeps bodies for the dev outbox."""
    row.status = status
    row.failure_class = failure_class
    row.locked_until = None
    if status is EmailStatus.SENT:
        row.sent_at = datetime.now(UTC)
    if status is not EmailStatus.SENT or not get_settings().retain_sent_email_bodies:
        _scrub(row)


async def process_row(email_id: uuid.UUID) -> None:
    """Deliver one claimed row. The row stays locked while it's sent, so another worker can't
    reclaim it mid-send (its claim skips locked rows); delivery stays at-least-once."""
    async with get_mailer_sessionmaker()() as db:
        row = await db.get(EmailOutbox, email_id, with_for_update={"skip_locked": True})
        if row is None or row.status is not EmailStatus.SENDING:
            return
        await deliver_row(db, row)
        await db.commit()


async def deliver_row(db: AsyncSession, row: EmailOutbox) -> None:
    """One attempt for a claimed (locked, 'sending') row: decrypt, re-check that it may still be
    sent, send, then record the outcome. The caller commits."""
    now = datetime.now(UTC)
    if row.attempts > get_settings().email_max_attempts:
        # Claimed again after crashes (each claim counts an attempt): stop, unsent. Bounds how
        # often a row whose send outcome was never recorded can be sent again.
        logger.error("email_failed", extra={"email_id": str(row.id), "reason": "attempts"})
        await _finish(row, EmailStatus.FAILED, "attempts_exhausted")
        return
    try:
        address = email_service.open_field(row, "to_email")
        subject = email_service.open_field(row, "subject") or ""
        body_text = email_service.open_field(row, "body_text") or ""
        body_html = email_service.open_field(row, "body_html")
    except envelope.EnvelopeError:
        # Unknown key version or tampering: never send something we can't authenticate.
        logger.error("email_undecryptable", extra={"email_id": str(row.id)})
        await _finish(row, EmailStatus.FAILED, "undecryptable")
        return
    if not address:
        await _finish(row, EmailStatus.FAILED, "missing_recipient")
        return
    stop = await email_delivery.blocker(db, row, now)
    if stop is not None:
        await _finish(row, *stop)
        return
    if await email_suppression.is_suppressed(db, address, now):
        await _finish(row, EmailStatus.SUPPRESSED, "recipient_suppressed")
        return
    if row.verification_request_id is not None:
        released = await release_proof(db, row.verification_request_id, address)
        if released is None:
            await _finish(row, EmailStatus.CANCELLED, "verification_refused")
            return
        subject, body_text, body_html = (
            _fill(value, *released) for value in (subject, body_text, body_html)
        )
        subject, body_text = subject or "", body_text or ""
    message = email_transport.OutgoingEmail(
        outbox_id=str(row.id),
        attempt=row.attempts,
        to=address,
        subject=subject,
        text=body_text,
        html=body_html,
        category=row.category,
    )
    try:
        await _deliver(message)
        result = email_transport.SENT
    except Exception as exc:
        result = email_transport.classify(exc)
    if result.outcome is email_transport.Outcome.SENT:
        row.last_error = None
        await _finish(row, EmailStatus.SENT, None)
        if row.verification_request_id is not None and row.body_text is not None:
            # Local development keeps sent bodies (the dev outbox); refused when deployed.
            row.subject = email_service.seal_field(row.id, "subject", subject)
            row.body_text = email_service.seal_field(row.id, "body_text", body_text)
            row.body_html = email_service.seal_field(row.id, "body_html", body_html)
    elif result.outcome is email_transport.Outcome.PERMANENT:
        row.last_error = result.summary
        logger.error("email_failed", extra={"email_id": str(row.id), "reason": result.summary})
        if result.recipient_rejected:
            await email_suppression.suppress(
                db, address, SuppressionReason.HARD_BOUNCE, now, source="smtp"
            )
        await _finish(row, EmailStatus.FAILED, f"permanent_{result.reason}")
    else:
        row.last_error = result.summary
        retry = email_delivery.next_retry(row.attempts, now, row.deliver_by)
        if retry is None:
            past_deadline = row.deliver_by is not None and row.attempts < (
                get_settings().email_max_attempts
            )
            logger.error("email_failed", extra={"email_id": str(row.id), "reason": result.summary})
            await _finish(
                row,
                EmailStatus.EXPIRED if past_deadline else EmailStatus.FAILED,
                "deadline_passed" if past_deadline else "temporary_exhausted",
            )
        else:
            row.status = EmailStatus.PENDING
            row.next_attempt_at = retry
            row.locked_until = None


async def release_proof(
    db: AsyncSession, request_id: uuid.UUID, address: str
) -> tuple[str, str] | None:
    """The code and link token, released by the database only for the address the request was
    issued to (and only to the mailer role). None if it refuses."""
    try:
        identity = normalize_institutional_email(address).identity_hash
        async with db.begin_nested():
            row = (
                await db.execute(
                    text(
                        "SELECT code, token FROM unibridge_verification_release("
                        ":request, :recipient, :identity)"
                    ),
                    {"request": request_id, "recipient": address, "identity": identity},
                )
            ).one()
    except (DBAPIError, AppError):
        logger.error("verification_release_refused", extra={"verification_id": str(request_id)})
        return None
    return row.code, row.token


def _fill(value: str | None, code: str, token: str) -> str | None:
    if value is None:
        return None
    return value.replace(email_service.VERIFICATION_CODE_SLOT, code).replace(
        email_service.VERIFICATION_TOKEN_SLOT, token
    )


async def process_batch() -> int:
    """Claim and deliver one batch. Returns the number of rows processed."""
    ids = await claim_batch()
    for email_id in ids:
        await process_row(email_id)
    return len(ids)


async def run_maintenance() -> None:
    """Prune expired sessions/tokens, stale rate-limit windows and finished outbox rows, then
    run the domain retention jobs registered in ``app.workers.maintenance``."""
    now = datetime.now(UTC)
    async with get_sessionmaker()() as db:
        await db.execute(
            delete(RateLimitBucket).where(RateLimitBucket.window_start < now - timedelta(days=2))
        )
        await db.execute(
            delete(UserSession).where(
                or_(UserSession.expires_at < now, UserSession.revoked_at < now - timedelta(days=7))
            )
        )
        await db.execute(delete(AuthToken).where(AuthToken.expires_at < now - timedelta(days=1)))
        # Stage D1: attempt counters of verifications that can no longer be redeemed.
        await db.execute(text("SELECT unibridge_verification_sweep()"))
        await db.execute(
            delete(EmailOutbox).where(
                EmailOutbox.status.in_(FINAL_STATES),
                EmailOutbox.created_at < now - OUTBOX_RETENTION,
            )
        )
        await db.commit()
    from app.workers import maintenance

    await maintenance.run_all(now)


async def run_worker(stop: asyncio.Event | None = None) -> None:
    """Deliver and maintain until cancelled or, when given, until ``stop`` is set. A stop lets the
    batch in progress finish (each message handed to the provider is recorded as sent) and then
    returns, instead of being killed mid-send and sending that message again after its lease."""
    settings = get_settings()
    stop = stop or asyncio.Event()
    last_maintenance = datetime.min.replace(tzinfo=UTC)
    while not stop.is_set():
        try:
            processed = await process_batch()
            if datetime.now(UTC) - last_maintenance >= MAINTENANCE_EVERY:
                await run_maintenance()
                last_maintenance = datetime.now(UTC)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("email_worker_iteration_failed")
            processed = 0
        if processed < BATCH_SIZE and not stop.is_set():
            # Sleep, but wake at once for a stop.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=settings.email_worker_poll_seconds)


async def _run_until_signalled() -> None:
    """The standalone worker: SIGTERM (a deploy or restart) or SIGINT stops it cleanly."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    signals = (signal.SIGTERM, signal.SIGINT)
    for signum in signals:
        loop.add_signal_handler(signum, stop.set)
    try:
        await run_worker(stop)
    finally:
        for signum in signals:
            loop.remove_signal_handler(signum)
    logger.info("email_worker_stopped")


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    logger.info("email_worker_started", extra={"backend": settings.email_backend})
    asyncio.run(_run_until_signalled())


if __name__ == "__main__":
    main()
