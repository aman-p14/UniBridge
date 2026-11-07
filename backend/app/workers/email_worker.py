"""Outbox worker: delivers queued emails and runs periodic maintenance.

Run standalone (recommended in production):

    python -m app.workers.email_worker

or in-process with the API (development default, ``RUN_EMAIL_WORKER=true``).

Delivery is at-least-once: rows are claimed with ``FOR UPDATE SKIP LOCKED`` and a lease
(``locked_until``). A crashed worker's rows are reclaimed when the lease expires. Any number of
workers can run in parallel.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import make_msgid

from sqlalchemy import and_, delete, func, or_, select, update

from app.core.config import get_settings
from app.core.enums import EmailStatus
from app.core.logging import configure_logging
from app.core.security import decrypt_text
from app.db.session import get_sessionmaker
from app.models.notification import EmailOutbox
from app.models.ops import RateLimitBucket
from app.models.user import AuthToken, UserSession

logger = logging.getLogger("app.email_worker")

BATCH_SIZE = 20
LEASE = timedelta(minutes=5)
MAINTENANCE_EVERY = timedelta(minutes=10)
OUTBOX_RETENTION = timedelta(days=14)


def _scrub(row: EmailOutbox) -> None:
    """Drop address and content once an email is finished (they must not outlive their use)."""
    row.to_email = None
    row.subject = None
    row.body_text = None
    row.body_html = None


def _redact(error: str, address: str | None) -> str:
    message = error.replace(address, "<recipient>") if address else error
    return message[:500]


def _deliver_smtp(to_email: str, subject: str, body_text: str, body_html: str | None) -> None:
    settings = get_settings()
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to_email
    message["Subject"] = subject
    message["Message-ID"] = make_msgid(domain=settings.email_from.rsplit("@", 1)[-1].strip(">"))
    message.set_content(body_text)
    if body_html:
        message.add_alternative(body_html, subtype="html")
    context = ssl.create_default_context()
    if settings.smtp_ssl:
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host,
            settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            context=context,
        )
    else:
        client = smtplib.SMTP(
            settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds
        )
    with client:
        if settings.smtp_starttls and not settings.smtp_ssl:
            client.starttls(context=context)
        if settings.smtp_username and settings.smtp_password:
            client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(message)


async def _deliver(row: EmailOutbox) -> None:
    backend = get_settings().email_backend
    if row.to_email is None:
        raise RuntimeError("missing recipient")
    subject = decrypt_text(row.subject) or ""
    body_text = decrypt_text(row.body_text) or ""
    body_html = decrypt_text(row.body_html)
    if backend == "smtp":
        await asyncio.to_thread(_deliver_smtp, row.to_email, subject, body_text, body_html)
    elif backend == "console":
        logger.info(
            "email_console_delivery",
            extra={
                "to": row.to_email,
                "subject": subject,
                "category": row.category,
                "body": body_text,
            },
        )
    # backend == "none": drop silently (tests)


async def claim_batch() -> list[uuid.UUID]:
    """Claim due rows (pending, or 'sending' whose lease expired) and return their ids."""
    async with get_sessionmaker()() as db:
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


async def process_batch() -> int:
    """Claim and deliver one batch. Returns the number of rows processed."""
    settings = get_settings()
    ids = await claim_batch()
    for email_id in ids:
        async with get_sessionmaker()() as db:
            row = await db.get(EmailOutbox, email_id)
            if row is None or row.status is not EmailStatus.SENDING:
                continue
            try:
                await _deliver(row)
            except Exception as exc:
                row.last_error = _redact(f"{type(exc).__name__}: {exc}", row.to_email)
                row.locked_until = None
                if row.attempts >= settings.email_max_attempts:
                    row.status = EmailStatus.FAILED
                    logger.error("email_failed", extra={"email_id": str(row.id)})
                    if not settings.retain_sent_email_bodies:
                        _scrub(row)
                else:
                    row.status = EmailStatus.PENDING
                    row.next_attempt_at = datetime.now(UTC) + timedelta(
                        seconds=min(3600, 30 * 2**row.attempts)
                    )
            else:
                row.status = EmailStatus.SENT
                row.sent_at = datetime.now(UTC)
                row.locked_until = None
                if not settings.retain_sent_email_bodies:
                    _scrub(row)
            await db.commit()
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
        await db.execute(
            delete(EmailOutbox).where(
                EmailOutbox.status.in_([EmailStatus.SENT, EmailStatus.FAILED]),
                EmailOutbox.created_at < now - OUTBOX_RETENTION,
            )
        )
        await db.commit()
    from app.workers import maintenance

    await maintenance.run_all(now)


async def run_worker() -> None:
    settings = get_settings()
    last_maintenance = datetime.min.replace(tzinfo=UTC)
    while True:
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
        if processed < BATCH_SIZE:
            await asyncio.sleep(settings.email_worker_poll_seconds)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    logger.info("email_worker_started", extra={"backend": settings.email_backend})
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
