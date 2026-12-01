"""Provider delivery events (D4e-2, D4e-4): validation, deduplication and their effect.

Payload shapes follow Postmark's webhook documentation **(confirm at account setup; only the
fields used here are read, everything else is ignored)**. What an event may change:

* the suppression row for **that recipient's keyed hash** (never member, membership or
  verification state: a forged, malformed or replayed event can't suspend anyone);
* the linked outbox row's ``failure_class`` (the member then sees "couldn't deliver"), only when
  the event's metadata names that row **and** its recipient matches the row's keyed recipient
  hash **and** its MessageID matches the row's (once known). A mismatched, unknown or other
  environment's identifier changes no row.

Isolation (D4e-10): with ``EMAIL_PROVIDER_SERVER_ID`` set, events from any other provider server
are recorded as ``ignored_other_server`` and not applied; events from another message stream as
``ignored_other_stream``. Staging and production also use separate webhook credentials.

Identity: Bounce and SpamComplaint use the provider's event ``ID`` (not the message's);
Delivery has no event id, so (MessageID, recipient hash, DeliveredAt); SubscriptionChange a
digest of its fields. All are stable across Postmark's webhook retries.

Rules:

* **Deduplication**: every event has a durable key (provider id or, where there is none, a
  digest of its identifying fields); a key already recorded is acknowledged and ignored. The
  key is recorded in the same transaction as the effect, so a crash retries both.
* **Ordering**: suppression only escalates and reactivation lifts only what's older than it
  (``email_suppression``), so out-of-order or replayed events can't lift a newer suppression.
* **Staleness** (7 days, approved): a *protective* event (hard bounce, complaint, provider
  suppression) is applied however late it arrives; a stale *reactivation* is not applied, is
  recorded as ``reactivation_stale`` and logged as a warning for an operator.
* **Clock skew**: an event dated in the future is treated as happening when it was received.
* No address, payload or provider text is stored or logged; the record keeps type, time,
  outcome, the outbox id and the category.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import suppression_keys
from app.core.config import get_settings
from app.core.enums import SuppressionReason
from app.models.email_delivery import EmailProviderEvent
from app.models.notification import EmailOutbox
from app.services import email_suppression

logger = logging.getLogger("app.email_events")

PROVIDER = "postmark"
STALE_AFTER = timedelta(days=7)
FUTURE_TOLERANCE = timedelta(minutes=5)
MAX_PAYLOAD_BYTES = 64 * 1024

# Bounce "Type" values (Postmark's bounce types).
HARD_BOUNCE_TYPES = frozenset({"HardBounce", "BadEmailAddress", "ManuallyDeactivated"})
SOFT_BOUNCE_TYPES = frozenset({"SoftBounce", "Transient", "DnsError", "Blocked"})
COMPLAINT_TYPES = frozenset({"SpamComplaint"})


def _timestamp(value: object) -> object:
    """Postmark sends up to 7 fractional digits; Python keeps 6."""
    if isinstance(value, str) and "." in value:
        head, _, tail = value.partition(".")
        digits = "".join(c for c in tail if c.isdigit())
        zone = tail[len(digits) :]
        return f"{head}.{digits[:6]}{zone}"
    return value


Address = Annotated[str, Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")]
ShortText = Annotated[str, Field(max_length=200)]


class _Event(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    MessageID: Annotated[str, Field(max_length=128)] | None = None
    MessageStream: ShortText | None = None
    ServerID: Annotated[int, Field(ge=0)] | None = None
    Metadata: dict[ShortText, Annotated[str, Field(max_length=200)]] | None = None

    @property
    def outbox_id(self) -> uuid.UUID | None:
        raw = (self.Metadata or {}).get("outbox_id")
        try:
            return uuid.UUID(raw) if raw else None
        except ValueError:
            return None

    @property
    def category(self) -> str | None:
        value = (self.Metadata or {}).get("category")
        return value[:60] if value else None


class BounceEvent(_Event):
    RecordType: Literal["Bounce"]
    ID: Annotated[int, Field(ge=0)]
    Type: ShortText
    Email: Address
    BouncedAt: datetime
    Inactive: bool = False

    _when = field_validator("BouncedAt", mode="before")(_timestamp)


class ComplaintEvent(_Event):
    RecordType: Literal["SpamComplaint"]
    ID: Annotated[int, Field(ge=0)]
    Email: Address
    BouncedAt: datetime

    _when = field_validator("BouncedAt", mode="before")(_timestamp)


class DeliveryEvent(_Event):
    RecordType: Literal["Delivery"]
    MessageID: Annotated[str, Field(min_length=1, max_length=128)]
    Recipient: Address
    DeliveredAt: datetime

    _when = field_validator("DeliveredAt", mode="before")(_timestamp)


class SubscriptionChangeEvent(_Event):
    RecordType: Literal["SubscriptionChange"]
    Recipient: Address
    ChangedAt: datetime
    SuppressSending: bool
    SuppressionReason: ShortText | None = None
    Origin: ShortText | None = None

    _when = field_validator("ChangedAt", mode="before")(_timestamp)


ProviderEvent = Annotated[
    BounceEvent | ComplaintEvent | DeliveryEvent | SubscriptionChangeEvent,
    Field(discriminator="RecordType"),
]
_adapter: TypeAdapter[ProviderEvent] = TypeAdapter(ProviderEvent)


class InvalidEventError(ValueError):
    """The payload isn't an event we accept. Carries only field locations, never values."""

    def __init__(self, record_type: str | None, locations: list[str]) -> None:
        super().__init__("invalid provider event")
        self.record_type = record_type
        self.locations = locations


def parse(body: bytes) -> ProviderEvent:
    try:
        return _adapter.validate_json(body)
    except ValueError as exc:
        errors = getattr(exc, "errors", lambda **_: [])(include_input=False)
        locations = sorted({".".join(str(p) for p in e.get("loc", ())) for e in errors})[:10]
        record_type = None
        if errors and errors[0].get("type") == "union_tag_invalid":
            record_type = "unsupported"
        raise InvalidEventError(record_type, locations) from None


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:40]


def event_key(event: ProviderEvent) -> str:
    """Durable deduplication key. Never contains an address."""
    if isinstance(event, BounceEvent):
        return f"bounce:{event.ID}"
    if isinstance(event, ComplaintEvent):
        return f"complaint:{event.ID}"
    # Keyed (never a plain digest of the address). After a hashing-key rotation the same event
    # gets a new key, which is safe: applying an event twice changes nothing (ordering rules).
    recipient = suppression_keys.all_hashes(event.Recipient)[0][1]
    if isinstance(event, DeliveryEvent):
        # No event id: one message to several recipients gives several events, so Postmark's
        # documented compound identity (message, recipient, time).
        return "delivery:" + _digest(event.MessageID, recipient, event.DeliveredAt.isoformat())
    return "subscription:" + _digest(
        event.MessageID or "-",
        event.ChangedAt.isoformat(),
        str(event.SuppressSending),
        event.SuppressionReason or "-",
        recipient,
    )


def _occurred(event: ProviderEvent) -> datetime:
    if isinstance(event, BounceEvent | ComplaintEvent):
        when = event.BouncedAt
    elif isinstance(event, DeliveryEvent):
        when = event.DeliveredAt
    else:
        when = event.ChangedAt
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _bounce_reason(event: BounceEvent) -> SuppressionReason | None:
    if event.Type in COMPLAINT_TYPES:
        return SuppressionReason.COMPLAINT
    if event.Type in HARD_BOUNCE_TYPES or event.Inactive:
        # Inactive: the provider has deactivated the address and won't send to it.
        return SuppressionReason.HARD_BOUNCE
    if event.Type in SOFT_BOUNCE_TYPES:
        return SuppressionReason.SOFT_BOUNCE
    return None  # auto-responders, challenge mails, address changes, ...


def _subscription_reason(event: SubscriptionChangeEvent) -> SuppressionReason:
    if event.SuppressionReason == "SpamComplaint":
        return SuppressionReason.COMPLAINT
    return SuppressionReason.HARD_BOUNCE  # HardBounce, ManualSuppression or unknown


FAILURE_CLASS = {
    SuppressionReason.HARD_BOUNCE: "bounced_hard",
    SuppressionReason.SOFT_BOUNCE: "bounced_soft",
    SuppressionReason.COMPLAINT: "complained",
}


def address_of(event: ProviderEvent) -> str:
    return event.Email if isinstance(event, BounceEvent | ComplaintEvent) else event.Recipient


def _same_recipient(row: EmailOutbox, address: str) -> bool:
    """Whether ``address`` is the row's recipient, by keyed hash. Rows without a hash (queued
    before D4e) or under a retired hashing key never match: fail closed."""
    if not row.recipient_hash or not row.recipient_key_version:
        return False
    try:
        digest = suppression_keys.address_hash(address, row.recipient_key_version)
    except KeyError:
        return False
    return hmac.compare_digest(digest, row.recipient_hash)


async def _mark_outbox(db: AsyncSession, event: ProviderEvent, failure: str | None) -> None:
    """Annotate the outbox row the event concerns, only if it really is that row: the metadata
    names it, the recipient matches its keyed hash, and the provider message id (once known)
    matches. Anything else changes no row (the address-level suppression still applies)."""
    outbox_id = event.outbox_id
    if outbox_id is None:
        return
    row = await db.get(EmailOutbox, outbox_id, with_for_update=True)
    if row is None or not _same_recipient(row, address_of(event)):
        return
    if event.MessageID and row.provider_message_id and event.MessageID != row.provider_message_id:
        return
    if event.MessageID and not row.provider_message_id:
        row.provider_message_id = event.MessageID[:128]
    record = await db.scalar(
        select(EmailProviderEvent).where(
            EmailProviderEvent.provider == PROVIDER,
            EmailProviderEvent.event_key == event_key(event),
        )
    )
    if record is not None:
        record.outbox_id = row.id
    # Never downgrade: a late delivery event doesn't hide an earlier hard bounce.
    rank = {None: 0, "bounced_soft": 1, "bounced_hard": 2, "complained": 3}
    if failure is not None and rank.get(failure, 0) > rank.get(row.failure_class, 0):
        row.failure_class = failure


def _foreign(event: ProviderEvent) -> str | None:
    settings = get_settings()
    expected_server = settings.email_provider_server_id
    if expected_server is not None and event.ServerID != expected_server:
        return "ignored_other_server"
    if event.MessageStream is not None and event.MessageStream != settings.email_message_stream:
        return "ignored_other_stream"
    return None


async def record(
    db: AsyncSession, event: ProviderEvent, *, received_at: datetime | None = None
) -> str:
    """Apply one validated event. Returns the outcome (``duplicate`` if already recorded).
    The caller commits."""
    now = received_at or datetime.now(UTC)
    occurred = min(_occurred(event), now)  # future-dated: as of receipt
    if _occurred(event) > now + FUTURE_TOLERANCE:
        logger.warning("email_event_future_dated", extra={"record_type": event.RecordType})
    key = event_key(event)
    inserted = await db.scalar(
        insert(EmailProviderEvent)
        .values(
            provider=PROVIDER,
            event_key=key,
            record_type=event.RecordType,
            occurred_at=occurred,
            received_at=now,
            outbox_id=None,  # set only once the event is matched to its row
            category=event.category,
            outcome="processing",
        )
        .on_conflict_do_nothing(index_elements=["provider", "event_key"])
        .returning(EmailProviderEvent.id)
    )
    if inserted is None:
        return "duplicate"
    foreign = _foreign(event)
    if foreign is not None:
        # Another environment's server or stream (e.g. staging events sent to production):
        # recorded for the alert, never applied.
        logger.warning("email_event_foreign", extra={"record_type": event.RecordType})
        outcome = foreign
    else:
        stale = occurred < now - STALE_AFTER
        outcome = await _apply(db, event, occurred, key, stale)
        if stale:
            logger.warning(
                "email_event_stale", extra={"record_type": event.RecordType, "outcome": outcome}
            )
    row = await db.get(EmailProviderEvent, inserted)
    assert row is not None
    row.outcome = outcome
    await db.flush()
    return outcome


async def _apply(
    db: AsyncSession, event: ProviderEvent, occurred: datetime, key: str, stale: bool
) -> str:
    if isinstance(event, DeliveryEvent):
        await _mark_outbox(db, event, None)
        return "delivered"
    if isinstance(event, ComplaintEvent):
        reason: SuppressionReason | None = SuppressionReason.COMPLAINT
        address = event.Email
    elif isinstance(event, BounceEvent):
        reason = _bounce_reason(event)
        address = event.Email
    else:
        address = event.Recipient
        if not event.SuppressSending:
            if stale:
                return "reactivation_stale"  # never lift a suppression on old news
            return await email_suppression.reactivate(db, address, occurred)
        reason = _subscription_reason(event)
    if reason is None:
        await _mark_outbox(db, event, None)
        return "ignored_type"
    if reason is SuppressionReason.SOFT_BOUNCE and stale:
        # Its 72-hour hold has passed; recording it would suppress nothing useful.
        await _mark_outbox(db, event, FAILURE_CLASS[reason])
        return "soft_bounce_stale"
    await email_suppression.suppress(db, address, reason, occurred, source=PROVIDER, event_key=key)
    await _mark_outbox(db, event, FAILURE_CLASS[reason])
    return f"suppressed_{reason.value}"
