"""University directory, majors and courses (accepted email domains: ``app.models.domains``).

Catalog rows referenced by user data use ON DELETE RESTRICT: universities are deactivated
(``is_active = false``), and duplicate majors/courses are *merged* (re-point references,
then delete), so no admin action can silently erase students' affiliations or histories.

Provenance (D2): ``ipeds_unitid`` is the stable federal identifier (unique, never reassigned),
``publication_status`` is the record's approval state and ``source_release`` /
``source_validated_at`` / ``import_run_id`` say where it came from. ``is_active`` stays the flag
every read path uses, kept consistent by a CHECK (only a published record can be active); it is
scheduled for removal once all reads use ``publication_status`` (after the D7 rehearsal).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import (
    ContentStatus,
    DataSource,
    InstitutionControl,
    InstitutionLevel,
    OfficialIndicator,
    OperatingStatus,
    PublicationStatus,
)
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_column


def trigram_index(name: str, column: str) -> sa.Index:
    """GIN trigram index for typeahead (``ILIKE '%q%'``); requires the pg_trgm extension."""
    return sa.Index(name, column, postgresql_using="gin", postgresql_ops={column: "gin_trgm_ops"})


class University(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "universities"
    __table_args__ = (
        sa.Index("ix_universities_search_vector", "search_vector", postgresql_using="gin"),
        sa.Index("ix_universities_country_state", "country", "state"),
        trigram_index("ix_universities_name_trgm", "name"),
        trigram_index("ix_universities_short_name_trgm", "short_name"),
        sa.CheckConstraint(
            "ipeds_unitid IS NULL OR ipeds_unitid > 0", name="ipeds_unitid_positive"
        ),
        sa.CheckConstraint("opeid IS NULL OR opeid ~ '^[0-9]{6,8}$'", name="opeid_format"),
        sa.CheckConstraint(
            "operating_status <> 'closed' OR closed_on IS NOT NULL", name="closed_has_date"
        ),
        sa.CheckConstraint(
            "operating_status <> 'merged' OR merged_into_id IS NOT NULL",
            name="merged_has_successor",
        ),
        sa.CheckConstraint(
            "merged_into_id IS NULL OR merged_into_id <> id", name="not_merged_into_self"
        ),
        # Only a published record can be visible.
        sa.CheckConstraint(
            "NOT is_active OR publication_status = 'published'", name="active_is_published"
        ),
        sa.CheckConstraint(
            "publication_status <> 'published' OR published_at IS NOT NULL",
            name="published_has_date",
        ),
        # An official (imported) record is published only once its source was validated.
        sa.CheckConstraint(
            "(hbcu_indicator IS NULL AND tribal_indicator IS NULL) "
            "OR designations_source_year IS NOT NULL",
            name="designations_have_year",
        ),
        sa.Index(
            "ix_universities_published_level_control",
            "institution_level",
            "control",
            postgresql_where=sa.text("publication_status = 'published'"),
        ),
        sa.CheckConstraint(
            "data_source <> 'official' OR publication_status <> 'published' "
            "OR (source_release IS NOT NULL AND source_validated_at IS NOT NULL)",
            name="official_published_is_validated",
        ),
        # A record a reviewer placed on hold is never published or visible until the hold is
        # released (D5 review: a disputed status, website or identity).
        sa.CheckConstraint(
            "publication_hold_reason IS NULL OR (publication_status <> 'published' "
            "AND NOT is_active)",
            name="held_is_unpublished",
        ),
        sa.CheckConstraint(
            "(publication_hold_reason IS NULL) = (publication_hold_at IS NULL)",
            name="hold_has_date",
        ),
    )

    slug: Mapped[str] = mapped_column(sa.String(80), unique=True)
    name: Mapped[str] = mapped_column(sa.String(200))
    short_name: Mapped[str | None] = mapped_column(sa.String(40))
    city: Mapped[str | None] = mapped_column(sa.String(100))
    state: Mapped[str | None] = mapped_column(sa.String(100))
    country: Mapped[str] = mapped_column(sa.String(2), default="US", server_default="US")
    website_url: Mapped[str | None] = mapped_column(sa.String(300))
    overview: Mapped[str | None] = mapped_column(sa.Text)
    logo_url: Mapped[str | None] = mapped_column(sa.String(300))
    data_source: Mapped[DataSource] = mapped_column(
        enum_column(DataSource, "data_source"),
        default=DataSource.ADMIN,
        server_default=DataSource.ADMIN,
    )
    source_url: Mapped[str | None] = mapped_column(sa.String(300))
    # User-suggested universities start inactive (data_source=user_submitted) until an admin
    # reviews them; the suggester can still attach a membership to the pending row.
    is_active: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # --- Provenance and publication (D2) -----------------------------------------------------
    ipeds_unitid: Mapped[int | None] = mapped_column(unique=True)
    opeid: Mapped[str | None] = mapped_column(sa.String(8))
    institution_level: Mapped[InstitutionLevel | None] = mapped_column(
        enum_column(InstitutionLevel, "institution_level")
    )
    control: Mapped[InstitutionControl | None] = mapped_column(
        enum_column(InstitutionControl, "institution_control")
    )
    is_degree_granting: Mapped[bool | None]
    aliases: Mapped[str | None] = mapped_column(sa.Text)
    # Earlier official names (a rename keeps the slug and URL; old names stay searchable).
    former_names: Mapped[str | None] = mapped_column(sa.Text)
    hbcu_indicator: Mapped[OfficialIndicator | None] = mapped_column(
        enum_column(OfficialIndicator, "hbcu_indicator")
    )
    tribal_indicator: Mapped[OfficialIndicator | None] = mapped_column(
        enum_column(OfficialIndicator, "tribal_indicator")
    )
    designations_source_year: Mapped[int | None] = mapped_column(sa.SmallInteger)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("institution_groups.id", ondelete="SET NULL"), index=True
    )
    operating_status: Mapped[OperatingStatus] = mapped_column(
        enum_column(OperatingStatus, "operating_status"),
        default=OperatingStatus.OPEN,
        server_default=OperatingStatus.OPEN,
    )
    closed_on: Mapped[date | None]
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="SET NULL")
    )
    publication_status: Mapped[PublicationStatus] = mapped_column(
        enum_column(PublicationStatus, "publication_status"),
        default=PublicationStatus.DRAFT,
        server_default=PublicationStatus.DRAFT,
    )
    published_at: Mapped[datetime | None]
    source_validated_at: Mapped[datetime | None]
    source_validated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    source_release: Mapped[str | None] = mapped_column(sa.String(40))
    # Publication hold (D5): why a reviewer stopped this record from being published.
    publication_hold_reason: Mapped[str | None] = mapped_column(sa.String(1000))
    publication_hold_at: Mapped[datetime | None]
    publication_hold_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    source_imported_at: Mapped[datetime | None]
    import_run_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("directory_import_runs.id", ondelete="SET NULL")
    )
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        sa.Computed(
            "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(short_name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(aliases, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(former_names, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(city, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(state, '')), 'B')",
            persisted=True,
        ),
    )


class Major(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Global list of majors so the same field of study matches across universities."""

    __tablename__ = "majors"
    __table_args__ = (trigram_index("ix_majors_name_trgm", "name"),)

    slug: Mapped[str] = mapped_column(sa.String(120), unique=True)
    name: Mapped[str] = mapped_column(sa.String(120), unique=True)
    field: Mapped[str | None] = mapped_column(sa.String(80))


class UniversityMajor(CreatedAtMixin, Base):
    __tablename__ = "university_majors"

    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="CASCADE"), primary_key=True
    )
    major_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("majors.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    data_source: Mapped[DataSource] = mapped_column(
        enum_column(DataSource, "data_source"),
        default=DataSource.ADMIN,
        server_default=DataSource.ADMIN,
    )

    major: Mapped[Major] = relationship(lazy="raise")


class Course(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "courses"
    __table_args__ = (
        sa.UniqueConstraint("university_id", "subject", "number"),
        sa.CheckConstraint("subject = upper(subject)", name="subject_upper"),
        sa.Index("ix_courses_university_code", "university_id", "code_compact"),
        trigram_index("ix_courses_title_trgm", "title"),
    )

    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="RESTRICT"), index=True
    )
    subject: Mapped[str] = mapped_column(sa.String(12))  # e.g. "CS" (upper-case, trimmed)
    number: Mapped[str] = mapped_column(sa.String(12))  # e.g. "3345" (trimmed)
    title: Mapped[str] = mapped_column(sa.String(200))
    # "CS3345": what code searches match against ("cs 3345", "CS3345" → "CS3345").
    code_compact: Mapped[str | None] = mapped_column(
        sa.String(24), sa.Computed("subject || number", persisted=True)
    )
    data_source: Mapped[DataSource] = mapped_column(
        enum_column(DataSource, "data_source"),
        default=DataSource.ADMIN,
        server_default=DataSource.ADMIN,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # visible | hidden. User-submitted courses start hidden from everyone but their creator
    # until a moderator approves them (status → visible, data_source stays user_submitted).
    status: Mapped[ContentStatus] = mapped_column(
        enum_column(ContentStatus, "content_status"),
        default=ContentStatus.VISIBLE,
        server_default=ContentStatus.VISIBLE,
    )

    university: Mapped[University] = relationship(lazy="raise")

    @property
    def code(self) -> str:
        return f"{self.subject} {self.number}"


# IPEDS award levels (Completions survey, AWLEVEL, 2020-21 onwards): code → (label, undergraduate).
AWARD_LEVELS: dict[int, tuple[str, bool]] = {
    20: ("Certificate (less than 12 weeks)", True),
    21: ("Certificate (12 weeks to 1 year)", True),
    2: ("Certificate (1 to 2 years)", True),
    3: ("Associate's degree", True),
    4: ("Certificate (2 to 4 years)", True),
    5: ("Bachelor's degree", True),
    6: ("Postbaccalaureate certificate", False),
    7: ("Master's degree", False),
    8: ("Post-master's certificate", False),
    17: ("Doctor's degree (research/scholarship)", False),
    18: ("Doctor's degree (professional practice)", False),
    19: ("Doctor's degree (other)", False),
}


class UniversityProgram(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An academic program an institution reported to IPEDS Completions for one award year.

    One row per institution, 6-digit CIP code, award level and release. It records that awards
    were reported (possibly zero), **not** that the program is open to applicants today. Rows
    arrive as drafts from an import run and are published only after staff review (the
    ``university_programs_guard`` triggers); a newer release supersedes (withdraws) older rows
    instead of overwriting them, so every published fact keeps its source year.
    """

    __tablename__ = "university_programs"
    __table_args__ = (
        sa.UniqueConstraint(
            "university_id",
            "cip_code",
            "award_level",
            "source_release",
            name="uq_university_programs_release_row",
        ),
        sa.CheckConstraint(r"cip_code ~ '^[0-9]{2}\.[0-9]{4}$'", name="cip_code_format"),
        sa.CheckConstraint(
            f"award_level IN ({', '.join(str(code) for code in sorted(AWARD_LEVELS))})",
            name="award_level_known",
        ),
        sa.CheckConstraint(
            "first_major_completions >= 0 AND second_major_completions >= 0",
            name="completions_not_negative",
        ),
        sa.CheckConstraint(
            "publication_status <> 'published' OR published_at IS NOT NULL",
            name="published_has_date",
        ),
        sa.Index(
            "ix_university_programs_published",
            "university_id",
            "award_level",
            postgresql_where=sa.text("publication_status = 'published'"),
        ),
        sa.Index("ix_university_programs_import_run_id", "import_run_id"),
    )

    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="CASCADE"), index=True
    )
    cip_code: Mapped[str] = mapped_column(sa.String(7))  # CIP 2020, e.g. "11.0701"
    cip_title: Mapped[str] = mapped_column(sa.String(200))
    award_level: Mapped[int] = mapped_column(sa.SmallInteger)  # IPEDS AWLEVEL
    first_major_completions: Mapped[int] = mapped_column(default=0, server_default="0")
    second_major_completions: Mapped[int] = mapped_column(default=0, server_default="0")
    source_release: Mapped[str] = mapped_column(sa.String(40))  # "C2023_A (final)"
    award_year: Mapped[str] = mapped_column(sa.String(9))  # "2022-23"
    import_run_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("directory_import_runs.id", ondelete="RESTRICT")
    )
    publication_status: Mapped[PublicationStatus] = mapped_column(
        enum_column(PublicationStatus, "publication_status"),
        default=PublicationStatus.DRAFT,
        server_default=PublicationStatus.DRAFT,
    )
    published_at: Mapped[datetime | None]

    @property
    def award_label(self) -> str:
        return AWARD_LEVELS[self.award_level][0]

    @property
    def undergraduate(self) -> bool:
        return AWARD_LEVELS[self.award_level][1]
