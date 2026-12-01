"""The email worker when delivery fails (master audit, phase 11): retries with backoff, never
loses or duplicates a queued email, keeps the recipient out of error text, and gives up after
``EMAIL_MAX_ATTEMPTS`` with the content scrubbed. Uses committed rows (the worker runs its own
sessions) and removes them afterwards."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import get_settings
from app.core.enums import EmailStatus
from app.models.notification import EmailOutbox
from app.services.email import enqueue_email, question_answered_email, read_field
from app.services.email_transport import OutgoingEmail
from app.workers import email_worker

ADDRESS = "worker.test@example.com"


@pytest.fixture
async def queued(engine: AsyncEngine) -> AsyncIterator[uuid.UUID]:
    key = f"worker-test:{uuid.uuid4()}"
    async with AsyncSession(engine) as setup:
        await enqueue_email(
            setup,
            to_email=ADDRESS,
            content=question_answered_email("Ana", str(uuid.uuid4())),
            category="question_answered",
            dedupe_key=key,
        )
        await setup.commit()
    async with AsyncSession(engine) as read:
        row = (
            await read.execute(EmailOutbox.__table__.select().where(EmailOutbox.dedupe_key == key))
        ).one()
    try:
        yield row.id
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(EmailOutbox).where(EmailOutbox.id == row.id))
            await cleanup.commit()


async def load(engine: AsyncEngine, email_id: uuid.UUID) -> EmailOutbox:
    async with AsyncSession(engine, expire_on_commit=False) as session:
        row = await session.get(EmailOutbox, email_id)
        assert row is not None
        return row


async def make_due(engine: AsyncEngine, email_id: uuid.UUID) -> None:
    async with AsyncSession(engine) as session:
        await session.execute(
            update(EmailOutbox)
            .where(EmailOutbox.id == email_id)
            .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.commit()


async def test_a_failing_delivery_is_retried_with_backoff_then_marked_failed_and_scrubbed(
    engine: AsyncEngine, queued: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "email_max_attempts", 3)
    monkeypatch.setattr(settings, "email_retain_sent_bodies", False)
    calls: list[str] = []

    async def smtp_down(email: OutgoingEmail) -> None:
        calls.append(email.outbox_id)
        assert email.to == ADDRESS  # decrypted only for the transport
        raise ConnectionRefusedError(f"SMTP refused mail for {email.to}")

    monkeypatch.setattr(email_worker, "_deliver", smtp_down)

    await email_worker.process_batch()
    row = await load(engine, queued)
    assert (row.status, row.attempts) == (EmailStatus.PENDING, 1)
    # Backoff: 30 s with up to 20% jitter (D4e).
    assert row.next_attempt_at > datetime.now(UTC) + timedelta(seconds=20)
    # Kept (encrypted, never plain) for the next attempt.
    assert read_field(row, "to_email") == ADDRESS and row.body_text
    assert ADDRESS not in (row.to_email or "")
    # Only the classification is stored: no provider text, so no address.
    assert row.last_error == "temporary:connection"
    # Not due yet: a second pass doesn't touch it.
    await email_worker.process_batch()
    assert len(calls) == 1

    for attempt in (2, 3):
        await make_due(engine, queued)
        await email_worker.process_batch()
        row = await load(engine, queued)
        assert row.attempts == attempt
    assert row.status is EmailStatus.FAILED
    assert row.failure_class == "temporary_exhausted"
    assert (row.to_email, row.subject, row.body_text, row.body_html) == (None, None, None, None)
    assert ADDRESS not in (row.last_error or "")
    assert len(calls) == 3  # each attempt delivered once, never twice


async def test_a_recovered_mail_server_delivers_the_queued_email_exactly_once(
    engine: AsyncEngine, queued: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivered: list[str] = []
    failures = iter([TimeoutError("timed out")])

    async def flaky(email: OutgoingEmail) -> None:
        error = next(failures, None)
        if error is not None:
            raise error
        delivered.append(email.outbox_id)

    monkeypatch.setattr(email_worker, "_deliver", flaky)
    await email_worker.process_batch()
    await make_due(engine, queued)
    await email_worker.process_batch()
    await email_worker.process_batch()  # nothing left to do
    row = await load(engine, queued)
    assert row.status is EmailStatus.SENT and row.sent_at is not None
    assert delivered == [str(queued)]


async def test_a_crashed_worker_s_lease_expires_and_the_email_is_picked_up_again(
    engine: AsyncEngine, queued: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivered: list[str] = []

    async def ok(email: OutgoingEmail) -> None:
        delivered.append(email.outbox_id)

    monkeypatch.setattr(email_worker, "_deliver", ok)
    # Another worker claimed it and died mid-send: the row is "sending" with a live lease.
    async with AsyncSession(engine) as session:
        await session.execute(
            update(EmailOutbox)
            .where(EmailOutbox.id == queued)
            .values(
                status=EmailStatus.SENDING,
                attempts=1,
                locked_until=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
        await session.commit()
    await email_worker.process_batch()
    assert delivered == []  # not stolen while the lease is valid
    async with AsyncSession(engine) as session:
        await session.execute(
            update(EmailOutbox)
            .where(EmailOutbox.id == queued)
            .values(locked_until=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.commit()
    await email_worker.process_batch()
    assert delivered == [str(queued)]
    assert (await load(engine, queued)).status is EmailStatus.SENT
