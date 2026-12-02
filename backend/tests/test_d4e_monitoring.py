"""D4e sub-batch D: monitoring snapshot and alerts, daily metrics, retention, the admin view,
and the email templates (no remote content, no tracking, links only to the web app).
Fictional data only."""

from __future__ import annotations

import inspect
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import EmailStatus, SuppressionReason, UserRole
from app.models.email_delivery import EmailProviderEvent, EmailSuppression
from app.models.notification import EmailOutbox
from app.models.ops import MetricsDaily
from app.services import email as email_templates
from app.services import email_maintenance, email_monitoring, email_suppression
from app.services.email import EmailContent, enqueue_email
from tests.conftest import ClientFactory
from tests.factories import create_user

CONTENT = EmailContent("Fictional", "Fictional body", None)


async def outbox(db: AsyncSession, n: int = 1, **values: Any) -> list[EmailOutbox]:
    rows = []
    for _ in range(n):
        key = f"mon:{uuid.uuid4()}"
        await enqueue_email(
            db, to_email="m@example.net", content=CONTENT, category="fictional", dedupe_key=key
        )
        row = await db.scalar(select(EmailOutbox).where(EmailOutbox.dedupe_key == key))
        assert row is not None
        if values:
            await db.execute(update(EmailOutbox).where(EmailOutbox.id == row.id).values(**values))
            await db.refresh(row)
        rows.append(row)
    return rows


def event(outcome: str, received_at: datetime | None = None) -> EmailProviderEvent:
    when = received_at or datetime.now(UTC)
    return EmailProviderEvent(
        provider="postmark",
        event_key=f"t:{uuid.uuid4()}",
        record_type="Bounce",
        occurred_at=when,
        received_at=when,
        outcome=outcome,
    )


async def test_an_empty_system_raises_no_alerts(db: AsyncSession) -> None:
    await db.execute(update(EmailOutbox).values(status=EmailStatus.CANCELLED))
    snap = await email_monitoring.snapshot(db)
    assert snap.queued == 0 and snap.alerts == []


async def test_queue_age_and_repeated_temporary_failures_alert(db: AsyncSession) -> None:
    now = datetime.now(UTC)
    await outbox(
        db,
        3,
        created_at=now - timedelta(minutes=30),
        attempts=3,
        last_error="temporary:connection",
    )
    snap = await email_monitoring.snapshot(db, now)
    assert snap.oldest_queued_seconds >= 1800
    assert {"queue_age", "repeated_temporary_failures"} <= set(snap.alerts)


async def test_an_outage_alerts_when_nothing_is_sent(db: AsyncSession) -> None:
    await outbox(db, 5, attempts=2, last_error="temporary:connection")
    snap = await email_monitoring.snapshot(db)
    assert "provider_outage" in snap.alerts
    await outbox(db, 1, status=EmailStatus.SENT, sent_at=datetime.now(UTC))
    assert "provider_outage" not in (await email_monitoring.snapshot(db)).alerts


async def test_a_provider_authentication_failure_alerts_immediately(db: AsyncSession) -> None:
    await outbox(db, 1, attempts=1, last_error="temporary:provider_authentication:535")
    assert "provider_authentication" in (await email_monitoring.snapshot(db)).alerts


async def test_permanent_failures_alert(db: AsyncSession) -> None:
    await outbox(db, 5, status=EmailStatus.FAILED, failure_class="permanent_recipient_rejected")
    assert "permanent_failures" in (await email_monitoring.snapshot(db)).alerts


async def test_complaint_and_bounce_rates(db: AsyncSession) -> None:
    db.add(event("suppressed_complaint"))
    await db.flush()
    # Low volume: any complaint is flagged.
    assert "complaint_received" in (await email_monitoring.snapshot(db)).alerts
    snap = email_monitoring.Snapshot(
        at=datetime.now(UTC), sent_7_days=1000, complaints_7_days=2, hard_bounces_7_days=50
    )
    fired = email_monitoring.alerts(snap)
    assert {"complaint_rate", "hard_bounce_rate"} <= set(fired)
    calm = email_monitoring.Snapshot(
        at=datetime.now(UTC), sent_7_days=1000, complaints_7_days=1, hard_bounces_7_days=10
    )
    assert email_monitoring.alerts(calm) == []


async def test_stale_provider_events_are_surfaced(db: AsyncSession) -> None:
    db.add(event("reactivation_stale"))
    await db.flush()
    assert "stale_provider_events" in (await email_monitoring.snapshot(db)).alerts


async def test_latency_percentiles(db: AsyncSession) -> None:
    now = datetime.now(UTC)
    for seconds in (1, 2, 3, 4, 100):
        await outbox(
            db,
            1,
            status=EmailStatus.SENT,
            created_at=now - timedelta(seconds=seconds),
            sent_at=now,
        )
    snap = await email_monitoring.snapshot(db, now)
    assert snap.latency_p50_seconds is not None and 2 <= snap.latency_p50_seconds <= 4
    assert snap.latency_p95_seconds is not None and snap.latency_p95_seconds > 50


async def test_the_snapshot_and_its_log_hold_no_addresses(db: AsyncSession) -> None:
    await outbox(db, 2)
    rendered = str((await email_monitoring.snapshot(db)).as_log())
    assert "@" not in rendered


async def test_daily_metrics_are_recorded_idempotently(db: AsyncSession) -> None:
    yesterday = (datetime.now(UTC) - timedelta(days=1)).date()
    stamp = datetime.combine(yesterday, datetime.min.time(), tzinfo=UTC) + timedelta(hours=12)
    await outbox(db, 3, status=EmailStatus.SENT, sent_at=stamp, created_at=stamp)
    db.add(event("suppressed_hard_bounce", stamp))
    await db.flush()
    first = await email_monitoring.record_daily_metrics(db, yesterday)
    second = await email_monitoring.record_daily_metrics(db, yesterday)
    assert first == second and first["email.sent"] >= 3
    assert first["email.event.suppressed_hard_bounce"] >= 1
    stored = await db.scalar(
        select(MetricsDaily.value).where(
            MetricsDaily.day == yesterday, MetricsDaily.metric == "email.sent"
        )
    )
    assert stored == first["email.sent"]


async def test_retention_limits(db: AsyncSession) -> None:
    now = datetime.now(UTC)
    old_event, recent_event = event("delivered", now - timedelta(days=91)), event("delivered")
    db.add_all([old_event, recent_event])
    db.add(MetricsDaily(day=(now - timedelta(days=800)).date(), metric="email.sent", value=1.0))
    db.add(MetricsDaily(day=(now - timedelta(days=800)).date(), metric="users.total", value=1.0))
    await email_suppression.suppress(
        db,
        "old.hard@example.net",
        SuppressionReason.HARD_BOUNCE,
        now - timedelta(days=900),
        source="test",
    )
    await email_suppression.suppress(
        db,
        "old.soft@example.net",
        SuppressionReason.SOFT_BOUNCE,
        now - timedelta(days=60),
        source="test",
    )
    await db.flush()
    await email_maintenance.prune_email_records(db, now)
    await email_monitoring.email_monitoring_job(db, now)
    ids = set((await db.scalars(select(EmailProviderEvent.id))).all())
    assert old_event.id not in ids and recent_event.id in ids
    metrics = set((await db.scalars(select(MetricsDaily.metric))).all())
    assert "users.total" in metrics  # other metrics untouched
    assert (
        await db.scalar(
            select(MetricsDaily).where(
                MetricsDaily.metric == "email.sent",
                MetricsDaily.day == (now - timedelta(days=800)).date(),
            )
        )
        is None
    )
    reasons = set((await db.scalars(select(EmailSuppression.reason))).all())
    # A hard bounce is never pruned or released by age; a lapsed soft bounce is.
    assert SuppressionReason.HARD_BOUNCE in reasons
    assert await email_suppression.is_suppressed(db, "old.hard@example.net", now)
    assert not await email_suppression.is_suppressed(db, "old.soft@example.net", now)


async def test_finished_outbox_rows_are_pruned_after_14_days(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.workers import email_worker

    now = datetime.now(UTC)
    old = await outbox(db, 5, created_at=now - timedelta(days=15))
    for row, status in zip(old, email_worker.FINAL_STATES, strict=True):
        row.status = status
    await db.flush()

    class Capture:
        async def __aenter__(self) -> AsyncSession:
            return db

        async def __aexit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(email_worker, "get_sessionmaker", lambda: lambda: Capture())

    async def no_jobs(now: datetime) -> None:
        return None

    from app.workers import maintenance

    monkeypatch.setattr(maintenance, "run_all", no_jobs)
    await email_worker.run_maintenance()
    remaining = set((await db.scalars(select(EmailOutbox.id))).all())
    assert not remaining & {row.id for row in old}


async def test_staff_see_delivery_health_members_dont(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    member = await create_user(db)
    await outbox(db, 1)
    staff = await make_client(admin)
    response = await staff.get("/api/v1/admin/email-delivery")
    assert response.status_code == 200
    body = response.json()
    assert body["queued"] >= 1 and "alerts" in body and "verification_paused" in body
    assert "@" not in response.text
    assert (
        await (await make_client(member)).get("/api/v1/admin/email-delivery")
    ).status_code == 401  # stage C: no staff session
    anonymous: httpx.AsyncClient = await make_client()
    assert (await anonymous.get("/api/v1/admin/email-delivery")).status_code == 401


# --- Templates (D4e-7) -------------------------------------------------------------------


def rendered_templates() -> list[EmailContent]:
    samples: list[EmailContent] = []
    for name, function in inspect.getmembers(email_templates, inspect.isfunction):
        if inspect.signature(function).return_annotation not in (EmailContent, "EmailContent"):
            continue
        params = inspect.signature(function).parameters
        args: dict[str, Any] = {}
        for param in params:
            args[param] = None if param == "until" else "Fictional-" + param
        if "code" in params:
            args["code"] = "424242"
        if name == "moderation_notice_email":
            for kind in email_templates._MODERATION_NOTICES:
                samples.append(function(**{**args, "kind": kind}))
            continue
        samples.append(function(**args))
    return samples


def test_every_template_is_covered() -> None:
    assert len(rendered_templates()) >= 13


@pytest.mark.parametrize("content", rendered_templates(), ids=lambda c: c.subject[:40])
def test_templates_load_nothing_remote_and_link_only_to_the_app(content: EmailContent) -> None:
    frontend = get_settings().frontend_url.rstrip("/")
    for body in (content.text, content.html or ""):
        for url in re.findall(r"https?://[^\s\"'<>)]+", body):
            assert url.startswith(frontend + "/") or url == frontend, url
    html = (content.html or "").lower()
    assert "<img" not in html and "<script" not in html and "<link" not in html
    assert "url(" not in html and "@import" not in html and "<iframe" not in html
    assert "src=" not in html


def test_every_email_maintenance_job_is_registered() -> None:
    """The worker runs only what's registered; an import lost to a lint fix once dropped the
    monitoring job silently."""
    import app.services.retention  # noqa: F401
    from app.workers.maintenance import JOBS

    names = {job.__name__ for job in JOBS}
    assert {"reencrypt_pending_job", "prune_email_records", "email_monitoring_job"} <= names
