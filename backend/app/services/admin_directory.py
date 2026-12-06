"""Staff views of the institution directory (D5): import runs and institutions under review.

Reads only. Every change goes through the importer (``app.services.ipeds``) or the publication
primitives (``app.services.directory_records``), which check the actor and are themselves checked
by the database (``universities_guard``, ``unibridge_directory_guard``).
"""

from __future__ import annotations

import uuid

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import ImportSource, OperatingStatus, PublicationStatus
from app.core.exceptions import NotFoundError
from app.models.directory import DirectoryImportRun, InstitutionGroup
from app.models.university import University
from app.schemas.admin_directory import (
    DirectoryGroupRef,
    DirectoryInstitutionOut,
    ImportRunDetail,
    ImportRunOut,
    InstitutionHold,
)
from app.schemas.common import Page
from app.services.directory_records import publication_blockers
from app.utilities.pagination import PageParams


async def get_run(db: AsyncSession, run_id: uuid.UUID) -> DirectoryImportRun:
    run = await db.get(DirectoryImportRun, run_id)
    if run is None or run.source is not ImportSource.IPEDS_HD:
        raise NotFoundError("This import doesn't exist.")
    return run


async def list_runs(db: AsyncSession, params: PageParams) -> Page[ImportRunOut]:
    base = select(DirectoryImportRun).where(DirectoryImportRun.source == ImportSource.IPEDS_HD)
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


async def run_detail(db: AsyncSession, run: DirectoryImportRun) -> ImportRunDetail:
    out = ImportRunDetail.model_validate(
        {**ImportRunOut.model_validate(run).model_dump(), "report": run.counts or {}}
    )
    if not run.dry_run:
        row = (
            await db.execute(
                select(
                    func.count(),
                    func.count().filter(
                        University.publication_status == PublicationStatus.PUBLISHED
                    ),
                    func.count().filter(University.publication_hold_reason.is_not(None)),
                    func.count().filter(University.source_validated_at.is_not(None)),
                ).where(University.import_run_id == run.id)
            )
        ).one()
        out.institutions, out.published, out.held, out.validated = (int(v or 0) for v in row)
    return out


def _institutions(
    *,
    run_id: uuid.UUID | None,
    status: PublicationStatus | None,
    held: bool | None,
    operating: OperatingStatus | None,
    q: str | None,
) -> Select[tuple[University]]:
    stmt = select(University)
    if run_id is not None:
        stmt = stmt.where(University.import_run_id == run_id)
    if status is not None:
        stmt = stmt.where(University.publication_status == status)
    if held is not None:
        hold = University.publication_hold_reason
        stmt = stmt.where(hold.is_not(None) if held else hold.is_(None))
    if operating is not None:
        stmt = stmt.where(University.operating_status == operating)
    if q:
        term = q.strip()
        like = f"%{term.replace('%', '').replace('_', '')}%"
        conditions = [University.name.ilike(like), University.aliases.ilike(like)]
        if term.isdigit():
            conditions.append(University.ipeds_unitid == int(term))
        stmt = stmt.where(or_(*conditions))
    return stmt


async def list_institutions(
    db: AsyncSession,
    params: PageParams,
    *,
    run_id: uuid.UUID | None = None,
    status: PublicationStatus | None = None,
    held: bool | None = None,
    operating: OperatingStatus | None = None,
    q: str | None = None,
) -> Page[DirectoryInstitutionOut]:
    stmt = _institutions(run_id=run_id, status=status, held=held, operating=operating, q=q)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = (
        await db.scalars(
            stmt.order_by(University.name, University.id).limit(params.limit).offset(params.offset)
        )
    ).all()
    groups = await _groups(db, {u.group_id for u in rows if u.group_id})
    return Page(
        items=[institution_out(u, groups.get(u.group_id)) for u in rows],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


async def get_institution(db: AsyncSession, university_id: uuid.UUID) -> University:
    university = await db.get(University, university_id)
    if university is None:
        raise NotFoundError("This institution doesn't exist.")
    return university


async def institution_detail(db: AsyncSession, university: University) -> DirectoryInstitutionOut:
    await db.refresh(university)
    groups = await _groups(db, {university.group_id} if university.group_id else set())
    return institution_out(university, groups.get(university.group_id))


async def _groups(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, InstitutionGroup]:
    if not ids:
        return {}
    found = await db.scalars(select(InstitutionGroup).where(InstitutionGroup.id.in_(ids)))
    return {g.id: g for g in found}


def institution_out(
    university: University, group: InstitutionGroup | None
) -> DirectoryInstitutionOut:
    hold = None
    if university.publication_hold_reason and university.publication_hold_at:
        hold = InstitutionHold(
            reason=university.publication_hold_reason,
            at=university.publication_hold_at,
            by_id=university.publication_hold_by_id,
        )
    blockers = (
        publication_blockers(university, deployed=get_settings().is_deployed)
        if university.publication_status is not PublicationStatus.PUBLISHED
        else []
    )
    return DirectoryInstitutionOut(
        id=university.id,
        slug=university.slug,
        name=university.name,
        city=university.city,
        state=university.state,
        website_url=university.website_url,
        ipeds_unitid=university.ipeds_unitid,
        data_source=university.data_source,
        institution_level=university.institution_level,
        control=university.control,
        operating_status=university.operating_status,
        closed_on=university.closed_on,
        publication_status=university.publication_status,
        is_active=university.is_active,
        published_at=university.published_at,
        source_release=university.source_release,
        source_imported_at=university.source_imported_at,
        source_validated_at=university.source_validated_at,
        import_run_id=university.import_run_id,
        aliases=university.aliases,
        group=(
            DirectoryGroupRef(
                id=group.id, name=group.name, kind=group.kind, suggested_kind=group.suggested_kind
            )
            if group
            else None
        ),
        hold=hold,
        publication_blockers=blockers,
    )
