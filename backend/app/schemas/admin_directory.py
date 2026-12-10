"""Staff directory administration: IPEDS imports, institution review and publication (D5)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any

from pydantic import Field

from app.core.enums import (
    DataSource,
    ImportRunStatus,
    InstitutionControl,
    InstitutionGroupKind,
    InstitutionLevel,
    OperatingStatus,
    PublicationStatus,
)
from app.schemas.common import APIModel

Reason = Annotated[str, Field(min_length=3, max_length=1000)]
Confirmation = Annotated[str, Field(min_length=1, max_length=40)]


class ImportRunOut(APIModel):
    id: uuid.UUID
    release: str
    file_name: str
    file_sha256: str
    row_count: int
    dry_run: bool
    status: ImportRunStatus
    started_at: datetime
    started_by_id: uuid.UUID | None
    finished_at: datetime | None
    rolled_back_at: datetime | None


class ImportRunDetail(ImportRunOut):
    """The run's report: what a dry run found, or what an apply did."""

    report: dict[str, Any]
    institutions: int = 0
    published: int = 0
    held: int = 0
    validated: int = 0


class PublicationPreview(APIModel):
    """What publishing a run would do now. Publishing repeats ``preview_token``: if anything that
    decides the publication changed since, it's refused."""

    would_publish: int
    blocked: int
    held: int
    review_complete: bool
    preview_token: str


class ConfirmBody(APIModel):
    """Large or destructive steps repeat the release's name ("HD2024 (final)")."""

    confirm: Confirmation


class PublishRunBody(ConfirmBody):
    """And the token of the preview that was reviewed."""

    preview_token: Annotated[str, Field(min_length=64, max_length=64)]


class ImportJobOut(APIModel):
    """An apply or rollback running in the background: poll until it isn't ``running``."""

    id: uuid.UUID
    kind: str
    run_id: uuid.UUID
    result_run_id: uuid.UUID | None
    status: str
    requested_by_id: uuid.UUID | None
    started_at: datetime
    finished_at: datetime | None
    error_code: str | None
    error_message: str | None
    result: dict[str, Any]


class SampleDecisionOut(APIModel):
    """One sampled institution as the release reports it, and the reviewer's decision."""

    unitid: int
    name: str | None
    city: str | None
    state: str | None
    website: str | None
    sector: str | None
    aliases: str | None
    system: str | None
    picked_as: str | None
    decision: str | None
    note: str | None
    reviewer_id: uuid.UUID | None
    decided_at: datetime | None


class ReviewOut(APIModel):
    total: int
    decided: int
    accepted: int
    held: int
    complete: bool
    items: list[SampleDecisionOut]


class DecisionBody(APIModel):
    decision: Annotated[str, Field(pattern="^(accept|hold)$")]
    note: Annotated[str | None, Field(max_length=1000)] = None


class RollbackOut(APIModel):
    counts: dict[str, int]


class PublishRunOut(APIModel):
    published: int


class ValidateOut(APIModel):
    validated: int


class DirectoryGroupRef(APIModel):
    id: uuid.UUID
    name: str
    kind: InstitutionGroupKind
    suggested_kind: InstitutionGroupKind | None


class InstitutionHold(APIModel):
    reason: str
    at: datetime
    by_id: uuid.UUID | None


class DirectoryInstitutionOut(APIModel):
    """One institution as staff review it: provenance, publication and any hold."""

    id: uuid.UUID
    slug: str
    name: str
    city: str | None
    state: str | None
    website_url: str | None
    ipeds_unitid: int | None
    data_source: DataSource
    institution_level: InstitutionLevel | None
    control: InstitutionControl | None
    operating_status: OperatingStatus
    closed_on: date | None
    publication_status: PublicationStatus
    is_active: bool
    published_at: datetime | None
    source_release: str | None
    source_imported_at: datetime | None
    source_validated_at: datetime | None
    import_run_id: uuid.UUID | None
    aliases: str | None
    group: DirectoryGroupRef | None
    hold: InstitutionHold | None
    publication_blockers: list[str]


class ReasonBody(APIModel):
    reason: Reason


# --- Academic programs (IPEDS Completions) -----------------------------------------------------


class ProgramRunDetail(ImportRunOut):
    """A program import run, its report, and where its rows stand now."""

    report: dict[str, Any]
    drafts: int = 0
    published: int = 0
    withdrawn: int = 0


class ProgramSampleOut(APIModel):
    """One sampled institution's program list as the release reports it, and the decision."""

    unitid: int
    name: str | None
    picked_as: str | None
    programs: int
    undergraduate: int
    university_id: uuid.UUID | None = None
    decision: str | None = None
    note: str | None = None
    reviewer_id: uuid.UUID | None = None
    decided_at: datetime | None = None


class ProgramReviewOut(APIModel):
    total: int
    decided: int
    accepted: int
    held: int
    complete: bool
    items: list[ProgramSampleOut]


class ProgramPreviewOut(APIModel):
    would_publish: int
    institutions: int
    held_institutions: int
    review_complete: bool
    missing: list[int]
    preview_token: str


class ProgramCountsOut(APIModel):
    counts: dict[str, int]
