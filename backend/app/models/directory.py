"""Institution groups (systems and districts) and directory import history (D2).

* ``InstitutionGroup``: a multi-campus university system or a community-college district. It is
  never listed as an institution; universities point at it with ``group_id``, and a shared email
  domain is associated through it (``app.models.domains``).
* ``DirectoryImportRun`` / ``DirectoryImportChange``: every staff-run import of an official
  release, with the previous values of every row it changed, so a run can be reviewed and rolled
  back. The same file can be applied only once (partial unique index on the checksum). Change rows
  hold public directory data only, never personal data.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import (
    DataSource,
    ImportAction,
    ImportEntityType,
    ImportRunStatus,
    ImportSource,
    InstitutionGroupKind,
)
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_column


class InstitutionGroup(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "institution_groups"

    name: Mapped[str] = mapped_column(sa.String(200))
    kind: Mapped[InstitutionGroupKind] = mapped_column(
        enum_column(InstitutionGroupKind, "institution_group_kind")
    )
    ipeds_system_code: Mapped[str | None] = mapped_column(sa.String(10), unique=True)
    # What the source *suggests* (e.g. "district" in the name), for staff review only: it never
    # sets ``kind`` (D3-2).
    suggested_kind: Mapped[InstitutionGroupKind | None] = mapped_column(
        enum_column(InstitutionGroupKind, "institution_group_suggested_kind")
    )
    data_source: Mapped[DataSource] = mapped_column(
        enum_column(DataSource, "data_source"),
        default=DataSource.ADMIN,
        server_default=DataSource.ADMIN,
    )
    source_release: Mapped[str | None] = mapped_column(sa.String(40))
    import_run_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("directory_import_runs.id", ondelete="SET NULL")
    )


class DirectoryImportRun(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "directory_import_runs"
    __table_args__ = (
        sa.CheckConstraint("file_sha256 ~ '^[0-9a-f]{64}$'", name="file_sha256_hex"),
        sa.CheckConstraint("row_count >= 0", name="row_count_non_negative"),
        sa.CheckConstraint("dry_run = (status = 'dry_run')", name="dry_run_matches_status"),
        sa.CheckConstraint(
            "status = 'running' OR finished_at IS NOT NULL", name="finished_has_date"
        ),
        sa.CheckConstraint(
            "status <> 'rolled_back' OR rolled_back_at IS NOT NULL", name="rolled_back_has_date"
        ),
        # The same file is applied at most once (a rolled-back run frees it again).
        sa.Index(
            "uq_directory_import_runs_applied_file",
            "source",
            "file_sha256",
            unique=True,
            postgresql_where=sa.text("status = 'applied'"),
        ),
        sa.Index("ix_directory_import_runs_source_started", "source", "started_at"),
    )

    source: Mapped[ImportSource] = mapped_column(enum_column(ImportSource, "import_source"))
    release: Mapped[str] = mapped_column(sa.String(40))
    file_name: Mapped[str] = mapped_column(sa.String(200))
    file_sha256: Mapped[str] = mapped_column(sa.String(64))
    row_count: Mapped[int] = mapped_column(default=0, server_default="0")
    dry_run: Mapped[bool]
    status: Mapped[ImportRunStatus] = mapped_column(
        enum_column(ImportRunStatus, "import_run_status"),
        default=ImportRunStatus.RUNNING,
        server_default=ImportRunStatus.RUNNING,
    )
    started_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
    finished_at: Mapped[datetime | None]
    rolled_back_at: Mapped[datetime | None]
    rolled_back_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    counts: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=sa.text("'{}'"))
    error: Mapped[str | None] = mapped_column(sa.String(500))


class DirectoryImportChange(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One change an import made: enough to reverse it (``previous`` is NULL for inserts)."""

    __tablename__ = "directory_import_changes"
    __table_args__ = (
        sa.CheckConstraint(
            "(action = 'insert' OR action = 'discover') = (previous IS NULL)",
            name="previous_unless_new",
        ),
        sa.Index("ix_directory_import_changes_entity", "entity_type", "entity_id"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("directory_import_runs.id", ondelete="CASCADE"), index=True
    )
    entity_type: Mapped[ImportEntityType] = mapped_column(
        enum_column(ImportEntityType, "import_entity_type")
    )
    entity_id: Mapped[uuid.UUID]
    action: Mapped[ImportAction] = mapped_column(enum_column(ImportAction, "import_action"))
    # SQL NULL (not JSON null) for inserts: the CHECK depends on it.
    previous: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    current: Mapped[dict[str, Any]]
