"""Directory provenance: import-run tracking and institution publication (D2).

The IPEDS importer itself is D3; these are the tracked, tested primitives it will use.

* An import run records the file's checksum; the same file can be **applied** only once (checked
  here with a clear error, and enforced by a partial unique index). Every change it makes is
  recorded with the previous values, which is what makes a run reversible.
* Publication is the approval state of a directory record. Only a published record can be active
  (a CHECK). In staging and production, publishing needs an official or staff-added record whose
  source was validated; a member suggestion stays a draft until reviewed.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    DataSource,
    ImportAction,
    ImportEntityType,
    ImportRunStatus,
    ImportSource,
    PublicationStatus,
    UserRole,
)
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError
from app.models.directory import DirectoryImportChange, DirectoryImportRun
from app.models.university import University
from app.models.user import User
from app.services.audit import record_audit
from app.services.staff_context import staff_action


def _require_admin(actor: User | None) -> None:
    if actor is None or actor.role is not UserRole.ADMIN:
        raise ForbiddenError("Only UniBridge administrators can change the directory.")


def file_checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# --- Import runs ------------------------------------------------------------------------------


@staff_action()
async def begin_import_run(
    db: AsyncSession,
    actor: User,
    *,
    source: ImportSource,
    release: str,
    file_name: str,
    file_sha256: str,
    row_count: int,
    dry_run: bool,
) -> DirectoryImportRun:
    _require_admin(actor)
    if not dry_run:
        applied = await db.scalar(
            select(DirectoryImportRun.id).where(
                DirectoryImportRun.source == source,
                DirectoryImportRun.file_sha256 == file_sha256,
                DirectoryImportRun.status == ImportRunStatus.APPLIED,
            )
        )
        if applied is not None:
            raise ConflictError(
                "This file was already applied. Roll that run back before applying it again.",
                code="import_already_applied",
            )
    run = DirectoryImportRun(
        source=source,
        release=release.strip(),
        file_name=file_name,
        file_sha256=file_sha256,
        row_count=row_count,
        dry_run=dry_run,
        status=ImportRunStatus.DRY_RUN if dry_run else ImportRunStatus.RUNNING,
        started_by_id=actor.id,
        # Set here, not by the database: runs in one transaction must still be ordered.
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC) if dry_run else None,
    )
    db.add(run)
    await db.flush()
    return run


async def record_import_change(
    db: AsyncSession,
    run: DirectoryImportRun,
    *,
    entity_type: ImportEntityType,
    entity_id: uuid.UUID,
    action: ImportAction,
    previous: dict[str, Any] | None,
    current: dict[str, Any],
) -> DirectoryImportChange:
    """Record one change. Updates, closures and merges must carry the previous values."""
    if run.status is not ImportRunStatus.RUNNING:
        raise ConflictError(
            "Changes can only be recorded on a running import.", code="import_not_running"
        )
    is_new = action in (ImportAction.INSERT, ImportAction.DISCOVER)
    if is_new != (previous is None):
        raise BadRequestError(
            "Inserts have no previous values; every other change must record them.",
            code="import_change_invalid",
        )
    change = DirectoryImportChange(
        run_id=run.id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        previous=previous,
        current=current,
    )
    db.add(change)
    await db.flush()
    return change


@staff_action()
async def finish_import_run(
    db: AsyncSession,
    run: DirectoryImportRun,
    actor: User,
    *,
    counts: dict[str, int],
    error: str | None = None,
) -> None:
    if run.status is not ImportRunStatus.RUNNING:
        raise ConflictError("This import isn't running.", code="import_not_running")
    run.status = ImportRunStatus.FAILED if error else ImportRunStatus.APPLIED
    run.counts = counts
    run.error = error[:500] if error else None
    run.finished_at = datetime.now(UTC)
    await db.flush()  # the partial unique index refuses a second applied run of the same file
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action=f"directory_import.{run.status.value}",
        target_type="directory_import_run",
        target_id=run.id,
        details={"source": run.source.value, "release": run.release, "counts": counts},
    )


# --- Publication ------------------------------------------------------------------------------


@staff_action()
async def validate_source(
    db: AsyncSession, university: University, actor: User, *, release: str
) -> None:
    """Record that a person checked this record against its named source release."""
    _require_admin(actor)
    if not release.strip():
        raise BadRequestError("Name the source release that was checked.", code="release_required")
    university.source_release = release.strip()[:40]
    university.source_validated_at = datetime.now(UTC)
    university.source_validated_by_id = actor.id
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="university.source_validated",
        target_type="university",
        target_id=university.id,
        details={"release": university.source_release},
    )


def publication_blockers(university: University, *, deployed: bool) -> list[str]:
    blockers: list[str] = []
    if university.data_source is DataSource.DEMO_SEED and deployed:
        blockers.append("demo records are never published in staging or production")
    if university.data_source is DataSource.USER_SUBMITTED and deployed:
        blockers.append("a member suggestion must be reviewed and re-sourced first")
    unvalidated = university.source_validated_at is None or not university.source_release
    if (university.data_source is DataSource.OFFICIAL or deployed) and unvalidated:
        blockers.append("the source hasn't been validated")
    if university.publication_hold_reason:
        blockers.append("a reviewer placed it on hold")
    return blockers


@staff_action()
async def publish_university(db: AsyncSession, university: University, actor: User) -> None:
    _require_admin(actor)
    blockers = publication_blockers(university, deployed=get_settings().is_deployed)
    if blockers:
        raise ConflictError(
            "This institution can't be published: " + "; ".join(blockers) + ".",
            code="publication_blocked",
        )
    now = datetime.now(UTC)
    university.publication_status = PublicationStatus.PUBLISHED
    university.published_at = university.published_at or now
    university.is_active = True
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="university.published",
        target_type="university",
        target_id=university.id,
    )


@staff_action()
async def withdraw_university(
    db: AsyncSession, university: University, actor: User, *, reason: str | None = None
) -> None:
    """Hide a record without deleting it: affiliations stay attached."""
    _require_admin(actor)
    university.is_active = False
    university.publication_status = PublicationStatus.WITHDRAWN
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="university.withdrawn",
        target_type="university",
        target_id=university.id,
        details={"reason": reason.strip()[:HOLD_REASON_MAX]} if reason else None,
    )


# --- Publication holds (D5 review) --------------------------------------------------------------

HOLD_REASON_MAX = 1000


@staff_action()
async def hold_university(
    db: AsyncSession, university: University, actor: User, *, reason: str
) -> None:
    """Keep an unpublished record from being published until a reviewer releases it. The
    database stamps who placed the hold and when from the staff session."""
    _require_admin(actor)
    reason = reason.strip()
    if not reason:
        raise BadRequestError("Say why this institution is on hold.", code="hold_reason_required")
    if university.publication_status is PublicationStatus.PUBLISHED or university.is_active:
        raise ConflictError(
            "Withdraw this institution before placing it on hold.", code="hold_needs_withdrawal"
        )
    previous = university.publication_hold_reason
    university.publication_hold_reason = reason[:HOLD_REASON_MAX]
    university.publication_hold_at = datetime.now(UTC)
    university.publication_hold_by_id = actor.id
    await db.flush()
    await db.refresh(university)
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="university.held",
        target_type="university",
        target_id=university.id,
        details={"reason": university.publication_hold_reason, "previous": previous},
    )


@staff_action()
async def release_hold(
    db: AsyncSession, university: University, actor: User, *, reason: str
) -> None:
    """Release a hold. The record stays unpublished: publishing is a separate decision."""
    _require_admin(actor)
    reason = reason.strip()
    if not reason:
        raise BadRequestError("Say why the hold is released.", code="hold_reason_required")
    if not university.publication_hold_reason:
        raise ConflictError("This institution isn't on hold.", code="not_on_hold")
    held = university.publication_hold_reason
    university.publication_hold_reason = None
    university.publication_hold_at = None
    university.publication_hold_by_id = None
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="university.hold_released",
        target_type="university",
        target_id=university.id,
        details={"hold": held, "reason": reason[:HOLD_REASON_MAX]},
    )
