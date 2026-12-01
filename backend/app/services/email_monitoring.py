"""Email delivery monitoring (D4e-6): a privacy-safe snapshot, alert rules, daily metrics.

Everything here is counts, ages and rates: no addresses, subjects, codes or provider text. The
worker's maintenance pass logs ``email_alert`` (warning, one per firing rule) for the log-based
alerting to page on, and ``email_delivery_snapshot`` (info) for dashboards; staff see the same
snapshot at ``GET /api/v1/admin/email-delivery``. Thresholds are starting points, documented in
UNIBRIDGE_EMAIL_OPERATIONS_RUNBOOK.md with what to do when each fires.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import Float, and_, cast, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import EmailStatus
from app.models.email_delivery import EmailProviderEvent
from app.models.notification import EmailOutbox
from app.models.ops import MetricsDaily
from app.workers.maintenance import register

logger = logging.getLogger("app.email_monitoring")

QUEUED = (EmailStatus.PENDING, EmailStatus.SENDING)
METRIC_PREFIX = "email."
METRIC_RETENTION = timedelta(days=730)  # D4e-8: daily metrics two years


@dataclass(frozen=True)
class Thresholds:
    oldest_queued_seconds: int = 600  # 10 minutes: codes expire, members are waiting
    permanent_failures_per_hour: int = 5
    repeated_temporary_rows: int = 3  # rows on their third or later attempt
    outage_temporary_rows: int = 5  # temporary failures, nothing sent in the last 15 min
    complaint_rate: float = 0.001  # 0.1 % of sent mail over 7 days
    hard_bounce_rate: float = 0.04  # 4 % of sent mail over 7 days
    min_volume_for_rates: int = 200


THRESHOLDS = Thresholds()


@dataclass
class Snapshot:
    at: datetime
    queued: int = 0
    oldest_queued_seconds: int = 0
    retrying: int = 0  # queued rows that already failed at least once
    repeated_temporary: int = 0  # queued rows on their third or later attempt
    provider_authentication_failures: int = 0  # queued rows whose last error was auth
    last_hour: dict[str, int] = field(default_factory=dict)  # final states in the last hour
    sent_last_15_minutes: int = 0
    latency_p50_seconds: float | None = None
    latency_p95_seconds: float | None = None
    sent_7_days: int = 0
    hard_bounces_7_days: int = 0
    soft_bounces_7_days: int = 0
    complaints_7_days: int = 0
    stale_events_7_days: int = 0
    foreign_events_7_days: int = 0  # other server or stream: misrouted environment
    undecryptable_last_day: int = 0  # failed unsent: key missing or data tampered
    queued_under_missing_key: int = 0
    suppressions_under_missing_key: int = 0
    alerts: list[str] = field(default_factory=list)

    @property
    def complaint_rate(self) -> float | None:
        return self.complaints_7_days / self.sent_7_days if self.sent_7_days else None

    @property
    def hard_bounce_rate(self) -> float | None:
        return self.hard_bounces_7_days / self.sent_7_days if self.sent_7_days else None

    def as_log(self) -> dict[str, object]:
        data = asdict(self)
        data["at"] = self.at.isoformat()
        data["complaint_rate"] = self.complaint_rate
        data["hard_bounce_rate"] = self.hard_bounce_rate
        return data


async def snapshot(db: AsyncSession, now: datetime | None = None) -> Snapshot:
    now = now or datetime.now(UTC)
    snap = Snapshot(at=now)
    queued = and_(EmailOutbox.status.in_(QUEUED))
    row = (
        await db.execute(
            select(
                func.count(),
                func.min(EmailOutbox.created_at),
                func.count().filter(EmailOutbox.attempts >= 1, EmailOutbox.last_error.is_not(None)),
                func.count().filter(EmailOutbox.attempts >= 3),
                func.count().filter(
                    EmailOutbox.last_error.like("temporary:provider_authentication%")
                ),
            ).where(queued)
        )
    ).one()
    snap.queued, oldest, snap.retrying, snap.repeated_temporary, auth = row
    snap.provider_authentication_failures = auth
    if oldest is not None:
        snap.oldest_queued_seconds = max(0, int((now - oldest).total_seconds()))
    hour_ago = now - timedelta(hours=1)
    final = await db.execute(
        select(EmailOutbox.status, func.count())
        .where(
            EmailOutbox.status.not_in(QUEUED),
            func.coalesce(EmailOutbox.sent_at, EmailOutbox.created_at) >= hour_ago,
        )
        .group_by(EmailOutbox.status)
    )
    snap.last_hour = {status.value: int(count) for status, count in final.all()}
    snap.sent_last_15_minutes = int(
        await db.scalar(
            select(func.count()).where(
                EmailOutbox.status == EmailStatus.SENT,
                EmailOutbox.sent_at >= now - timedelta(minutes=15),
            )
        )
        or 0
    )
    latency = func.extract("epoch", EmailOutbox.sent_at - EmailOutbox.created_at)
    p50, p95 = (
        await db.execute(
            select(
                func.percentile_cont(0.5).within_group(cast(latency, Float)),
                func.percentile_cont(0.95).within_group(cast(latency, Float)),
            ).where(EmailOutbox.status == EmailStatus.SENT, EmailOutbox.sent_at >= hour_ago)
        )
    ).one()
    snap.latency_p50_seconds = round(p50, 1) if p50 is not None else None
    snap.latency_p95_seconds = round(p95, 1) if p95 is not None else None
    week_ago = now - timedelta(days=7)
    snap.sent_7_days = int(
        await db.scalar(
            select(func.count()).where(
                EmailOutbox.status == EmailStatus.SENT, EmailOutbox.sent_at >= week_ago
            )
        )
        or 0
    )
    outcomes = dict(
        (
            await db.execute(
                select(EmailProviderEvent.outcome, func.count())
                .where(EmailProviderEvent.received_at >= week_ago)
                .group_by(EmailProviderEvent.outcome)
            )
        ).all()
    )
    snap.hard_bounces_7_days = int(outcomes.get("suppressed_hard_bounce", 0))
    snap.soft_bounces_7_days = int(
        outcomes.get("suppressed_soft_bounce", 0) + outcomes.get("soft_bounce_stale", 0)
    )
    snap.complaints_7_days = int(outcomes.get("suppressed_complaint", 0))
    snap.stale_events_7_days = int(
        outcomes.get("reactivation_stale", 0) + outcomes.get("soft_bounce_stale", 0)
    )
    snap.foreign_events_7_days = int(
        outcomes.get("ignored_other_server", 0) + outcomes.get("ignored_other_stream", 0)
    )
    snap.undecryptable_last_day = int(
        await db.scalar(
            select(func.count()).where(
                EmailOutbox.failure_class == "undecryptable",
                EmailOutbox.created_at >= now - timedelta(days=1),
            )
        )
        or 0
    )
    from app.services.email_maintenance import email_key_findings

    for finding in await email_key_findings(db):
        if finding.category.startswith("queued email"):
            snap.queued_under_missing_key = finding.count
        else:
            snap.suppressions_under_missing_key = finding.count
    snap.alerts = alerts(snap)
    return snap


def alerts(snap: Snapshot, limits: Thresholds = THRESHOLDS) -> list[str]:
    fired: list[str] = []
    if snap.undecryptable_last_day or snap.queued_under_missing_key:
        fired.append("encryption_key_missing")  # mail is failing unsent: restore the key
    if snap.suppressions_under_missing_key:
        fired.append("suppression_key_missing")  # suppressions no longer matched
    if snap.foreign_events_7_days:
        fired.append("foreign_provider_events")  # another environment's webhook points here
    if snap.provider_authentication_failures:
        fired.append("provider_authentication")  # credentials wrong or revoked: page now
    if snap.queued and snap.oldest_queued_seconds > limits.oldest_queued_seconds:
        fired.append("queue_age")
    if snap.last_hour.get(EmailStatus.FAILED.value, 0) >= limits.permanent_failures_per_hour:
        fired.append("permanent_failures")
    if snap.repeated_temporary >= limits.repeated_temporary_rows:
        fired.append("repeated_temporary_failures")
    if snap.retrying >= limits.outage_temporary_rows and snap.sent_last_15_minutes == 0:
        fired.append("provider_outage")
    if snap.sent_7_days >= limits.min_volume_for_rates:
        if (snap.complaint_rate or 0) > limits.complaint_rate:
            fired.append("complaint_rate")
        if (snap.hard_bounce_rate or 0) > limits.hard_bounce_rate:
            fired.append("hard_bounce_rate")
    elif snap.complaints_7_days:
        fired.append("complaint_received")  # low volume: every complaint is worth a look
    if snap.stale_events_7_days:
        fired.append("stale_provider_events")
    return fired


@register
async def email_monitoring_job(db: AsyncSession, now: datetime) -> None:
    snap = await snapshot(db, now)
    logger.info("email_delivery_snapshot", extra={"snapshot": snap.as_log()})
    for alert in snap.alerts:
        logger.warning("email_alert", extra={"alert": alert, "snapshot": snap.as_log()})
    await record_daily_metrics(db, (now - timedelta(days=1)).date())
    await db.execute(
        delete(MetricsDaily).where(
            MetricsDaily.metric.like(f"{METRIC_PREFIX}%"),
            MetricsDaily.day < (now - METRIC_RETENTION).date(),
        )
    )


async def record_daily_metrics(db: AsyncSession, day: date) -> dict[str, float]:
    """Counts for one finished UTC day (idempotent: re-running overwrites the same values).
    Survive the 14-day outbox retention for the 2-year metric history."""
    start = datetime.combine(day, time.min, tzinfo=UTC)
    end = start + timedelta(days=1)
    stamp = func.coalesce(EmailOutbox.sent_at, EmailOutbox.created_at)
    values: dict[str, float] = {}
    for status, count in (
        await db.execute(
            select(EmailOutbox.status, func.count())
            .where(EmailOutbox.status.not_in(QUEUED), stamp >= start, stamp < end)
            .group_by(EmailOutbox.status)
        )
    ).all():
        values[f"{METRIC_PREFIX}{status.value}"] = float(count)
    for outcome, count in (
        await db.execute(
            select(EmailProviderEvent.outcome, func.count())
            .where(EmailProviderEvent.received_at >= start, EmailProviderEvent.received_at < end)
            .group_by(EmailProviderEvent.outcome)
        )
    ).all():
        values[f"{METRIC_PREFIX}event.{outcome}"[:80]] = float(count)
    for metric, value in values.items():
        await db.execute(
            insert(MetricsDaily)
            .values(day=day, metric=metric, value=value)
            .on_conflict_do_update(
                index_elements=[MetricsDaily.day, MetricsDaily.metric], set_={"value": value}
            )
        )
    return values
