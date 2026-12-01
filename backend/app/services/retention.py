"""Data-retention jobs run by the worker (see ``app.workers.maintenance``) and by
``python -m app.scripts.retention``. Policy: ``docs/architecture.md`` §12.

* **Report evidence** (the staff-only snapshot) is deleted 12 months after the report was
  closed. Kept while the same member has another open or in-review report (the closest thing to
  "escalated" the data has). The report row, its outcome, notes and the audit trail stay; the
  evidence keeps only non-content metadata (kind, capture time, message count) and
  ``evidence_purged_at`` records when.
* **Soft-deleted questions and answers** have their text replaced 30 days after the author
  deleted them, unless an open or in-review report is about them.

Both are **dry runs unless ``RETENTION_PURGE_ENABLED=true``**: the worker then only logs how many
rows are due. Every purge is idempotent, works in bounded batches, logs counts only (never
content) and writes one ``retention.*`` audit entry per row with ids only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Exists, Select, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased

# D4d-7: registers its own maintenance job.
import app.services.verification_expiry  # noqa: F401
from app.core.config import get_settings
from app.core.enums import ReportStatus, ReportTargetType
from app.models.qa import Answer, Question
from app.models.safety import Report

# D4e: email re-encryption, retention and monitoring jobs register themselves on import.
from app.services import email_maintenance, email_monitoring  # noqa: F401
from app.services.audit import record_audit
from app.workers.maintenance import register

logger = logging.getLogger("app.retention")

BATCH_SIZE = 500
CLOSED = (ReportStatus.RESOLVED, ReportStatus.RESOLVED_NO_ACTION, ReportStatus.DISMISSED)
ACTIVE = (ReportStatus.OPEN, ReportStatus.IN_REVIEW)
# Non-content evidence fields kept after a purge (``purged`` tells staff screens what happened).
KEPT_EVIDENCE_KEYS = ("kind", "captured_at")
DELETED_TITLE = "[deleted by author]"
DELETED_QUESTION_BODY = "This question was deleted by its author."
DELETED_ANSWER_BODY = "This answer was deleted by its author."
SYSTEM_ROLE = "system"


@dataclass(frozen=True)
class RetentionResult:
    report_evidence: int = 0
    questions: int = 0
    answers: int = 0
    applied: bool = False


def _minimal_evidence(evidence: dict[str, Any] | None) -> dict[str, Any]:
    evidence = evidence or {}
    kept = {key: evidence[key] for key in KEPT_EVIDENCE_KEYS if key in evidence}
    messages = evidence.get("messages")
    if isinstance(messages, list):
        kept["message_count"] = len(messages)
    elif "message_count" in evidence:
        kept["message_count"] = evidence["message_count"]
    kept["purged"] = True
    return kept


def _due_reports(now: datetime) -> Select[tuple[Report]]:
    other = aliased(Report)
    held = exists().where(
        other.target_user_id == Report.target_user_id,
        other.status.in_(ACTIVE),
        other.id != Report.id,
    )
    cutoff = now - timedelta(days=get_settings().report_evidence_retention_days)
    return (
        select(Report)
        .where(
            Report.status.in_(CLOSED),
            Report.resolved_at < cutoff,
            Report.evidence_purged_at.is_(None),
            ~(Report.target_user_id.is_not(None) & held),
        )
        .order_by(Report.resolved_at, Report.id)
        .limit(BATCH_SIZE)
    )


async def purge_report_evidence(db: AsyncSession, now: datetime, *, apply: bool) -> int:
    """Due reports (count), purging their evidence when ``apply``. The caller commits."""
    stmt = _due_reports(now)
    if apply:
        stmt = stmt.with_for_update(skip_locked=True)
    reports = list((await db.execute(stmt)).scalars())
    if apply:
        for report in reports:
            report.evidence = _minimal_evidence(report.evidence)
            report.evidence_purged_at = now
            await record_audit(
                db,
                actor_id=None,
                actor_role=SYSTEM_ROLE,
                action="retention.report_evidence_purged",
                target_type="report",
                target_id=report.id,
                details={"retention_days": get_settings().report_evidence_retention_days},
            )
        await db.flush()
    return len(reports)


def _reported(target_type: ReportTargetType, column: InstrumentedAttribute[Any]) -> Exists:
    return exists().where(
        Report.target_type == target_type,
        Report.target_id == column,
        Report.status.in_(ACTIVE),
    )


async def purge_deleted_posts(db: AsyncSession, now: datetime, *, apply: bool) -> tuple[int, int]:
    """(questions, answers) whose author deleted them long enough ago, text replaced when
    ``apply``. Posts an open or in-review report is about are kept as they are."""
    cutoff = now - timedelta(days=get_settings().deleted_post_retention_days)
    question_ids = list(
        (
            await db.execute(
                select(Question.id)
                .where(
                    Question.deleted_at < cutoff,
                    Question.body != DELETED_QUESTION_BODY,
                    ~_reported(ReportTargetType.QUESTION, Question.id),
                )
                .order_by(Question.deleted_at, Question.id)
                .limit(BATCH_SIZE)
            )
        ).scalars()
    )
    answer_ids = list(
        (
            await db.execute(
                select(Answer.id)
                .where(
                    Answer.deleted_at < cutoff,
                    Answer.body != DELETED_ANSWER_BODY,
                    ~_reported(ReportTargetType.ANSWER, Answer.id),
                )
                .order_by(Answer.deleted_at, Answer.id)
                .limit(BATCH_SIZE)
            )
        ).scalars()
    )
    if apply:
        if question_ids:
            await db.execute(
                update(Question)
                .where(Question.id.in_(question_ids))
                .values(
                    title=DELETED_TITLE, body=DELETED_QUESTION_BODY, share_academic_context=False
                )
                .execution_options(synchronize_session=False)
            )
        if answer_ids:
            await db.execute(
                update(Answer)
                .where(Answer.id.in_(answer_ids))
                .values(body=DELETED_ANSWER_BODY, share_academic_context=False)
                .execution_options(synchronize_session=False)
            )
        for target_type, ids in (("question", question_ids), ("answer", answer_ids)):
            for post_id in ids:
                await record_audit(
                    db,
                    actor_id=None,
                    actor_role=SYSTEM_ROLE,
                    action="retention.deleted_post_purged",
                    target_type=target_type,
                    target_id=post_id,
                    details={"retention_days": get_settings().deleted_post_retention_days},
                )
    return len(question_ids), len(answer_ids)


async def run_retention(db: AsyncSession, now: datetime, *, apply: bool) -> RetentionResult:
    """Both jobs in the caller's transaction (the caller commits)."""
    evidence = await purge_report_evidence(db, now, apply=apply)
    questions, answers = await purge_deleted_posts(db, now, apply=apply)
    result = RetentionResult(evidence, questions, answers, applied=apply)
    if evidence or questions or answers:
        logger.info(
            "retention_purge" if apply else "retention_dry_run",
            extra={"report_evidence": evidence, "questions": questions, "answers": answers},
        )
    return result


@register
async def retention(db: AsyncSession, now: datetime) -> None:
    await run_retention(db, now, apply=get_settings().retention_purge_enabled)
