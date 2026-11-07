"""Data retention (docs/architecture.md §12, app/services/retention.py): report evidence 12 months
after closing, deleted Q&A text after 30 days; dry run unless enabled; ids-only audit trail."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    ContentStatus,
    QuestionCategory,
    ReportReason,
    ReportStatus,
    ReportTargetType,
    UserRole,
)
from app.core.exceptions import ConflictError
from app.models.qa import Answer, Question
from app.models.safety import AuditLog, Report
from app.models.user import User
from app.services import moderation, retention
from tests.factories import create_university, create_user

NOW = datetime.now(UTC)
MESSAGE_EVIDENCE = {
    "kind": "messages",
    "messages": [{"id": str(uuid.uuid4()), "seq": 1, "body": "private text", "sent_at": "x"}],
    "captured_at": "2025-01-01T00:00:00+00:00",
}
PROFILE_EVIDENCE = {
    "profile": {"display_name": "Sam", "headline": "Private headline", "bio": "Private bio"},
    "captured_at": "2025-01-01T00:00:00+00:00",
}


async def report(
    db: AsyncSession,
    target: User,
    *,
    status: ReportStatus,
    closed_days_ago: int | None = None,
    target_type: ReportTargetType = ReportTargetType.USER,
    target_id: uuid.UUID | None = None,
    evidence: dict[str, Any] | None = None,
) -> Report:
    reporter = await create_user(db)
    row = Report(
        reporter_id=reporter.id,
        target_type=target_type,
        target_id=target_id or target.id,
        target_user_id=target.id,
        reason=ReportReason.HARASSMENT,
        evidence=dict(evidence or PROFILE_EVIDENCE),
        status=status,
        resolved_at=NOW - timedelta(days=closed_days_ago) if closed_days_ago is not None else None,
    )
    db.add(row)
    await db.flush()
    return row


async def audit_actions(db: AsyncSession, target_id: uuid.UUID) -> list[str]:
    rows = await db.execute(select(AuditLog.action).where(AuditLog.target_id == target_id))
    return list(rows.scalars())


async def test_report_evidence_is_purged_only_when_closed_long_ago_and_not_held(
    db: AsyncSession,
) -> None:
    alice, bob, carol = [await create_user(db) for _ in range(3)]
    due = await report(db, alice, status=ReportStatus.RESOLVED, closed_days_ago=400)
    recent = await report(db, alice, status=ReportStatus.DISMISSED, closed_days_ago=100)
    still_open = await report(db, bob, status=ReportStatus.OPEN)
    held = await report(db, bob, status=ReportStatus.RESOLVED_NO_ACTION, closed_days_ago=500)
    messages = await report(
        db,
        carol,
        status=ReportStatus.DISMISSED,
        closed_days_ago=366,
        target_type=ReportTargetType.CONVERSATION,
        target_id=uuid.uuid4(),
        evidence=MESSAGE_EVIDENCE,
    )

    # Dry run: counts only, nothing changes.
    assert await retention.purge_report_evidence(db, NOW, apply=False) == 2
    await db.refresh(due)
    assert due.evidence == PROFILE_EVIDENCE and due.evidence_purged_at is None

    assert await retention.purge_report_evidence(db, NOW, apply=True) == 2
    for row in (due, recent, still_open, held, messages):
        await db.refresh(row)
    assert due.evidence == {"captured_at": PROFILE_EVIDENCE["captured_at"], "purged": True}
    assert due.evidence_purged_at == NOW
    assert messages.evidence == {
        "kind": "messages",
        "captured_at": MESSAGE_EVIDENCE["captured_at"],
        "message_count": 1,
        "purged": True,
    }
    assert "private text" not in str(messages.evidence)
    # Kept: closed recently, still open, and held while the member has another open report.
    for kept in (recent, still_open, held):
        assert kept.evidence_purged_at is None and kept.evidence["profile"]["bio"] == "Private bio"
    # The report itself, its outcome and an ids-only audit entry stay.
    assert due.status is ReportStatus.RESOLVED
    assert await audit_actions(db, due.id) == ["retention.report_evidence_purged"]
    # Idempotent.
    assert await retention.purge_report_evidence(db, NOW, apply=True) == 0


async def test_staff_see_that_evidence_was_purged(db: AsyncSession) -> None:
    admin = await create_user(db, role=UserRole.ADMIN)
    target = await create_user(db)
    row = await report(
        db,
        target,
        status=ReportStatus.RESOLVED,
        closed_days_ago=400,
        target_type=ReportTargetType.CONVERSATION,
        target_id=uuid.uuid4(),
        evidence=MESSAGE_EVIDENCE,
    )
    await retention.purge_report_evidence(db, NOW, apply=True)
    detail = await moderation.get_report(db, admin, row.id)
    assert detail.evidence["purged"] is True
    assert detail.evidence["message_count"] == 1
    with pytest.raises(ConflictError) as error:
        await moderation.view_message_evidence(db, admin, row.id, "Checking the record")
    assert error.value.code == "evidence_purged"


async def post(db: AsyncSession, author: User, *, deleted_days_ago: int | None) -> Question:
    university = await create_university(db)
    question = Question(
        author_id=author.id,
        university_id=university.id,
        category=QuestionCategory.GENERAL,
        title="A question that was asked",
        body="Some personal details the author later deleted.",
        deleted_at=NOW - timedelta(days=deleted_days_ago) if deleted_days_ago is not None else None,
    )
    db.add(question)
    await db.flush()
    return question


async def test_deleted_posts_lose_their_text_after_30_days_unless_reported(
    db: AsyncSession,
) -> None:
    author, reporter = await create_user(db), await create_user(db)
    old = await post(db, author, deleted_days_ago=40)
    fresh = await post(db, author, deleted_days_ago=10)
    reported = await post(db, author, deleted_days_ago=90)
    visible = await post(db, author, deleted_days_ago=None)
    old_answer = Answer(
        question_id=visible.id,
        author_id=author.id,
        body="An answer deleted long ago.",
        deleted_at=NOW - timedelta(days=31),
        share_academic_context=True,
    )
    live_answer = Answer(question_id=visible.id, author_id=author.id, body="Still here.")
    db.add_all([old_answer, live_answer])
    db.add(
        Report(
            reporter_id=reporter.id,
            target_type=ReportTargetType.QUESTION,
            target_id=reported.id,
            target_user_id=author.id,
            reason=ReportReason.SPAM,
            evidence={"kind": "question"},
            status=ReportStatus.OPEN,
        )
    )
    await db.flush()

    assert await retention.purge_deleted_posts(db, NOW, apply=False) == (1, 1)
    await db.refresh(old)
    assert old.body.startswith("Some personal details")

    assert await retention.purge_deleted_posts(db, NOW, apply=True) == (1, 1)
    for row in (old, fresh, reported, visible, old_answer, live_answer):
        await db.refresh(row)
    assert (old.title, old.body) == (retention.DELETED_TITLE, retention.DELETED_QUESTION_BODY)
    assert old.status is ContentStatus.VISIBLE and old.deleted_at is not None  # still deleted
    assert old_answer.body == retention.DELETED_ANSWER_BODY
    assert old_answer.share_academic_context is False
    for kept in (fresh, reported, visible):
        assert kept.body.startswith("Some personal details")
    assert live_answer.body == "Still here."
    assert await audit_actions(db, old.id) == ["retention.deleted_post_purged"]
    assert await retention.purge_deleted_posts(db, NOW, apply=True) == (0, 0)


async def test_the_worker_job_is_a_dry_run_until_enabled(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    author = await create_user(db)
    question = await post(db, author, deleted_days_ago=45)
    settings = get_settings()

    assert settings.retention_purge_enabled is False
    await retention.retention(db, NOW)
    await db.refresh(question)
    assert question.body.startswith("Some personal details")

    monkeypatch.setattr(settings, "retention_purge_enabled", True)
    await retention.retention(db, NOW)
    await db.refresh(question)
    assert question.body == retention.DELETED_QUESTION_BODY
