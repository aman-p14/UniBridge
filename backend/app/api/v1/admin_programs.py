"""Staff endpoints for official academic programs (IPEDS Completions, ``C<year>_A``).

The same shape as the directory import (``admin_directory``): a dry run that writes only its
report; an apply that runs in the background and inserts drafts; reviewer decisions about a
30-institution sample; a publication preview whose token the publication repeats; rollback before
publication, withdrawal after. Every write needs an administrator; apply, decisions, publication,
rollback and withdrawal need a fresh passkey check, and the database enforces both
(``unibridge_program_guard``).
"""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, status
from fastapi import Path as PathParam
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AdminUser, DbSession, StepUpAdmin
from app.api.v1.admin_directory import (
    _UPLOAD,
    MAX_UPLOAD_BYTES,
    FileName,
    JobSessions,
    Release,
    _body,
    _confirmed,
    _database_refusals,
    _import_limit,
    _safe_name,
    _write_limit,
)
from app.core.enums import ImportRunStatus, ImportSource, PublicationStatus
from app.core.exceptions import ConflictError, NotFoundError
from app.models.directory import DirectoryImportRun
from app.models.university import UniversityProgram
from app.models.user import User
from app.schemas.admin_directory import (
    ConfirmBody,
    DecisionBody,
    ImportJobOut,
    ImportRunOut,
    ProgramCountsOut,
    ProgramPreviewOut,
    ProgramReviewOut,
    ProgramRunDetail,
    ProgramSampleOut,
    PublishRunBody,
)
from app.schemas.common import Page
from app.services import directory_jobs, ipeds_programs
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["admin: academic programs"])
BASE = "/admin/directory/program-imports"


async def _run(db: AsyncSession, run_id: uuid.UUID) -> DirectoryImportRun:
    run = await db.get(DirectoryImportRun, run_id)
    if run is None or run.source is not ImportSource.IPEDS_COMPLETIONS:
        raise NotFoundError("This program import doesn't exist.")
    return run


async def _detail(db: AsyncSession, run: DirectoryImportRun) -> ProgramRunDetail:
    out = ProgramRunDetail.model_validate(
        {**ImportRunOut.model_validate(run).model_dump(), "report": run.counts or {}}
    )
    if not run.dry_run:
        for state, n in (
            await db.execute(
                select(UniversityProgram.publication_status, func.count())
                .where(UniversityProgram.import_run_id == run.id)
                .group_by(UniversityProgram.publication_status)
            )
        ).all():
            if state is PublicationStatus.DRAFT:
                out.drafts = n
            elif state is PublicationStatus.PUBLISHED:
                out.published = n
            else:
                out.withdrawn = n
    return out


@router.get(BASE, response_model=Page[ImportRunOut], summary="Academic program import runs")
async def list_program_imports(
    db: DbSession, admin: AdminUser, params: PageParamsDep
) -> Page[ImportRunOut]:
    base = select(DirectoryImportRun).where(
        DirectoryImportRun.source == ImportSource.IPEDS_COMPLETIONS
    )
    total = await db.scalar(select(func.count()).select_from(base.subquery())) or 0
    runs = (
        await db.scalars(
            base.order_by(DirectoryImportRun.started_at.desc(), DirectoryImportRun.id.desc())
            .limit(params.limit)
            .offset(params.offset)
        )
    ).all()
    return Page(
        items=[ImportRunOut.model_validate(r) for r in runs],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


@router.get(
    f"{BASE}/{{run_id:uuid}}", response_model=ProgramRunDetail, summary="A program import run"
)
async def get_program_import(
    run_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> ProgramRunDetail:
    return await _detail(db, await _run(db, run_id))


@router.post(
    f"{BASE}/dry-run",
    response_model=ProgramRunDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Preview a Completions release (writes only the dry-run record)",
    openapi_extra=_UPLOAD,
)
async def program_dry_run(
    request: Request, db: DbSession, admin: AdminUser, release: Release, file_name: FileName
) -> ProgramRunDetail:
    """Upload the official ``C<year>_A.zip`` with its release name (``C2023_A``)."""
    await _import_limit(admin)
    name = _safe_name(file_name)
    content = await _body(request, MAX_UPLOAD_BYTES)
    with tempfile.TemporaryDirectory(prefix="ipeds-c-") as folder:
        path = Path(folder) / name
        path.write_bytes(content)
        with _database_refusals():
            run = await ipeds_programs.dry_run(db, path, release=release, actor=admin)
    out = await _detail(db, run)
    await db.commit()
    return out


def _apply_work(dry_run_id: uuid.UUID, release: str, name: str, content: bytes) -> Any:
    async def work(db: AsyncSession, actor: User) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="ipeds-c-") as folder:
            path = Path(folder) / name
            path.write_bytes(content)
            run = await ipeds_programs.apply(
                db, path, release=release, actor=actor, dry_run_id=dry_run_id
            )
        return {"result_run_id": run.id, "applied": (run.counts or {}).get("applied", {})}

    return work


def _rollback_work(run_id: uuid.UUID) -> Any:
    async def work(db: AsyncSession, actor: User) -> dict[str, Any]:
        run = await db.get(DirectoryImportRun, run_id, with_for_update=True)
        assert run is not None
        return {"result_run_id": run.id, "counts": await ipeds_programs.rollback(db, run, actor)}

    return work


@router.post(
    f"{BASE}/{{run_id:uuid}}/apply",
    response_model=ImportJobOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Apply a reviewed program dry run in the background (same file; passkey check)",
    openapi_extra=_UPLOAD,
)
async def apply_program_import(
    run_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: StepUpAdmin,
    sessions: JobSessions,
    confirm: Annotated[str, Query(min_length=1, max_length=40)],
    file_name: FileName,
) -> ImportJobOut:
    """Inserts the programs as unpublished drafts. Refused if the file, the release or the
    database changed since the dry run, or if the release was already applied. Poll the job."""
    import hashlib

    await _import_limit(admin)
    reviewed = await _run(db, run_id)
    if reviewed.status is not ImportRunStatus.DRY_RUN:
        raise ConflictError("Apply needs the id of a dry run.", code="dry_run_required")
    _confirmed(reviewed.release, confirm)
    name = _safe_name(file_name)
    content = await _body(request, MAX_UPLOAD_BYTES)
    if hashlib.sha256(content).hexdigest() != reviewed.file_sha256:
        raise ConflictError(
            "This file isn't the one the dry run reviewed.", code="dry_run_mismatch"
        )
    with _database_refusals():
        job = await directory_jobs.create(db, kind="apply", run_id=reviewed.id, actor=admin)
    out = ImportJobOut.model_validate(job)
    await db.commit()
    directory_jobs.launch(
        job.id, admin.id, _apply_work(reviewed.id, reviewed.release, name, content), sessions
    )
    return out


@router.post(
    f"{BASE}/{{run_id:uuid}}/rollback",
    response_model=ImportJobOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Delete an unpublished program import's drafts in the background (passkey check)",
)
async def rollback_program_import(
    run_id: uuid.UUID, data: ConfirmBody, db: DbSession, admin: StepUpAdmin, sessions: JobSessions
) -> ImportJobOut:
    await _write_limit(admin)
    run = await _run(db, run_id)
    if run.status is not ImportRunStatus.APPLIED:
        raise ConflictError("Only an applied import can be rolled back.", code="import_not_applied")
    _confirmed(run.release, data.confirm)
    with _database_refusals():
        job = await directory_jobs.create(db, kind="rollback", run_id=run.id, actor=admin)
    out = ImportJobOut.model_validate(job)
    await db.commit()
    directory_jobs.launch(job.id, admin.id, _rollback_work(run.id), sessions)
    return out


@router.get(
    f"{BASE}/{{run_id:uuid}}/review",
    response_model=ProgramReviewOut,
    summary="The program import's validation sample and the reviewers' decisions",
)
async def get_program_review(
    run_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> ProgramReviewOut:
    run = await _run(db, run_id)
    decided = await ipeds_programs.decisions(db, run)
    items = []
    for entry in ipeds_programs.sample(run):
        record = decided.get(entry["unitid"])
        items.append(
            ProgramSampleOut(
                unitid=entry["unitid"],
                name=entry.get("name"),
                picked_as=entry.get("picked_as"),
                programs=int(entry.get("programs") or 0),
                undergraduate=int(entry.get("undergraduate") or 0),
                university_id=record.university_id if record else None,
                decision=record.decision if record else None,
                note=record.note if record else None,
                reviewer_id=record.reviewer_id if record else None,
                decided_at=record.decided_at if record else None,
            )
        )
    sampled = {i.unitid for i in items}
    relevant = [d for u, d in decided.items() if u in sampled]
    return ProgramReviewOut(
        total=len(items),
        decided=len(relevant),
        accepted=sum(1 for d in relevant if d.decision == "accept"),
        held=sum(1 for d in relevant if d.decision == "hold"),
        complete=bool(items) and len(relevant) == len(items),
        items=items,
    )


@router.put(
    f"{BASE}/{{run_id:uuid}}/review/{{unitid}}",
    response_model=ProgramSampleOut,
    summary="Record a decision about one sampled institution's programs (passkey check)",
)
async def decide_program_sample(
    run_id: uuid.UUID,
    unitid: Annotated[int, PathParam(ge=100000, le=999999)],
    data: DecisionBody,
    db: DbSession,
    admin: StepUpAdmin,
) -> ProgramSampleOut:
    await _write_limit(admin)
    run = await _run(db, run_id)
    with _database_refusals():
        record = await ipeds_programs.decide(
            db, run, admin, unitid=unitid, decision=data.decision, note=data.note
        )
    entry = next(e for e in ipeds_programs.sample(run) if e["unitid"] == unitid)
    out = ProgramSampleOut(
        unitid=unitid,
        name=entry.get("name"),
        picked_as=entry.get("picked_as"),
        programs=int(entry.get("programs") or 0),
        undergraduate=int(entry.get("undergraduate") or 0),
        university_id=record.university_id,
        decision=record.decision,
        note=record.note,
        reviewer_id=record.reviewer_id,
        decided_at=record.decided_at,
    )
    await db.commit()
    return out


@router.get(
    f"{BASE}/{{run_id:uuid}}/publication-preview",
    response_model=ProgramPreviewOut,
    summary="What publishing this program import would do now",
)
async def preview_program_publication(
    run_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> ProgramPreviewOut:
    return ProgramPreviewOut(**await ipeds_programs.publication_preview(db, await _run(db, run_id)))


@router.post(
    f"{BASE}/{{run_id:uuid}}/publish",
    response_model=ProgramCountsOut,
    summary="Publish a reviewed program import (passkey check)",
)
async def publish_program_import(
    run_id: uuid.UUID, data: PublishRunBody, db: DbSession, admin: StepUpAdmin
) -> ProgramCountsOut:
    """Publishes the drafts except held institutions, exactly as the preview with this token
    showed; withdraws the same institutions' programs from older releases."""
    await _write_limit(admin)
    run = await _run(db, run_id)
    _confirmed(run.release, data.confirm)
    with _database_refusals():
        counts = await ipeds_programs.publish(db, run, admin, preview_token=data.preview_token)
    await db.commit()
    return ProgramCountsOut(counts=counts)


@router.post(
    f"{BASE}/{{run_id:uuid}}/withdraw",
    response_model=ProgramCountsOut,
    summary="Withdraw a published program import (kept, no longer shown; passkey check)",
)
async def withdraw_program_import(
    run_id: uuid.UUID, data: ConfirmBody, db: DbSession, admin: StepUpAdmin
) -> ProgramCountsOut:
    await _write_limit(admin)
    run = await _run(db, run_id)
    _confirmed(run.release, data.confirm)
    with _database_refusals():
        counts = await ipeds_programs.withdraw(db, run, admin)
    await db.commit()
    return ProgramCountsOut(counts=counts)
