"""University directory, accepted email domains, majors and courses.

Catalog rows referenced by user data use ON DELETE RESTRICT: universities are deactivated
(``is_active = false``), and duplicate majors/courses are *merged* (re-point references,
then delete), so no admin action can silently erase students' affiliations or histories.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import ContentStatus, DataSource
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
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        sa.Computed(
            "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(short_name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(city, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(state, '')), 'B')",
            persisted=True,
        ),
    )


class UniversityEmailDomain(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Email domains accepted as proof of affiliation (not all universities use .edu).

    Matching rule: ``host == domain or (allow_subdomains and host.endswith("." + domain))`` on
    the IDNA/ASCII, lower-cased domain. Subdomains are opt-in per row (e.g. add
    ``mavs.uta.edu`` explicitly) because universities don't always reserve them for students.
    """

    __tablename__ = "university_email_domains"

    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="CASCADE"), index=True
    )
    domain: Mapped[str] = mapped_column(sa.String(253), unique=True)  # lower-case, no '@'
    allow_subdomains: Mapped[bool] = mapped_column(default=False, server_default=sa.false())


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
