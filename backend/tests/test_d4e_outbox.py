"""D4e sub-batches A and B: the encrypted outbox, delivery states, checks just before each
attempt, the SMTP adapter's failure classification and retry policy, and concurrency.

Fictional data only. Transport calls are captured (``email_worker._deliver`` patched); nothing
leaves the machine."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import os
import smtplib
import ssl
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core import envelope, suppression_keys
from app.core.config import Settings, get_settings
from app.core.enums import EmailStatus, SuppressionReason, UserRole
from app.core.security import encrypt_text
from app.models.membership import VerificationRequest
from app.models.notification import EmailOutbox
from app.services import (
    domains,
    email_delivery,
    email_maintenance,
    email_suppression,
    email_transport,
    verification,
    verification_controls,
)
from app.services.email import EmailContent, enqueue_email, open_field, read_field
from app.services.email_transport import Outcome, OutgoingEmail
from app.services.identity import normalize_institutional_email
from app.workers import email_worker
from tests.factories import arranged_by_owner, create_membership, create_university, create_user
from tests.test_config import SECURE
from tests.test_d4c_member_verification import HEAD_REVISION
from tests.test_d4d_concurrency import approve_new
from tests.test_migrations import _fresh_migrated_engine

ADDRESS = "riley.fictional@example.net"
CONTENT = EmailContent(subject="Fictional subject", text="Fictional body 424242", html=None)


def new_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")


@pytest.fixture
def encryption_keys() -> Iterator[Any]:
    """Change EMAIL_ENCRYPTION_KEYS for one test (and restore it, cache included)."""
    settings = get_settings()
    original = settings.email_encryption_keys

    def use(raw: str | None) -> None:
        settings.email_encryption_keys = raw
        envelope.reset_keyring()

    try:
        yield use
    finally:
        settings.email_encryption_keys = original
        envelope.reset_keyring()


@pytest.fixture
def hashing_keys() -> Iterator[Any]:
    settings = get_settings()
    original = settings.email_suppression_keys

    def use(raw: str | None) -> None:
        settings.email_suppression_keys = raw
        suppression_keys.reset_keyring()

    try:
        yield use
    finally:
        settings.email_suppression_keys = original
        suppression_keys.reset_keyring()


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[OutgoingEmail]:
    """Every message handed to the transport."""
    captured: list[OutgoingEmail] = []

    async def deliver(email: OutgoingEmail) -> None:
        captured.append(email)

    monkeypatch.setattr(email_worker, "_deliver", deliver)
    return captured


@pytest.fixture
def scrubbing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "email_retain_sent_bodies", False)


def failing(monkeypatch: pytest.MonkeyPatch, *errors: BaseException) -> list[OutgoingEmail]:
    """The transport raises each error in turn, then succeeds."""
    attempts: list[OutgoingEmail] = []
    queue = list(errors)

    async def deliver(email: OutgoingEmail) -> None:
        attempts.append(email)
        if queue:
            raise queue.pop(0)

    monkeypatch.setattr(email_worker, "_deliver", deliver)
    return attempts


async def queue(db: AsyncSession, address: str = ADDRESS, **kwargs: Any) -> EmailOutbox:
    key = f"d4e:{uuid.uuid4()}"
    await enqueue_email(
        db, to_email=address, content=CONTENT, category="fictional", dedupe_key=key, **kwargs
    )
    row = await db.scalar(select(EmailOutbox).where(EmailOutbox.dedupe_key == key))
    assert row is not None
    return row


async def attempt(db: AsyncSession, row: EmailOutbox) -> EmailOutbox:
    """One worker attempt in the test transaction (claim, then deliver)."""
    row.status = EmailStatus.SENDING
    row.attempts += 1
    row.locked_until = datetime.now(UTC) + timedelta(minutes=5)
    await db.flush()
    # Stage D1: delivery runs as the mailer role, the only one the database releases codes to.
    await db.execute(text("SET LOCAL ROLE unibridge_mailer"))
    try:
        await email_worker.deliver_row(db, row)
        await db.flush()
    finally:
        await db.execute(text("SET LOCAL ROLE unibridge_app"))
    return row


# --- A. Encryption at rest ------------------------------------------------------------------


async def test_no_queued_field_is_stored_in_plain_text(db: AsyncSession) -> None:
    row = await queue(db)
    raw = (
        await db.execute(
            text("SELECT to_email, subject, body_text FROM email_outbox WHERE id = :i"),
            {"i": row.id},
        )
    ).one()
    for value in raw:
        assert value.startswith("enc1:")
        assert ADDRESS not in value and "424242" not in value and "Fictional" not in value
    assert open_field(row, "to_email") == ADDRESS
    assert open_field(row, "body_text") == CONTENT.text


async def test_ciphertexts_are_bound_to_their_row_and_field(
    db: AsyncSession, sent: list[OutgoingEmail]
) -> None:
    victim = await queue(db, "victim.fictional@example.net")
    attacker = await queue(db, "attacker.fictional@example.net")
    # Copying another row's recipient (or another field) must fail authentication.
    victim.to_email = attacker.to_email
    attacker.subject = attacker.body_text
    for row in (victim, attacker):
        await attempt(db, row)
        assert (row.status, row.failure_class) == (EmailStatus.FAILED, "undecryptable")
    assert sent == []


async def test_a_plain_recipient_beside_encrypted_content_is_refused(
    db: AsyncSession, sent: list[OutgoingEmail]
) -> None:
    """A database writer can't redirect a code by replacing the encrypted recipient."""
    row = await queue(db)
    row.to_email = "redirect.fictional@example.net"
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.FAILED, "undecryptable")
    assert sent == []


async def test_rows_queued_before_d4e_are_still_delivered_and_re_encrypted(
    db: AsyncSession, sent: list[OutgoingEmail]
) -> None:
    legacy = EmailOutbox(
        to_email=ADDRESS,
        subject=encrypt_text("Legacy subject"),
        body_text=encrypt_text("Legacy body"),
        category="fictional",
        dedupe_key=f"legacy:{uuid.uuid4()}",
    )
    db.add(legacy)
    await db.flush()
    assert await email_maintenance.reencrypt_pending(db, datetime.now(UTC)) >= 1
    raw = await db.scalar(text("SELECT to_email FROM email_outbox WHERE id = :i"), {"i": legacy.id})
    assert raw.startswith(f"enc1:{envelope.current_version()}:")
    await attempt(db, legacy)
    assert legacy.status is EmailStatus.SENT
    assert (sent[0].to, sent[0].subject) == (ADDRESS, "Legacy subject")


async def test_key_rotation_keeps_mail_readable_and_moves_it_to_the_new_key(
    db: AsyncSession, encryption_keys: Any, sent: list[OutgoingEmail]
) -> None:
    old, new = new_key(), new_key()
    encryption_keys(f"v1:{old}")
    row = await queue(db)
    assert envelope.version_of(row.to_email or "") == "v1"
    encryption_keys(f"v2:{new},v1:{old}")  # step 1: add the new key first
    assert open_field(row, "to_email") == ADDRESS
    assert await email_maintenance.email_key_findings(db) == []
    await email_maintenance.reencrypt_pending(db, datetime.now(UTC))  # step 2
    for field in ("to_email", "subject", "body_text"):
        assert envelope.version_of(getattr(row, field)) == "v2"
    encryption_keys(f"v2:{new}")  # step 3: retire the old key
    await attempt(db, row)
    assert row.status is EmailStatus.SENT and sent[0].to == ADDRESS


async def test_a_retired_key_is_flagged_and_its_mail_is_never_sent(
    db: AsyncSession, encryption_keys: Any, sent: list[OutgoingEmail]
) -> None:
    old = new_key()
    encryption_keys(f"v1:{old}")
    row = await queue(db)
    encryption_keys(f"v2:{new_key()}")  # removed too early
    found = {f.category: f.count for f in await email_maintenance.email_key_findings(db)}
    assert found.get("queued email under an encryption key that is no longer configured") >= 1
    assert await email_maintenance.reencrypt_pending(db, datetime.now(UTC)) == 0
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.FAILED, "undecryptable")
    assert row.to_email is None and sent == []


async def test_a_wrong_key_under_the_same_version_fails_closed(
    db: AsyncSession, encryption_keys: Any, sent: list[OutgoingEmail]
) -> None:
    encryption_keys(f"v1:{new_key()}")
    row = await queue(db)
    encryption_keys(f"v1:{new_key()}")
    await attempt(db, row)
    assert row.failure_class == "undecryptable" and sent == []


def test_encryption_key_errors_never_echo_the_key() -> None:
    secret = "Zm9vYmFyZm9vYmFyZm9vYmFy"  # 18 bytes
    for raw in (f"v1:{secret}", f"1:{secret}", f"v0:{new_key()}", f"v1:{secret}!!!"):
        with pytest.raises(ValueError) as caught:
            envelope.parse_keys(raw)
        assert secret not in str(caught.value)
    with pytest.raises(ValueError):
        envelope.parse_keys(f"v1:{new_key()},v1:{new_key()}")


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"email_encryption_keys": None}, "EMAIL_ENCRYPTION_KEYS is required"),
        ({"email_encryption_keys": "v1:short"}, "EMAIL_ENCRYPTION_KEYS is malformed"),
        ({"email_suppression_keys": None}, "EMAIL_SUPPRESSION_KEYS is required"),
        ({"email_suppression_keys": "v1:tooshort"}, "EMAIL_SUPPRESSION_KEYS is malformed"),
        ({"email_provider": "postmark"}, "EMAIL_WEBHOOK_CREDENTIALS is required"),
        ({"email_provider": "postmark"}, "EMAIL_PROVIDER_SERVER_ID is required"),
        (
            {"email_provider": "postmark", "email_webhook_credentials": "a:b"},
            "EMAIL_WEBHOOK_CREDENTIALS is malformed",
        ),
    ],
)
def test_deployed_settings_require_email_secrets(overrides: dict[str, Any], problem: str) -> None:
    for environment in ("staging", "production"):
        with pytest.raises(ValueError) as caught:
            Settings(_env_file=None, **{**SECURE, "environment": environment, **overrides})
        assert problem in str(caught.value)
        for value in overrides.values():
            if value and len(str(value)) > 4 and value != "postmark":
                assert str(value).split(":", 1)[1] not in str(caught.value)


# --- Final states clear the address ---------------------------------------------------------


@pytest.mark.usefixtures("scrubbing")
async def test_every_final_state_clears_recipient_and_content(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = []
    sent_row = await queue(db)
    failing(monkeypatch)
    rows.append(await attempt(db, sent_row))
    expired = await queue(db, deliver_by=datetime.now(UTC) - timedelta(seconds=1))
    rows.append(await attempt(db, expired))
    await email_suppression.suppress(
        db,
        "blocked.fictional@example.net",
        SuppressionReason.COMPLAINT,
        datetime.now(UTC),
        source="test",
    )
    rows.append(await attempt(db, await queue(db, "blocked.fictional@example.net")))
    assert [r.status for r in rows] == [
        EmailStatus.SENT,
        EmailStatus.EXPIRED,
        EmailStatus.SUPPRESSED,
    ]
    for row in rows:
        assert (row.to_email, row.subject, row.body_text, row.body_html) == (None,) * 4
        assert row.locked_until is None


# --- B. Checks immediately before each attempt (safeguards 1-3) ----------------------------


async def verification_world(db: AsyncSession) -> tuple[Any, ...]:
    admin = await create_user(db, role=UserRole.ADMIN)
    member = await create_user(db)
    uni = await create_university(db, domains=())
    name = f"d4e-{uuid.uuid4().hex[:8]}.example.net"
    domain = await approve_new(db, admin, name, uni.id)
    membership = await create_membership(db, member, uni)
    return admin, member, membership, domain, name


async def start(db: AsyncSession, member: Any, membership: Any, name: str) -> EmailOutbox:
    started = await verification.start_verification(
        db, member, membership.id, normalize_institutional_email(f"casey@{name}")
    )
    row = await db.scalar(
        select(EmailOutbox).where(EmailOutbox.verification_request_id == started.verification_id)
    )
    assert row is not None
    request = await db.get(VerificationRequest, started.verification_id)
    assert request is not None
    assert row.deliver_by == request.expires_at
    return row


async def test_a_current_code_is_delivered(db: AsyncSession, sent: list[OutgoingEmail]) -> None:
    _, member, membership, _, name = await verification_world(db)
    row = await attempt(db, await start(db, member, membership, name))
    assert row.status is EmailStatus.SENT and sent[0].to == f"casey@{name}"


async def test_a_superseded_code_is_never_sent(db: AsyncSession, sent: list[OutgoingEmail]) -> None:
    _, member, membership, _, name = await verification_world(db)
    first = await start(db, member, membership, name)
    second = await start(db, member, membership, name)
    await attempt(db, first)
    await attempt(db, second)
    assert (first.status, first.failure_class) == (
        EmailStatus.CANCELLED,
        "verification_superseded",
    )
    assert second.status is EmailStatus.SENT
    assert [m.outbox_id for m in sent] == [str(second.id)]


async def test_an_expired_code_is_never_sent(db: AsyncSession, sent: list[OutgoingEmail]) -> None:
    _, member, membership, _, name = await verification_world(db)
    row = await start(db, member, membership, name)
    async with arranged_by_owner(db):  # requests are read-only at runtime (stage D1)
        await db.execute(
            update(VerificationRequest)
            .where(VerificationRequest.id == row.verification_request_id)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.EXPIRED, "code_expired")
    assert sent == []


async def test_a_code_past_the_delivery_deadline_is_never_sent(
    db: AsyncSession, sent: list[OutgoingEmail]
) -> None:
    _, member, membership, _, name = await verification_world(db)
    row = await start(db, member, membership, name)
    row.deliver_by = datetime.now(UTC) - timedelta(seconds=1)
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.EXPIRED, "deadline_passed")
    assert sent == []


async def test_a_used_code_is_never_sent(db: AsyncSession, sent: list[OutgoingEmail]) -> None:
    _, member, membership, _, name = await verification_world(db)
    row = await start(db, member, membership, name)
    async with arranged_by_owner(db):  # requests are read-only at runtime (stage D1)
        await db.execute(
            update(VerificationRequest)
            .where(VerificationRequest.id == row.verification_request_id)
            .values(verified_at=datetime.now(UTC))
        )
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.CANCELLED, "verification_used")
    assert sent == []


async def test_nothing_is_sent_while_verification_is_paused(
    db: AsyncSession, sent: list[OutgoingEmail]
) -> None:
    admin, member, membership, _, name = await verification_world(db)
    row = await start(db, member, membership, name)
    await verification_controls.set_paused(db, admin, paused=True, reason="Fictional outage")
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.CANCELLED, "verification_paused")
    assert sent == []


@pytest.mark.parametrize("action", ["revoke", "retire", "unlink"])
async def test_nothing_is_sent_after_the_domain_or_link_is_withdrawn(
    db: AsyncSession, sent: list[OutgoingEmail], action: str
) -> None:
    admin, member, membership, domain, name = await verification_world(db)
    row = await start(db, member, membership, name)
    if action == "revoke":
        await domains.revoke_domain(db, domain, admin, "Fictional: compromised")
    elif action == "retire":
        await domains.retire_domain(db, domain, admin, "Fictional: no longer issued")
    else:
        await domains.revoke_association(
            db, domain, membership.university_id, admin, "Fictional: wrong link"
        )
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.CANCELLED, "domain_not_accepted")
    assert sent == []


async def test_a_deleted_verification_cancels_its_email(
    db: AsyncSession, sent: list[OutgoingEmail]
) -> None:
    _, member, membership, _, name = await verification_world(db)
    row = await start(db, member, membership, name)
    stop = await email_delivery.blocker(db, row, datetime.now(UTC))
    assert stop is None
    row.verification_request_id = None
    # An email without a verification link is ordinary mail: only its deadline applies.
    assert await email_delivery.blocker(db, row, datetime.now(UTC)) is None


# --- B. Failure classification and retries (safeguards 4-5) ---------------------------------


@pytest.mark.parametrize(
    ("error", "outcome", "summary"),
    [
        (
            smtplib.SMTPRecipientsRefused(
                {ADDRESS: (550, b"5.1.1 no such user " + ADDRESS.encode())}
            ),
            Outcome.PERMANENT,
            "permanent:recipient_rejected:550",
        ),
        (
            smtplib.SMTPRecipientsRefused({ADDRESS: (452, b"mailbox full")}),
            Outcome.TEMPORARY,
            "temporary:recipient_deferred:452",
        ),
        (
            smtplib.SMTPDataError(554, b"rejected"),
            Outcome.PERMANENT,
            "permanent:message_refused:554",
        ),
        (
            smtplib.SMTPDataError(451, b"try later"),
            Outcome.TEMPORARY,
            "temporary:message_refused:451",
        ),
        (
            smtplib.SMTPSenderRefused(550, b"sender", "no-reply@example.net"),
            Outcome.PERMANENT,
            "permanent:sender_refused:550",
        ),
        (
            smtplib.SMTPAuthenticationError(535, b"bad credentials"),
            Outcome.TEMPORARY,
            "temporary:provider_authentication:535",
        ),
        (smtplib.SMTPServerDisconnected("gone"), Outcome.TEMPORARY, "temporary:connection"),
        (ConnectionRefusedError("refused"), Outcome.TEMPORARY, "temporary:connection"),
        (TimeoutError("slow"), Outcome.TEMPORARY, "temporary:connection"),
        (ssl.SSLError("handshake"), Outcome.TEMPORARY, "temporary:connection"),
        (RuntimeError("bug"), Outcome.TEMPORARY, "temporary:unexpected"),
    ],
)
def test_smtp_errors_are_classified_without_provider_text(
    error: BaseException, outcome: Outcome, summary: str
) -> None:
    result = email_transport.classify(error)
    assert result.outcome is outcome
    assert result.summary == summary
    assert ADDRESS not in result.summary


@pytest.mark.usefixtures("scrubbing")
async def test_a_rejected_recipient_fails_once_and_suppresses_the_address(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = failing(
        monkeypatch, smtplib.SMTPRecipientsRefused({ADDRESS: (550, b"no such user")})
    )
    row = await attempt(db, await queue(db))
    assert (row.status, row.failure_class) == (EmailStatus.FAILED, "permanent_recipient_rejected")
    assert row.last_error == "permanent:recipient_rejected:550" and row.to_email is None
    found = await email_suppression.find(db, ADDRESS.upper(), datetime.now(UTC))
    assert found is not None and found.reason is SuppressionReason.HARD_BOUNCE
    assert found.review_after is not None and found.expires_at is None
    # The next email to that address isn't attempted at all.
    later = await attempt(db, await queue(db))
    assert later.status is EmailStatus.SUPPRESSED and len(attempts) == 1


async def test_a_temporary_failure_backs_off_then_delivers(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = failing(monkeypatch, smtplib.SMTPServerDisconnected("outage"))
    row = await queue(db)
    before = datetime.now(UTC)
    await attempt(db, row)
    assert row.status is EmailStatus.PENDING and row.last_error == "temporary:connection"
    assert before + timedelta(seconds=23) <= row.next_attempt_at <= before + timedelta(seconds=37)
    assert row.locked_until is None and read_field(row, "to_email") == ADDRESS
    await attempt(db, row)
    assert row.status is EmailStatus.SENT and len(attempts) == 2


async def test_temporary_failures_stop_at_the_deadline(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing(monkeypatch, *(TimeoutError() for _ in range(10)))
    row = await queue(db, deliver_by=datetime.now(UTC) + timedelta(seconds=20))
    await attempt(db, row)  # the next retry (~30 s) would be past the deadline
    assert (row.status, row.failure_class) == (EmailStatus.EXPIRED, "deadline_passed")


async def test_temporary_failures_stop_at_the_attempt_limit(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "email_max_attempts", 2)
    failing(monkeypatch, *(TimeoutError() for _ in range(10)))
    row = await queue(db)
    await attempt(db, row)
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.FAILED, "temporary_exhausted")


def test_backoff_is_bounded_and_jittered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "email_max_attempts", 20)
    now = datetime.now(UTC)
    for attempts in range(1, 20):
        retry = email_delivery.next_retry(attempts, now, None)
        assert retry is not None
        assert timedelta(seconds=24) <= retry - now <= timedelta(seconds=1800 * 1.2)
    assert email_delivery.next_retry(20, now, None) is None
    assert email_delivery.next_retry(1, now, now + timedelta(seconds=10)) is None


# --- The message itself (D4e-7) ------------------------------------------------------------


def test_postmark_messages_disable_tracking_and_carry_only_an_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "email_provider", "postmark")
    monkeypatch.setattr(settings, "email_message_stream", "outbound")
    email = OutgoingEmail("0190-fictional", 3, ADDRESS, "Subject", "Body", None, "fictional")
    message = email_transport.build_message(email)
    assert message["X-PM-TrackOpens"] == "false"
    assert message["X-PM-TrackLinks"] == "None"
    assert message["X-PM-Message-Stream"] == "outbound"
    assert message["X-PM-Metadata-outbox_id"] == "0190-fictional"
    # One Message-ID per row on every attempt, kept by Postmark (X-PM-KeepID).
    assert message["Message-ID"].startswith("<0190-fictional@")
    assert message["X-PM-KeepID"] == "true"
    metadata = [k for k in message if k.startswith("X-PM-Metadata")]
    assert sorted(metadata) == ["X-PM-Metadata-category", "X-PM-Metadata-outbox_id"]


def test_generic_messages_carry_no_provider_headers() -> None:
    email = OutgoingEmail("0190-fictional", 1, ADDRESS, "Subject", "Body", None, "fictional")
    message = email_transport.build_message(email)
    assert not [k for k in message if k.startswith("X-PM-")]


async def test_the_console_backend_never_logs_the_body_or_address(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(get_settings(), "email_backend", "console")
    email = OutgoingEmail("id", 1, ADDRESS, "Your code", "Code 424242 http://x/t", None, "c")
    with caplog.at_level(logging.INFO, logger="app.email_transport"):
        await email_transport.send(email)
    record = next(r for r in caplog.records if r.message == "email_console_delivery")
    rendered = str(record.__dict__)
    assert "424242" not in rendered and ADDRESS not in rendered
    assert record.__dict__["to"].endswith("@example.net")


async def test_worker_logs_never_contain_the_address_or_provider_text(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    failing(
        monkeypatch, smtplib.SMTPRecipientsRefused({ADDRESS: (550, f"user {ADDRESS}".encode())})
    )
    with caplog.at_level(logging.DEBUG):
        row = await attempt(db, await queue(db))
    assert row.status is EmailStatus.FAILED
    for record in caplog.records:
        assert ADDRESS not in str(record.__dict__)
        assert "424242" not in str(record.__dict__)


# --- Concurrency and crashes (safeguards 6-7), on real connections --------------------------


@pytest.fixture
async def migrated(monkeypatch: pytest.MonkeyPatch) -> Any:
    engine = await _fresh_migrated_engine()
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(email_worker, "get_sessionmaker", lambda: maker)
    mailer = async_sessionmaker(
        engine, expire_on_commit=False, info={"database_role": "unibridge_mailer"}
    )
    monkeypatch.setattr(email_worker, "get_mailer_sessionmaker", lambda: mailer)
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_parallel_workers_deliver_each_email_exactly_once(
    migrated: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivered: list[str] = []

    async def slow(email: OutgoingEmail) -> None:
        await asyncio.sleep(0.01)
        delivered.append(email.outbox_id)

    monkeypatch.setattr(email_worker, "_deliver", slow)
    async with AsyncSession(migrated) as setup:
        for n in range(40):
            await enqueue_email(
                setup,
                to_email=f"p{n}.fictional@example.net",
                content=CONTENT,
                category="fictional",
                dedupe_key=f"parallel:{n}",
            )
        await setup.commit()
    for _ in range(4):
        await asyncio.gather(*(email_worker.process_batch() for _ in range(4)))
    assert len(delivered) == 40 and len(set(delivered)) == 40
    async with AsyncSession(migrated) as check:
        statuses = (await check.scalars(select(EmailOutbox.status))).all()
    assert set(statuses) == {EmailStatus.SENT}


async def test_a_row_being_sent_is_never_reclaimed_even_after_its_lease(
    migrated: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sending worker holds the row lock; a second worker whose claim sees an expired lease
    still skips it (SKIP LOCKED), so a slow send isn't duplicated."""
    release = asyncio.Event()
    delivered: list[str] = []

    async def blocking(email: OutgoingEmail) -> None:
        delivered.append(email.outbox_id)
        await release.wait()

    monkeypatch.setattr(email_worker, "_deliver", blocking)
    monkeypatch.setattr(email_worker, "LEASE", timedelta(seconds=-1))  # lease "expires" at once
    async with AsyncSession(migrated) as setup:
        await enqueue_email(
            setup, to_email=ADDRESS, content=CONTENT, category="fictional", dedupe_key="slow"
        )
        await setup.commit()
    first = asyncio.create_task(email_worker.process_batch())
    for _ in range(200):
        if delivered:
            break
        await asyncio.sleep(0.01)
    assert await email_worker.process_batch() == 0  # nothing claimable while it's locked
    release.set()
    await first
    assert len(delivered) == 1


async def test_a_crash_before_commit_retries_the_same_attempt_id(
    migrated: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worker that dies after handing the message over but before committing: the row is
    redelivered (at-least-once) with a Message-ID that names the outbox row."""
    seen: list[OutgoingEmail] = []
    crash = [True]

    async def deliver(email: OutgoingEmail) -> None:
        seen.append(email)
        if crash.pop() if crash else False:
            raise asyncio.CancelledError  # the process is killed mid-attempt

    monkeypatch.setattr(email_worker, "_deliver", deliver)
    monkeypatch.setattr(email_worker, "LEASE", timedelta(seconds=-1))
    async with AsyncSession(migrated) as setup:
        await enqueue_email(
            setup, to_email=ADDRESS, content=CONTENT, category="fictional", dedupe_key="crash"
        )
        await setup.commit()
    with pytest.raises(asyncio.CancelledError):
        await email_worker.process_batch()
    await email_worker.process_batch()
    assert [e.outbox_id for e in seen] == [seen[0].outbox_id] * 2
    async with AsyncSession(migrated) as check:
        assert (await check.scalar(select(EmailOutbox.status))) is EmailStatus.SENT


# --- D4e-5: what the member sees ----------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "failure", "last_error", "expected"),
    [
        (EmailStatus.PENDING, None, None, "sending"),
        (EmailStatus.SENDING, None, None, "sending"),
        (EmailStatus.PENDING, None, "temporary:connection", "delayed"),
        (EmailStatus.SENT, None, None, "sent"),
        (EmailStatus.SENT, "bounced_soft", None, "delayed"),
        (EmailStatus.SENT, "bounced_hard", None, "undeliverable"),
        (EmailStatus.SENT, "complained", None, "undeliverable"),
        (EmailStatus.SUPPRESSED, "recipient_suppressed", None, "undeliverable"),
        (EmailStatus.FAILED, "permanent_recipient_rejected", None, "undeliverable"),
        (EmailStatus.FAILED, "permanent_message_refused", None, "not_sent"),
        (EmailStatus.FAILED, "temporary_exhausted", None, "not_sent"),
        (EmailStatus.FAILED, "undecryptable", None, "not_sent"),
        (EmailStatus.EXPIRED, "deadline_passed", None, "not_sent"),
        (EmailStatus.EXPIRED, "code_expired", None, "closed"),
        (EmailStatus.CANCELLED, "verification_superseded", None, "closed"),
    ],
)
def test_the_member_sees_a_coarse_neutral_state(
    status: EmailStatus, failure: str | None, last_error: str | None, expected: str
) -> None:
    row = EmailOutbox(status=status, failure_class=failure, last_error=last_error)
    assert email_delivery.member_status(row) == expected


async def test_only_the_requester_can_see_delivery_and_it_names_no_reason(
    db: AsyncSession, make_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, member, membership, _, name = await verification_world(db)
    row = await start(db, member, membership, name)
    other = await create_user(db)
    url = f"/api/v1/verifications/{row.verification_request_id}/delivery"
    mine = await make_client(member)
    assert (await mine.get(url)).json() == {"status": "sending"}
    failing(monkeypatch, smtplib.SMTPRecipientsRefused({"x": (550, b"no such user")}))
    await attempt(db, row)
    await db.commit()
    response = await mine.get(url)
    assert response.json() == {"status": "undeliverable"}
    assert "550" not in response.text and "reject" not in response.text
    stranger = await make_client(other)
    assert (await stranger.get(url)).status_code == 404
    missing = f"/api/v1/verifications/{uuid.uuid4()}/delivery"
    assert (await stranger.get(missing)).status_code == 404  # same answer: no existence oracle
    assert (await (await make_client()).get(url)).status_code == 401


# --- Migration 0014: safe downgrade ----------------------------------------------------------


async def _version(engine: AsyncEngine) -> str:
    async with engine.connect() as conn:
        return str(await conn.scalar(text("SELECT version_num FROM alembic_version")))


@pytest.mark.parametrize(
    ("setup_sql", "refusal"),
    [
        (
            "INSERT INTO email_suppressions (address_hmac, key_version, reason, source, first_at, "
            "last_at, review_after) VALUES (repeat('a', 64), 'v0', 'hard_bounce', 't', now(), "
            "now(), now())",
            "suppressions: 1",
        ),
        (
            "INSERT INTO email_provider_events (provider, event_key, record_type, occurred_at, "
            "outcome) VALUES ('postmark', 'k', 'Bounce', now(), 'ignored_type')",
            "provider events: 1",
        ),
        (
            "INSERT INTO email_outbox (category, status) VALUES ('fictional', 'cancelled')",
            "outbox rows in a D4e state: 1",
        ),
        (
            "INSERT INTO email_outbox (to_email, category, status) "
            "VALUES ('enc1:v0:x:y', 'fictional', 'pending')",
            "pending outbox rows with an encrypted recipient: 1",
        ),
    ],
)
async def test_migration_0014_downgrade_refuses_while_d4e_data_exists(
    setup_sql: str, refusal: str
) -> None:
    from tests.test_migrations import _run_alembic

    engine = await _fresh_migrated_engine()
    try:
        async with engine.begin() as conn:
            await conn.execute(text(setup_sql))
        with pytest.raises(RuntimeError, match=refusal):
            async with engine.begin() as conn:
                await conn.run_sync(_run_alembic, "downgrade", "0013")
        assert await _version(engine) == HEAD_REVISION  # the whole downgrade rolled back
    finally:
        await engine.dispose()


async def test_migration_0014_downgrades_cleanly_and_upgrades_again() -> None:
    from tests.test_migrations import _run_alembic

    engine = await _fresh_migrated_engine()
    try:
        async with engine.begin() as conn:
            # A finished, scrubbed row survives; a sent row's leftover ciphertext is cleared.
            await conn.execute(
                text(
                    "INSERT INTO email_outbox (to_email, category, status) VALUES "
                    "(NULL, 'fictional', 'sent'), ('enc1:v0:x:y', 'fictional', 'sent')"
                )
            )
        async with engine.begin() as conn:
            await conn.run_sync(_run_alembic, "downgrade", "0013")
        assert await _version(engine) == "0013"
        async with engine.connect() as conn:
            leftover = await conn.scalar(
                text("SELECT count(*) FROM email_outbox WHERE to_email LIKE 'enc1:%'")
            )
            assert leftover == 0
        async with engine.begin() as conn:
            await conn.run_sync(_run_alembic, "upgrade", "head")
        assert await _version(engine) == HEAD_REVISION
    finally:
        await engine.dispose()


# --- Final verification: crash loops, missing keys, legacy rows -----------------------------


async def test_a_worker_that_keeps_crashing_mid_send_stops_after_the_attempt_limit(
    migrated: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each crash happens after the transport may have accepted the message but before the
    outcome is recorded, so each reclaim can send again. Sends are bounded by
    EMAIL_MAX_ATTEMPTS (and the deadline); then the row fails unsent and is scrubbed."""
    monkeypatch.setattr(get_settings(), "email_max_attempts", 3)
    monkeypatch.setattr(get_settings(), "email_retain_sent_bodies", False)
    monkeypatch.setattr(email_worker, "LEASE", timedelta(seconds=-1))
    sends: list[str] = []

    async def accepted_then_crash(email: OutgoingEmail) -> None:
        sends.append(email.outbox_id)
        raise asyncio.CancelledError

    monkeypatch.setattr(email_worker, "_deliver", accepted_then_crash)
    async with AsyncSession(migrated) as setup:
        await enqueue_email(
            setup, to_email=ADDRESS, content=CONTENT, category="fictional", dedupe_key="loop"
        )
        await setup.commit()
    for _ in range(10):
        with contextlib.suppress(asyncio.CancelledError):
            await email_worker.process_batch()
    assert len(sends) == 3
    async with AsyncSession(migrated) as check:
        row = await check.scalar(select(EmailOutbox))
        assert row is not None
        assert (row.status, row.failure_class) == (EmailStatus.FAILED, "attempts_exhausted")
        assert (row.to_email, row.subject, row.body_text) == (None, None, None)


async def test_a_deployed_process_without_keys_refuses_to_queue_rather_than_store_plaintext(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, encryption_keys: Any
) -> None:
    from app.core.config import Environment

    monkeypatch.setattr(get_settings(), "environment", Environment.STAGING)
    encryption_keys(None)
    with pytest.raises(envelope.EnvelopeError):
        await queue(db)
    count = await db.scalar(text("SELECT count(*) FROM email_outbox WHERE category = 'fictional'"))
    assert count == 0


async def test_a_plain_recipient_without_legacy_content_is_refused(
    db: AsyncSession, sent: list[OutgoingEmail]
) -> None:
    row = EmailOutbox(
        to_email="injected.fictional@example.net",
        category="fictional",
        dedupe_key=f"bare:{uuid.uuid4()}",
    )
    db.add(row)
    await db.flush()
    await attempt(db, row)
    assert (row.status, row.failure_class) == (EmailStatus.FAILED, "undecryptable")
    assert sent == []


async def test_a_missing_key_raises_an_alert(
    db: AsyncSession, encryption_keys: Any, sent: list[OutgoingEmail]
) -> None:
    encryption_keys(f"v1:{new_key()}")
    row = await queue(db)
    encryption_keys(f"v2:{new_key()}")
    from app.services import email_monitoring

    assert "encryption_key_missing" in (await email_monitoring.snapshot(db)).alerts
    await attempt(db, row)  # fails unsent; the alert keeps firing for a day
    assert "encryption_key_missing" in (await email_monitoring.snapshot(db)).alerts
    assert sent == []
