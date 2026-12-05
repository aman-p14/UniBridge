"""Reviewer decisions about an applied import's validation sample (D5).

The sample is the one the dry run chose (``validation_sample`` in the run's report): 50
institutions, or every in-scope one in a smaller release. An administrator records one decision
per institution, ``accept`` (checked against an authoritative source) or ``hold`` (unresolved:
the institution is placed on hold and stays unpublished). Validating the release needs a
decision for every sampled institution, and every ``hold`` still held. The database stamps who
decided and when; nothing here accepts a claim that "all were approved".
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ImportRunStatus
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.directory import DirectoryImportRun, DirectoryReviewDecision
from app.models.university import University
from app.models.user import User
from app.services import directory_records
from app.services.audit import record_audit
from app.services.staff_context import staff_action

DECISIONS = ("accept", "hold")


def sample(run: DirectoryImportRun) -> list[dict[str, Any]]:
    """The run's validation sample, as the dry run reported it (the same release and file)."""
    entries = (run.counts or {}).get("validation_sample") or []
    return [e for e in entries if isinstance(e, dict) and isinstance(e.get("unitid"), int)]


@dataclass(frozen=True)
class ReviewState:
    expected: list[dict[str, Any]]
    decisions: dict[int, DirectoryReviewDecision]
    held: set[int]  # sampled UNITIDs whose institution is currently on hold

    @property
    def missing(self) -> list[int]:
        return [e["unitid"] for e in self.expected if e["unitid"] not in self.decisions]

    @property
    def holds_released(self) -> list[int]:
        """Decided ``hold`` but no longer held: the decision must be revisited."""
        return [
            unitid
            for unitid, d in self.decisions.items()
            if d.decision == "hold" and unitid not in self.held
        ]

    @property
    def complete(self) -> bool:
        return bool(self.expected) and not self.missing and not self.holds_released


async def state(db: AsyncSession, run: DirectoryImportRun) -> ReviewState:
    expected = sample(run)
    unitids = [e["unitid"] for e in expected]
    decisions = {
        d.unitid: d
        for d in await db.scalars(
            select(DirectoryReviewDecision).where(
                DirectoryReviewDecision.run_id == run.id,
                DirectoryReviewDecision.unitid.in_(unitids),
            )
        )
    }
    held = set(
        await db.scalars(
            select(University.ipeds_unitid).where(
                University.ipeds_unitid.in_(unitids),
                University.publication_hold_reason.is_not(None),
            )
        )
    )
    return ReviewState(expected=expected, decisions=decisions, held=held)


def require_complete(review: ReviewState) -> None:
    if not review.expected:
        raise ConflictError(
            "This import has no validation sample to review.", code="review_sample_missing"
        )
    if review.missing:
        raise ConflictError(
            f"{len(review.missing)} sampled institutions have no reviewer decision yet.",
            code="review_incomplete",
            details={"missing": review.missing[:50]},
        )
    if review.holds_released:
        raise ConflictError(
            "An institution decided as held is no longer on hold. Review it again.",
            code="review_hold_released",
            details={"unitids": review.holds_released[:50]},
        )


@staff_action()
async def decide(
    db: AsyncSession,
    run: DirectoryImportRun,
    actor: User,
    *,
    unitid: int,
    decision: str,
    note: str | None,
) -> DirectoryReviewDecision:
    """Record (or change) the decision about one sampled institution. ``hold`` places the
    institution on hold; ``accept`` needs it not to be on hold (release the hold first)."""
    directory_records._require_admin(actor)
    if run.status is not ImportRunStatus.APPLIED:
        raise ConflictError("Only an applied import is reviewed.", code="import_not_applied")
    if decision not in DECISIONS:
        raise BadRequestError("The decision is accept or hold.", code="invalid_decision")
    entry = next((e for e in sample(run) if e["unitid"] == unitid), None)
    if entry is None:
        raise NotFoundError("This institution isn't in the import's validation sample.")
    note = (note or "").strip()[: directory_records.HOLD_REASON_MAX] or None
    if decision == "hold" and not note:
        raise BadRequestError("Say what is unresolved.", code="hold_reason_required")
    university = await db.scalar(
        select(University).where(University.ipeds_unitid == unitid).with_for_update()
    )
    if university is None:
        raise NotFoundError("This institution isn't in the directory.")
    if decision == "accept" and university.publication_hold_reason:
        raise ConflictError(
            "This institution is on hold. Release the hold before accepting it.",
            code="institution_on_hold",
        )
    if decision == "hold" and not university.publication_hold_reason:
        await directory_records.hold_university(
            db, university, actor, reason=f"Review of {run.release}: {note}"
        )
    record = await db.scalar(
        select(DirectoryReviewDecision)
        .where(DirectoryReviewDecision.run_id == run.id, DirectoryReviewDecision.unitid == unitid)
        .with_for_update()
    )
    previous = record.decision if record else None
    if record is None:
        record = DirectoryReviewDecision(
            run_id=run.id, unitid=unitid, source_release=run.release, university_id=university.id
        )
        db.add(record)
    record.decision = decision
    record.note = note
    record.university_id = university.id
    record.reviewer_id = actor.id  # the database stamps it from the staff session regardless
    await db.flush()
    await db.refresh(record)
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="directory_review.decided",
        target_type="directory_import_run",
        target_id=run.id,
        details={"unitid": unitid, "decision": decision, "previous": previous, "note": note},
    )
    return record


def decision_out(entry: dict[str, Any], record: DirectoryReviewDecision | None) -> dict[str, Any]:
    return {
        "unitid": entry["unitid"],
        "name": entry.get("name"),
        "city": entry.get("city"),
        "state": entry.get("state"),
        "website": entry.get("website"),
        "sector": entry.get("sector"),
        "aliases": entry.get("aliases"),
        "system": entry.get("system"),
        "picked_as": entry.get("picked_as"),
        "decision": record.decision if record else None,
        "note": record.note if record else None,
        "reviewer_id": record.reviewer_id if record else None,
        "decided_at": record.decided_at if record else None,
    }


def reviewer_ids(review: ReviewState) -> set[uuid.UUID]:
    return {d.reviewer_id for d in review.decisions.values() if d.reviewer_id}
