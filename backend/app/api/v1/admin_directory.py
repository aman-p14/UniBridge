"""Staff directory administration (D5): IPEDS imports, institution review and publication.

Served by the staff service only (passkey-opened staff sessions). Three layers check every step:
the dependency (``AdminUser``; ``StepUpAdmin``: a passkey check within the last five minutes), the
service function (administrator, the run's state, the release named in the confirmation) and the
database (``universities_guard`` and ``unibridge_directory_guard`` read the actor and the step-up
from the staff session itself, never from a request value).

The importer is the D3 one (``app.services.ipeds``): a dry run is the default and writes only
its own record; apply needs that dry run, the same file and the release's name, and runs (like a
rollback) as a background job (``app.services.directory_jobs``). Validation needs a recorded
reviewer decision for every sampled institution (``app.services.directory_review``). Nothing
approves an email domain or classifies a group.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi import Path as PathParam
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AdminUser, DbSession, StepUpAdmin
from app.core import rate_limit
from app.core.db_errors import sqlstate
from app.core.enums import ImportRunStatus, OperatingStatus, PublicationStatus
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError
from app.db.session import get_sessionmaker
from app.models.directory import DirectoryImportRun
from app.models.user import User
from app.schemas.admin_directory import (
    ConfirmBody,
    DecisionBody,
    DirectoryInstitutionOut,
    ImportJobOut,
    ImportRunDetail,
    ImportRunOut,
    PublicationPreview,
    PublishRunBody,
    PublishRunOut,
    ReasonBody,
    ReviewOut,
    SampleDecisionOut,
    ValidateOut,
)
from app.schemas.common import Page
from app.services import admin_directory as views
from app.services import directory_jobs, directory_records, directory_review, ipeds
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["admin: directory"])

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # HD<year>.zip is about 1 MB, its CSV about 5 MB
_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_UPLOAD = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}
Release = Annotated[str, Query(min_length=1, max_length=40, description='e.g. "HD2024 (final)"')]
FileName = Annotated[str, Query(min_length=1, max_length=100, description='e.g. "HD2024.zip"')]


async def _import_limit(user: User) -> None:
    await rate_limit.check("staff_directory_import", user.id)


async def _write_limit(user: User) -> None:
    await rate_limit.check("staff_directory_write", user.id)


async def _body(request: Request, limit: int) -> bytes:
    """The raw request body, refused past ``limit`` bytes (counted as it arrives)."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise BadRequestError(f"The file is larger than {limit // 2**20} MB.", code="too_large")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise BadRequestError(f"The file is larger than {limit // 2**20} MB.", code="too_large")
        chunks.append(chunk)
    content = b"".join(chunks)
    if not content:
        raise BadRequestError("Choose a file to upload.", code="file_required")
    return content


def _safe_name(file_name: str) -> str:
    name = Path(file_name).name
    if not _FILE_NAME.fullmatch(name):
        raise BadRequestError("Use the file's own name, like HD2024.zip.", code="bad_file_name")
    return name


@contextmanager
def _database_refusals() -> Iterator[None]:
    """The database guards refuse what the staff session doesn't allow (an administrator, a fresh
    step-up): a 403, never a server error."""
    try:
        yield
    except DBAPIError as exc:
        if sqlstate(exc) != "42501":  # type: ignore[arg-type]
            raise
        raise ForbiddenError(
            "The database refused this change for your staff session. Confirm with your passkey "
            "and try again.",
            code="database_refused",
        ) from None


def _confirmed(run_release: str, confirm: str) -> None:
    if confirm.strip() != run_release:
        raise BadRequestError(
            f'Type the release name exactly ("{run_release}") to confirm.',
            code="confirmation_mismatch",
        )


def job_sessions() -> directory_jobs.SessionFactory:
    """Where background jobs open their own transactions (overridden in tests)."""
    return get_sessionmaker()


JobSessions = Annotated[directory_jobs.SessionFactory, Depends(job_sessions)]


# --- Import runs -----------------------------------------------------------------------------


@router.get(
    "/admin/directory/imports",
    response_model=Page[ImportRunOut],
    summary="IPEDS import runs (dry runs and applied imports)",
)
async def list_imports(
    db: DbSession, admin: AdminUser, params: PageParamsDep
) -> Page[ImportRunOut]:
    return await views.list_runs(db, params)


@router.get(
    "/admin/directory/imports/{run_id:uuid}",
    response_model=ImportRunDetail,
    summary="An import run and its report",
)
async def get_import(run_id: uuid.UUID, db: DbSession, admin: AdminUser) -> ImportRunDetail:
    return await views.run_detail(db, await views.get_run(db, run_id))


@router.post(
    "/admin/directory/imports/dry-run",
    response_model=ImportRunDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Preview an IPEDS release (writes only the dry-run record)",
    openapi_extra=_UPLOAD,
)
async def dry_run_import(
    request: Request, db: DbSession, admin: AdminUser, release: Release, file_name: FileName
) -> ImportRunDetail:
    """The body is the official file itself (``HD<year>.zip`` or ``hd<year>.csv``). Nothing in
    the directory changes: review the report, then apply with the same file."""
    await _import_limit(admin)
    name = _safe_name(file_name)
    content = await _body(request, MAX_UPLOAD_BYTES)
    with tempfile.TemporaryDirectory(prefix="ipeds-") as folder:
        path = Path(folder) / name
        path.write_bytes(content)
        with _database_refusals():
            run = await ipeds.dry_run(db, path, release=release, actor=admin)
    detail = await views.run_detail(db, run)
    await db.commit()
    return detail


def _apply_work(dry_run_id: uuid.UUID, release: str, name: str, content: bytes) -> Any:
    async def work(db: AsyncSession, actor: User) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="ipeds-") as folder:
            path = Path(folder) / name
            path.write_bytes(content)
            run = await ipeds.apply(db, path, release=release, actor=actor, dry_run_id=dry_run_id)
        return {"result_run_id": run.id, "applied": (run.counts or {}).get("applied", {})}

    return work


def _rollback_work(run_id: uuid.UUID) -> Any:
    async def work(db: AsyncSession, actor: User) -> dict[str, Any]:
        run = await db.get(DirectoryImportRun, run_id, with_for_update=True)
        assert run is not None
        counts = await ipeds.rollback(db, run, actor)
        return {"result_run_id": run.id, "counts": counts}

    return work


@router.post(
    "/admin/directory/imports/{run_id:uuid}/apply",
    response_model=ImportJobOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Apply a reviewed dry run in the background (same file; fresh passkey check)",
    openapi_extra=_UPLOAD,
)
async def apply_import(
    run_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: StepUpAdmin,
    sessions: JobSessions,
    confirm: Annotated[str, Query(min_length=1, max_length=40)],
    file_name: FileName,
) -> ImportJobOut:
    """Starts a job that applies exactly what the dry run reported: refused if the file, the
    release or the database changed since. New institutions arrive as unpublished drafts; email
    domains as unreviewed candidates. The same file is applied once. Poll the job."""
    await _import_limit(admin)
    reviewed = await views.get_run(db, run_id)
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
    "/admin/directory/imports/{run_id:uuid}/rollback",
    response_model=ImportJobOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Roll back an applied import in the background (fresh passkey check)",
)
async def rollback_import(
    run_id: uuid.UUID, data: ConfirmBody, db: DbSession, admin: StepUpAdmin, sessions: JobSessions
) -> ImportJobOut:
    """Refused if anything the import changed was changed since. Never deletes an institution
    (they're withdrawn) or anything someone reviewed. Poll the job."""
    await _write_limit(admin)
    run = await views.get_run(db, run_id)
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
    "/admin/directory/jobs/{job_id:uuid}",
    response_model=ImportJobOut,
    summary="An apply or rollback job",
)
async def get_job(job_id: uuid.UUID, db: DbSession, admin: AdminUser) -> ImportJobOut:
    with _database_refusals():
        job = await directory_jobs.get(db, job_id)
    out = ImportJobOut.model_validate(job)
    await db.commit()  # an interrupted job is recorded as such
    return out


# --- Review and validation -------------------------------------------------------------------


@router.get(
    "/admin/directory/imports/{run_id:uuid}/review",
    response_model=ReviewOut,
    summary="The import's validation sample and the reviewers' decisions",
)
async def get_review(run_id: uuid.UUID, db: DbSession, admin: AdminUser) -> ReviewOut:
    run = await views.get_run(db, run_id)
    review = await directory_review.state(db, run)
    items = [
        SampleDecisionOut(**directory_review.decision_out(e, review.decisions.get(e["unitid"])))
        for e in review.expected
    ]
    decided = [d for d in review.decisions.values()]
    return ReviewOut(
        total=len(review.expected),
        decided=len(decided),
        accepted=sum(1 for d in decided if d.decision == "accept"),
        held=sum(1 for d in decided if d.decision == "hold"),
        complete=review.complete,
        items=items,
    )


@router.put(
    "/admin/directory/imports/{run_id:uuid}/review/{unitid}",
    response_model=SampleDecisionOut,
    summary="Record a reviewer decision about one sampled institution (fresh passkey check)",
)
async def decide_sample(
    run_id: uuid.UUID,
    unitid: Annotated[int, PathParam(ge=100000, le=999999)],
    data: DecisionBody,
    db: DbSession,
    admin: StepUpAdmin,
) -> SampleDecisionOut:
    """``accept``: checked against an authoritative source. ``hold``: unresolved; the institution
    is placed on hold (a note is required). Recorded in the authenticated administrator's name."""
    await _write_limit(admin)
    run = await views.get_run(db, run_id)
    with _database_refusals():
        record = await directory_review.decide(
            db, run, admin, unitid=unitid, decision=data.decision, note=data.note
        )
    entry = next(e for e in directory_review.sample(run) if e["unitid"] == unitid)
    out = SampleDecisionOut(**directory_review.decision_out(entry, record))
    await db.commit()
    return out


@router.post(
    "/admin/directory/imports/{run_id:uuid}/validate",
    response_model=ValidateOut,
    summary="Validate the release once every sampled institution is decided (passkey check)",
)
async def validate_import(
    run_id: uuid.UUID, data: ConfirmBody, db: DbSession, admin: StepUpAdmin
) -> ValidateOut:
    """Refused until every sampled institution has a reviewer decision and every one decided as
    held is still on hold. This publishes nothing."""
    await _write_limit(admin)
    run = await views.get_run(db, run_id)
    _confirmed(run.release, data.confirm)
    with _database_refusals():
        count = await ipeds.validate(db, run, admin)
    await db.commit()
    return ValidateOut(validated=count)


@router.get(
    "/admin/directory/imports/{run_id:uuid}/publication-preview",
    response_model=PublicationPreview,
    summary="What publishing this import would do now",
)
async def preview_publication(
    run_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> PublicationPreview:
    run = await views.get_run(db, run_id)
    return PublicationPreview(**await ipeds.publication_preview(db, run))


@router.post(
    "/admin/directory/imports/{run_id:uuid}/publish",
    response_model=PublishRunOut,
    summary="Publish an import's validated drafts (needs a fresh passkey check)",
)
async def publish_import(
    run_id: uuid.UUID, data: PublishRunBody, db: DbSession, admin: StepUpAdmin
) -> PublishRunOut:
    """Publishes the open, validated drafts nobody held or withdrew, exactly as the preview with
    this token showed them; refused if anything that decides the publication changed since."""
    await _write_limit(admin)
    run = await views.get_run(db, run_id)
    _confirmed(run.release, data.confirm)
    with _database_refusals():
        published = await ipeds.publish(db, run, admin, preview_token=data.preview_token)
    await db.commit()
    return PublishRunOut(published=published)


# --- Institutions ------------------------------------------------------------------------------


@router.get(
    "/admin/directory/institutions",
    response_model=Page[DirectoryInstitutionOut],
    summary="Institutions under review, with provenance, publication and holds",
)
async def list_directory_institutions(
    db: DbSession,
    admin: AdminUser,
    params: PageParamsDep,
    run_id: uuid.UUID | None = None,
    publication_status: PublicationStatus | None = None,
    held: bool | None = None,
    operating_status: OperatingStatus | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[DirectoryInstitutionOut]:
    """``q`` matches a name or alias, or a UNITID exactly."""
    return await views.list_institutions(
        db,
        params,
        run_id=run_id,
        status=publication_status,
        held=held,
        operating=operating_status,
        q=q,
    )


@router.get(
    "/admin/directory/institutions/{university_id:uuid}",
    response_model=DirectoryInstitutionOut,
    summary="An institution under review",
)
async def get_directory_institution(
    university_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> DirectoryInstitutionOut:
    return await views.institution_detail(db, await views.get_institution(db, university_id))


@router.post(
    "/admin/directory/institutions/{university_id:uuid}/publish",
    response_model=DirectoryInstitutionOut,
    summary="Publish an institution (needs a fresh passkey check)",
)
async def publish_institution(
    university_id: uuid.UUID, db: DbSession, admin: StepUpAdmin
) -> DirectoryInstitutionOut:
    await _write_limit(admin)
    university = await views.get_institution(db, university_id)
    with _database_refusals():
        await directory_records.publish_university(db, university, admin)
    out = await views.institution_detail(db, university)
    await db.commit()
    return out


@router.post(
    "/admin/directory/institutions/{university_id:uuid}/withdraw",
    response_model=DirectoryInstitutionOut,
    summary="Unpublish an institution (needs a fresh passkey check)",
)
async def withdraw_institution(
    university_id: uuid.UUID, data: ReasonBody, db: DbSession, admin: StepUpAdmin
) -> DirectoryInstitutionOut:
    """Hidden from the directory; memberships, saves and history stay attached."""
    await _write_limit(admin)
    university = await views.get_institution(db, university_id)
    with _database_refusals():
        await directory_records.withdraw_university(db, university, admin, reason=data.reason)
    out = await views.institution_detail(db, university)
    await db.commit()
    return out


@router.post(
    "/admin/directory/institutions/{university_id:uuid}/hold",
    response_model=DirectoryInstitutionOut,
    summary="Place an unpublished institution on hold (needs a fresh passkey check)",
)
async def hold_institution(
    university_id: uuid.UUID, data: ReasonBody, db: DbSession, admin: StepUpAdmin
) -> DirectoryInstitutionOut:
    """Nothing publishes a held institution, one at a time or with its import."""
    await _write_limit(admin)
    university = await views.get_institution(db, university_id)
    with _database_refusals():
        await directory_records.hold_university(db, university, admin, reason=data.reason)
    out = await views.institution_detail(db, university)
    await db.commit()
    return out


@router.post(
    "/admin/directory/institutions/{university_id:uuid}/release-hold",
    response_model=DirectoryInstitutionOut,
    summary="Release a hold (needs a fresh passkey check; publishes nothing)",
)
async def release_institution_hold(
    university_id: uuid.UUID, data: ReasonBody, db: DbSession, admin: StepUpAdmin
) -> DirectoryInstitutionOut:
    await _write_limit(admin)
    university = await views.get_institution(db, university_id)
    with _database_refusals():
        await directory_records.release_hold(db, university, admin, reason=data.reason)
    out = await views.institution_detail(db, university)
    await db.commit()
    return out
