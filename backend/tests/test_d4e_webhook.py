"""D4e sub-batch C: the authenticated provider webhook, event processing and suppression.

Payloads follow Postmark's documented shapes with fictional values. Covers authentication
(constant-time Basic credentials, rotation, IP allowlist), size, content-type and schema
validation, deduplication and replay, out-of-order and stale events, every bounce class,
complaints, reactivation, suppression-key rotation, isolation from unrelated members, log
redaction and concurrency."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.api.v1 import email_events as webhook
from app.core import suppression_keys
from app.core.config import get_settings
from app.core.enums import EmailStatus, SuppressionReason
from app.models.email_delivery import EmailProviderEvent, EmailSuppression
from app.models.membership import UniversityMembership
from app.models.notification import EmailOutbox
from app.services import email_events, email_maintenance, email_suppression
from app.services.email import EmailContent, enqueue_email
from tests.test_migrations import _fresh_migrated_engine

URL = "/api/v1/email/events/postmark"
USER, PASSWORD = "webhook-user-fictional", "webhook-password-fictional-0001"
OTHER_USER, OTHER_PASSWORD = "webhook-user-rotated-02", "webhook-password-rotated-0002"
ADDRESS = "quinn.fictional@example.net"
OTHER = "morgan.fictional@example.net"
HASHING_SECRET = "h" * 40


def basic(user: str = USER, password: str = PASSWORD) -> dict[str, str]:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}", "Content-Type": "application/json"}


def iso(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f") + "0Z"  # 7 digits, like Postmark


def bounce(
    type_: str = "HardBounce", *, email: str = ADDRESS, at: datetime | None = None, **extra: Any
) -> dict[str, Any]:
    return {
        "RecordType": "Bounce",
        "ID": extra.pop("ID", uuid.uuid4().int % 10**12),
        "Type": type_,
        "TypeCode": 1,
        "Name": "Fictional",
        "MessageID": str(uuid.uuid4()),
        "MessageStream": "outbound",
        "Description": f"Fictional description mentioning {email}",
        "Details": f"smtp; 550 5.1.1 <{email}> unknown",
        "Email": email,
        "From": "no-reply@mail.example.org",
        "BouncedAt": iso(at or datetime.now(UTC)),
        "Inactive": type_ in ("HardBounce", "SpamComplaint"),
        "CanActivate": True,
        "Subject": "Fictional subject",
        **extra,
    }


def complaint(*, email: str = ADDRESS, at: datetime | None = None, **extra: Any) -> dict[str, Any]:
    return {**bounce("SpamComplaint", email=email, at=at, **extra), "RecordType": "SpamComplaint"}


def subscription(
    suppress: bool, *, email: str = ADDRESS, at: datetime | None = None, reason: str | None = None
) -> dict[str, Any]:
    return {
        "RecordType": "SubscriptionChange",
        "MessageID": str(uuid.uuid4()),
        "ServerID": 1,
        "MessageStream": "outbound",
        "ChangedAt": iso(at or datetime.now(UTC)),
        "Recipient": email,
        "Origin": "Customer",
        "SuppressSending": suppress,
        "SuppressionReason": reason if suppress else None,
        "Tag": "",
        "Metadata": {},
    }


@pytest.fixture(autouse=True)
def configured(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "email_webhook_credentials", f"{USER}:{PASSWORD}")
    monkeypatch.setattr(settings, "email_webhook_allowed_networks", None)
    yield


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


async def post(client: httpx.AsyncClient, payload: Any, **headers: str) -> httpx.Response:
    content = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return await client.post(URL, content=content, headers=headers or basic())


async def suppression_of(db: AsyncSession, address: str = ADDRESS) -> EmailSuppression | None:
    return await email_suppression.find(db, address, datetime.now(UTC))


async def events(db: AsyncSession) -> int:
    return int(await db.scalar(select(func.count()).select_from(EmailProviderEvent)) or 0)


# --- Authentication ---------------------------------------------------------------------


async def test_an_unconfigured_webhook_does_not_exist(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "email_webhook_credentials", None)
    response = await post(client, bounce())
    assert response.status_code == 404


@pytest.mark.parametrize(
    "headers",
    [
        {"Content-Type": "application/json"},
        basic(USER, "wrong-password-fictional-000"),
        basic("wrong-user-fictional-0000", PASSWORD),
        basic(USER, PASSWORD + "x"),
        basic(USER, PASSWORD[:-1]),
        {"Authorization": "Basic not-base64!!", "Content-Type": "application/json"},
        {"Authorization": f"Bearer {PASSWORD}", "Content-Type": "application/json"},
        {
            "Authorization": "Basic " + base64.b64encode(USER.encode()).decode(),
            "Content-Type": "application/json",
        },
    ],
)
async def test_unauthenticated_events_change_nothing(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    response = await post(client, bounce(), **headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Basic")
    assert await suppression_of(db) is None and await events(db) == 0


async def test_failed_authentication_is_rate_limited(client: httpx.AsyncClient) -> None:
    codes = [
        (await post(client, bounce(), **basic(USER, "nope-nope-nope-nope"))).status_code
        for _ in range(12)
    ]
    assert codes[:10] == [401] * 10 and codes[-1] == 429


async def test_both_credentials_work_during_rotation(
    client: httpx.AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        get_settings(),
        "email_webhook_credentials",
        f"{OTHER_USER}:{OTHER_PASSWORD},{USER}:{PASSWORD}",
    )
    assert (await post(client, bounce(), **basic())).status_code == 200
    assert (await post(client, bounce(), **basic(OTHER_USER, OTHER_PASSWORD))).status_code == 200
    # Pairs aren't interchangeable.
    assert (await post(client, bounce(), **basic(USER, OTHER_PASSWORD))).status_code == 401


def test_the_comparison_checks_every_pair_in_constant_time() -> None:
    pairs = [(OTHER_USER, OTHER_PASSWORD), (USER, PASSWORD)]
    good = basic()["Authorization"]
    assert webhook._authenticated(good, pairs)
    assert not webhook._authenticated(good, [(OTHER_USER, OTHER_PASSWORD)])
    assert not webhook._authenticated(None, pairs)


@pytest.mark.parametrize(("networks", "status"), [("203.0.113.0/24", 403), ("127.0.0.0/8", 200)])
async def test_the_optional_ip_allowlist(
    client: httpx.AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    networks: str,
    status: int,
) -> None:
    monkeypatch.setattr(get_settings(), "email_webhook_allowed_networks", networks)
    response = await post(client, bounce())
    assert response.status_code == status
    assert (await suppression_of(db) is None) is (status == 403)


# --- Size, type and schema --------------------------------------------------------------


async def test_oversized_and_non_json_payloads_are_refused(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    huge = json.dumps({**bounce(), "Content": "x" * (70 * 1024)}).encode()
    assert (await post(client, huge)).status_code == 413
    plain = {**basic(), "Content-Type": "text/plain"}
    assert (await post(client, bounce(), **plain)).status_code == 415
    assert await events(db) == 0


@pytest.mark.parametrize(
    "payload",
    [
        b"{not json",
        b"[]",
        json.dumps({"RecordType": "Open", "MessageID": "x"}).encode(),
        json.dumps({"RecordType": "Click"}).encode(),
        json.dumps({**bounce(), "Email": "not-an-address"}).encode(),
        json.dumps({k: v for k, v in bounce().items() if k != "Email"}).encode(),
        json.dumps({**bounce(), "ID": "drop table"}).encode(),
        json.dumps({**bounce(), "ID": -1}).encode(),
        json.dumps({**bounce(), "BouncedAt": "yesterday"}).encode(),
        json.dumps({**bounce(), "Type": "x" * 500}).encode(),
        json.dumps({**subscription(True), "SuppressSending": "maybe"}).encode(),
        json.dumps({**bounce(), "Metadata": {"outbox_id": ["nested"]}}).encode(),
    ],
)
async def test_malformed_events_are_refused_without_effect(
    client: httpx.AsyncClient,
    db: AsyncSession,
    payload: bytes,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG):
        response = await post(client, payload)
    assert response.status_code == 422
    assert ADDRESS not in response.text
    assert await events(db) == 0 and await suppression_of(db) is None
    for record in caplog.records:
        assert ADDRESS not in str(record.__dict__) and PASSWORD not in str(record.__dict__)


def test_seven_digit_provider_timestamps_parse() -> None:
    event = email_events.parse(json.dumps(bounce(at=datetime(2026, 11, 1, tzinfo=UTC))).encode())
    assert isinstance(event, email_events.BounceEvent)
    assert event.BouncedAt == datetime(2026, 11, 1, tzinfo=UTC)


# --- Bounces, complaints, reactivation ----------------------------------------------------


async def test_a_hard_bounce_suppresses_until_reactivated(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    assert (await post(client, bounce())).status_code == 200
    row = await suppression_of(db, ADDRESS.upper())
    assert row is not None and row.reason is SuppressionReason.HARD_BOUNCE
    assert row.expires_at is None and row.review_after is not None
    # Never released by time alone, however long it's been.
    assert await email_suppression.is_suppressed(
        db, ADDRESS, datetime.now(UTC) + timedelta(days=800)
    )
    assert (await post(client, subscription(False))).status_code == 200
    assert await suppression_of(db) is None


async def test_a_soft_bounce_holds_for_72_hours(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await post(client, bounce("SoftBounce"))
    row = await suppression_of(db)
    assert row is not None and row.reason is SuppressionReason.SOFT_BOUNCE
    now = datetime.now(UTC)
    assert await email_suppression.is_suppressed(db, ADDRESS, now + timedelta(hours=71))
    assert not await email_suppression.is_suppressed(db, ADDRESS, now + timedelta(hours=73))


async def test_a_complaint_is_never_lifted_automatically(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await post(client, complaint())
    assert (await suppression_of(db)).reason is SuppressionReason.COMPLAINT  # type: ignore[union-attr]
    later = datetime.now(UTC) + timedelta(minutes=1)
    await post(client, subscription(False, at=later))
    assert await email_suppression.reactivate(db, ADDRESS, later + timedelta(days=60)) == (
        "reactivation_refused"
    )
    assert (await suppression_of(db)).reason is SuppressionReason.COMPLAINT  # type: ignore[union-attr]
    outcome = await db.scalar(
        select(EmailProviderEvent.outcome).where(
            EmailProviderEvent.record_type == "SubscriptionChange"
        )
    )
    assert outcome == "reactivation_refused"


@pytest.mark.parametrize(
    ("type_", "inactive", "expected"),
    [
        ("HardBounce", True, SuppressionReason.HARD_BOUNCE),
        ("BadEmailAddress", False, SuppressionReason.HARD_BOUNCE),
        ("ManuallyDeactivated", True, SuppressionReason.HARD_BOUNCE),
        ("SoftBounce", False, SuppressionReason.SOFT_BOUNCE),
        ("Transient", False, SuppressionReason.SOFT_BOUNCE),
        ("DnsError", False, SuppressionReason.SOFT_BOUNCE),
        ("SpamComplaint", True, SuppressionReason.COMPLAINT),
        ("Unknown", True, SuppressionReason.HARD_BOUNCE),  # deactivated by the provider
        ("AutoResponder", False, None),
        ("AddressChange", False, None),
        ("ChallengeVerification", False, None),
    ],
)
async def test_bounce_types_map_to_suppression_reasons(
    client: httpx.AsyncClient,
    db: AsyncSession,
    type_: str,
    inactive: bool,
    expected: SuppressionReason | None,
) -> None:
    assert (await post(client, bounce(type_, Inactive=inactive))).status_code == 200
    row = await suppression_of(db)
    assert (row.reason if row else None) is expected


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("HardBounce", SuppressionReason.HARD_BOUNCE),
        ("SpamComplaint", SuppressionReason.COMPLAINT),
        ("ManualSuppression", SuppressionReason.HARD_BOUNCE),
    ],
)
async def test_provider_suppressions_are_mirrored(
    client: httpx.AsyncClient, db: AsyncSession, reason: str, expected: SuppressionReason
) -> None:
    await post(client, subscription(True, reason=reason))
    assert (await suppression_of(db)).reason is expected  # type: ignore[union-attr]


async def test_suppression_only_escalates(client: httpx.AsyncClient, db: AsyncSession) -> None:
    now = datetime.now(UTC)
    await post(client, complaint(at=now - timedelta(hours=2)))
    await post(client, bounce("HardBounce", at=now - timedelta(hours=1)))
    await post(client, bounce("SoftBounce", at=now))
    assert (await suppression_of(db)).reason is SuppressionReason.COMPLAINT  # type: ignore[union-attr]


# --- Replay, order, age -------------------------------------------------------------------


async def test_a_duplicate_event_is_acknowledged_once(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    event = bounce("HardBounce")
    first, second = await post(client, event), await post(client, event)
    assert (first.status_code, second.status_code) == (200, 200)
    assert await events(db) == 1


async def test_a_replayed_reactivation_cant_lift_a_newer_bounce(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    now = datetime.now(UTC)
    old_reactivation = subscription(False, at=now - timedelta(hours=3))
    await post(client, bounce("HardBounce", at=now - timedelta(hours=4)))
    await post(client, old_reactivation)
    assert await suppression_of(db) is None  # lifted: it was newer than that bounce
    await post(client, bounce("HardBounce", at=now - timedelta(hours=1)))
    assert (await post(client, old_reactivation)).status_code == 200  # replayed
    assert await suppression_of(db) is not None
    # And an out-of-order reactivation older than the bounce does nothing either.
    assert await email_suppression.reactivate(db, ADDRESS, now - timedelta(hours=2)) == "no_effect"


async def test_a_late_reactivation_is_not_applied(
    client: httpx.AsyncClient, db: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    now = datetime.now(UTC)
    await post(client, bounce("HardBounce", at=now - timedelta(days=10)))
    with caplog.at_level(logging.WARNING, logger="app.email_events"):
        await post(client, subscription(False, at=now - timedelta(days=8)))
    assert await suppression_of(db) is not None
    assert any(r.message == "email_event_stale" for r in caplog.records)
    outcome = await db.scalar(
        select(EmailProviderEvent.outcome).where(
            EmailProviderEvent.record_type == "SubscriptionChange"
        )
    )
    assert outcome == "reactivation_stale"


async def test_a_late_protective_event_is_still_applied(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await post(client, complaint(at=datetime.now(UTC) - timedelta(days=30)))
    assert (await suppression_of(db)).reason is SuppressionReason.COMPLAINT  # type: ignore[union-attr]


async def test_a_future_dated_event_counts_from_its_receipt(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await post(client, bounce("HardBounce", at=datetime.now(UTC) + timedelta(days=365)))
    row = await suppression_of(db)
    assert row is not None and row.last_at <= datetime.now(UTC) + timedelta(seconds=5)
    # So a genuine reactivation a minute later isn't blocked by a forged future date.
    later = subscription(False, at=datetime.now(UTC) + timedelta(seconds=30))
    await post(client, later)
    assert await suppression_of(db) is None


# --- Isolation (safeguard 10) and records -------------------------------------------------


async def test_an_event_affects_only_its_own_address(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    memberships_before = (
        await db.execute(
            select(UniversityMembership.id, UniversityMembership.verification_state).order_by(
                UniversityMembership.id
            )
        )
    ).all()
    await post(client, complaint())
    await post(client, b'{"RecordType": "Bounce", "Email": "' + OTHER.encode() + b'"}')  # malformed
    assert await suppression_of(db, OTHER) is None
    assert await suppression_of(db) is not None
    memberships_after = (
        await db.execute(
            select(UniversityMembership.id, UniversityMembership.verification_state).order_by(
                UniversityMembership.id
            )
        )
    ).all()
    assert memberships_after == memberships_before


async def test_records_hold_no_address_or_payload(
    client: httpx.AsyncClient, db: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        await post(client, bounce("HardBounce"))
        await post(client, subscription(True, reason="HardBounce"))
    for event in (await db.scalars(select(EmailProviderEvent))).all():
        assert ADDRESS not in str(vars(event))
    for row in (await db.scalars(select(EmailSuppression))).all():
        assert ADDRESS not in str(vars(row)) and len(row.address_hmac) == 64
    for record in caplog.records:
        rendered = str(record.__dict__)
        assert ADDRESS not in rendered and PASSWORD not in rendered and USER not in rendered


async def test_events_are_linked_to_their_outbox_row(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await enqueue_email(
        db,
        to_email=ADDRESS,
        content=EmailContent("s", "b", None),
        category="membership_verification",
        dedupe_key="link-test",
    )
    row = await db.scalar(select(EmailOutbox).where(EmailOutbox.dedupe_key == "link-test"))
    assert row is not None
    row.status = EmailStatus.SENT
    await db.commit()
    metadata = {"outbox_id": str(row.id), "category": "membership_verification"}
    delivered = {
        "RecordType": "Delivery",
        "MessageID": "pm-fictional-1",
        "Recipient": ADDRESS,
        "DeliveredAt": iso(datetime.now(UTC)),
        "Metadata": metadata,
    }
    await post(client, delivered)
    await post(client, bounce("HardBounce", Metadata=metadata, MessageID="pm-fictional-1"))
    # Late and out of order, for the same message: doesn't downgrade the bounce.
    await post(client, {**delivered, "DeliveredAt": iso(datetime.now(UTC) + timedelta(seconds=1))})
    await db.refresh(row)
    assert row.provider_message_id == "pm-fictional-1"
    assert row.failure_class == "bounced_hard"  # never downgraded by the later delivery
    categories = set((await db.scalars(select(EmailProviderEvent.category))).all())
    assert categories == {"membership_verification"}


# --- Suppression-key rotation (D4e-11) ----------------------------------------------------


async def test_suppression_survives_hashing_key_rotation(
    db: AsyncSession, hashing_keys: Any
) -> None:
    now = datetime.now(UTC)
    hashing_keys(f"v1:{'a' * 40}")
    await email_suppression.suppress(db, ADDRESS, SuppressionReason.HARD_BOUNCE, now, source="test")
    hashing_keys(f"v2:{'b' * 40},v1:{'a' * 40}")  # add the new key first
    found = await email_suppression.find(db, ADDRESS, now)
    assert found is not None and found.key_version == "v1"
    versions = set((await db.scalars(select(EmailSuppression.key_version))).all())
    assert versions == {"v1", "v2"}  # re-recorded under v2 on the match
    hashing_keys(f"v2:{'b' * 40}")  # retire v1
    assert await email_suppression.is_suppressed(db, ADDRESS, now)
    found_categories = {f.category for f in await email_maintenance.email_key_findings(db)}
    assert "suppressions under a hashing key that is no longer configured" in found_categories


async def test_a_suppression_under_an_unconfigured_key_is_flagged_not_silently_lost(
    db: AsyncSession, hashing_keys: Any
) -> None:
    hashing_keys(f"v1:{'a' * 40}")
    await email_suppression.suppress(
        db, ADDRESS, SuppressionReason.COMPLAINT, datetime.now(UTC), source="test"
    )
    hashing_keys(f"v2:{'b' * 40}")  # v1 retired before any match re-keyed it
    assert not await email_suppression.is_suppressed(db, ADDRESS, datetime.now(UTC))
    categories = {f.category for f in await email_maintenance.email_key_findings(db)}
    assert "suppressions under a hashing key that is no longer configured" in categories


def test_hashing_keys_are_validated_without_echoing_them() -> None:
    for raw in ("v1:short", f"1:{'a' * 40}", f"v0:{'a' * 40}", f"v1:{'a' * 40},v1:{'b' * 40}"):
        with pytest.raises(ValueError) as caught:
            suppression_keys.parse_keys(raw)
        assert "a" * 40 not in str(caught.value) and "short" not in str(caught.value)


# --- Concurrency, on real connections -----------------------------------------------------


@pytest.fixture
async def migrated() -> Any:
    engine = await _fresh_migrated_engine()
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_concurrent_duplicates_are_recorded_once(migrated: AsyncEngine) -> None:
    event = email_events.parse(json.dumps(bounce("HardBounce")).encode())

    async def deliver() -> str:
        async with AsyncSession(migrated) as db:
            outcome = await email_events.record(db, event)
            await db.commit()
            return outcome

    outcomes = await asyncio.gather(*(deliver() for _ in range(6)))
    assert sorted(outcomes) == ["duplicate"] * 5 + ["suppressed_hard_bounce"]
    async with AsyncSession(migrated) as db:
        assert await db.scalar(select(func.count()).select_from(EmailProviderEvent)) == 1
        assert await db.scalar(select(func.count()).select_from(EmailSuppression)) == 1


async def test_concurrent_first_suppressions_of_one_address_dont_collide(
    migrated: AsyncEngine,
) -> None:
    async def suppress(reason: SuppressionReason) -> None:
        async with AsyncSession(migrated) as db:
            await email_suppression.suppress(db, ADDRESS, reason, datetime.now(UTC), source="t")
            await db.commit()

    await asyncio.gather(
        *(
            suppress(reason)
            for reason in [SuppressionReason.SOFT_BOUNCE, SuppressionReason.COMPLAINT] * 4
        )
    )
    async with AsyncSession(migrated) as db:
        rows = (await db.scalars(select(EmailSuppression))).all()
        assert len(rows) == 1 and rows[0].reason is SuppressionReason.COMPLAINT


# --- Reconciliation with the provider's list ----------------------------------------------


async def test_reconciliation_adds_missing_suppressions_and_never_lifts(db: AsyncSession) -> None:
    from app.scripts.reconcile_suppressions import reconcile

    now = datetime.now(UTC)
    await email_suppression.suppress(
        db, "local.only@example.net", SuppressionReason.HARD_BOUNCE, now, source="test"
    )
    await email_suppression.suppress(db, OTHER, SuppressionReason.HARD_BOUNCE, now, source="test")
    export = {
        "Suppressions": [
            {"EmailAddress": ADDRESS, "SuppressionReason": "SpamComplaint", "CreatedAt": iso(now)},
            {"EmailAddress": OTHER.upper(), "SuppressionReason": "HardBounce"},
            {"EmailAddress": "not-an-address"},
            "garbage",
        ]
    }
    dry = await reconcile(db, export, apply=False)
    assert (dry.added, dry.already_suppressed, dry.invalid_entries, dry.local_only) == (1, 1, 2, 1)
    assert await suppression_of(db) is None  # dry run wrote nothing
    applied = await reconcile(db, export, apply=True)
    assert applied.added == 1
    assert (await suppression_of(db)).reason is SuppressionReason.COMPLAINT  # type: ignore[union-attr]
    assert await suppression_of(db, "local.only@example.net") is not None  # kept
    with pytest.raises(ValueError):
        await reconcile(db, {"unexpected": []}, apply=False)


# --- Final verification: correlation and isolation ----------------------------------------


async def sent_row(db: AsyncSession, address: str = ADDRESS) -> EmailOutbox:
    key = f"corr:{uuid.uuid4()}"
    await enqueue_email(
        db,
        to_email=address,
        content=EmailContent("s", "b", None),
        category="membership_verification",
        dedupe_key=key,
    )
    row = await db.scalar(select(EmailOutbox).where(EmailOutbox.dedupe_key == key))
    assert row is not None and row.recipient_hash and ADDRESS not in row.recipient_hash
    row.status = EmailStatus.SENT
    row.to_email = row.subject = row.body_text = None  # scrubbed, as after sending
    await db.commit()
    return row


async def test_an_event_naming_another_rows_id_changes_neither_that_row_nor_its_address(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    victim = await sent_row(db, OTHER)
    forged = bounce("HardBounce", Metadata={"outbox_id": str(victim.id)})  # ADDRESS's bounce
    assert (await post(client, forged)).status_code == 200
    await db.refresh(victim)
    assert victim.failure_class is None and victim.provider_message_id is None
    assert victim.to_email is None  # events never write a recipient
    assert await suppression_of(db, OTHER) is None  # the victim's address is untouched
    assert await suppression_of(db) is not None  # the event's own address is protected
    linked = await db.scalar(select(EmailProviderEvent.outbox_id))
    assert linked is None


async def test_a_mismatched_message_id_changes_no_row(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    row = await sent_row(db)
    metadata = {"outbox_id": str(row.id)}
    delivered = {
        "RecordType": "Delivery",
        "MessageID": "pm-first",
        "Recipient": ADDRESS,
        "DeliveredAt": iso(datetime.now(UTC)),
        "Metadata": metadata,
    }
    await post(client, delivered)
    await post(client, bounce("HardBounce", Metadata=metadata, MessageID="pm-other"))
    await db.refresh(row)
    assert row.provider_message_id == "pm-first" and row.failure_class is None
    assert await suppression_of(db) is not None  # still protects the address


@pytest.mark.parametrize("outbox_id", [str(uuid.uuid4()), "not-a-uuid", "", "../../etc"])
async def test_unknown_or_foreign_outbox_ids_are_harmless(
    client: httpx.AsyncClient, db: AsyncSession, outbox_id: str
) -> None:
    response = await post(client, bounce("HardBounce", Metadata={"outbox_id": outbox_id}))
    assert response.status_code == 200
    assert await suppression_of(db) is not None
    assert await db.scalar(select(EmailProviderEvent.outbox_id)) is None


async def test_rows_without_a_recipient_hash_are_never_annotated(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    row = await sent_row(db)
    row.recipient_hash = None  # queued before D4e
    await db.commit()
    await post(client, bounce("HardBounce", Metadata={"outbox_id": str(row.id)}))
    await db.refresh(row)
    assert row.failure_class is None


async def test_correlation_survives_hashing_key_rotation_and_fails_closed_after(
    client: httpx.AsyncClient, db: AsyncSession, hashing_keys: Any
) -> None:
    hashing_keys(f"v1:{'a' * 40}")
    row = await sent_row(db)
    assert row.recipient_key_version == "v1"
    hashing_keys(f"v2:{'b' * 40},v1:{'a' * 40}")
    await post(client, bounce("SoftBounce", Metadata={"outbox_id": str(row.id)}))
    await db.refresh(row)
    assert row.failure_class == "bounced_soft"
    hashing_keys(f"v2:{'b' * 40}")
    await post(client, bounce("HardBounce", Metadata={"outbox_id": str(row.id)}))
    await db.refresh(row)
    assert row.failure_class == "bounced_soft"  # can't confirm the recipient: unchanged


@pytest.mark.parametrize(
    ("server", "stream", "outcome"),
    [
        (222, "outbound", "ignored_other_server"),
        (None, "outbound", "ignored_other_server"),
        (111, "broadcast", "ignored_other_stream"),
        (111, "outbound", "suppressed_hard_bounce"),
    ],
)
async def test_another_environments_events_are_recorded_but_never_applied(
    client: httpx.AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    server: int | None,
    stream: str,
    outcome: str,
) -> None:
    monkeypatch.setattr(get_settings(), "email_provider_server_id", 111)
    payload = {**bounce("HardBounce"), "MessageStream": stream}
    payload = {**payload, "ServerID": server} if server is not None else payload
    assert (await post(client, payload)).status_code == 200
    assert await db.scalar(select(EmailProviderEvent.outcome)) == outcome
    assert (await suppression_of(db) is not None) is (outcome == "suppressed_hard_bounce")


async def test_foreign_events_raise_an_alert(db: AsyncSession) -> None:
    from app.services import email_monitoring

    db.add(
        EmailProviderEvent(
            provider="postmark",
            event_key="foreign-1",
            record_type="Bounce",
            occurred_at=datetime.now(UTC),
            outcome="ignored_other_server",
        )
    )
    await db.flush()
    assert "foreign_provider_events" in (await email_monitoring.snapshot(db)).alerts


async def test_delivery_events_are_identified_per_recipient_not_per_message(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    base = {
        "RecordType": "Delivery",
        "MessageID": "pm-shared",
        "DeliveredAt": iso(datetime.now(UTC)),
    }
    await post(client, {**base, "Recipient": ADDRESS})
    await post(client, {**base, "Recipient": OTHER})
    await post(client, {**base, "Recipient": OTHER})  # a webhook retry of the same event
    assert await events(db) == 2


async def test_bounce_identity_is_the_event_not_the_message(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    """Two bounces of one message (soft, then hard) are two events; a retry is one."""
    first = bounce("SoftBounce", MessageID="pm-same")
    second = bounce("HardBounce", MessageID="pm-same")
    for payload in (first, second, first, second):
        assert (await post(client, payload)).status_code == 200
    assert await events(db) == 2
    assert (await suppression_of(db)).reason is SuppressionReason.HARD_BOUNCE  # type: ignore[union-attr]


async def test_refusals_postmark_would_retry_vs_drop(client: httpx.AsyncClient) -> None:
    """Postmark retries 429 and 5xx and drops other 4xx: a malformed or unauthenticated post is
    dropped (good), a throttled one is retried (good)."""
    assert (await post(client, b"{")).status_code == 422
    assert (await post(client, bounce(), **basic(USER, "x" * 20))).status_code == 401
