"""Student profile, interests, skills and course experience."""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import (
    AcademicYear,
    ConnectionGoal,
    ContentStatus,
    CourseStatus,
    MentorshipPreference,
)
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_array_check, enum_column
from app.models.university import Course, trigram_index
from app.models.user import User


class StudentProfile(TimestampMixin, Base):
    """Public-facing profile (1:1 with users). Visibility is governed by user_preferences."""

    __tablename__ = "student_profiles"
    __table_args__ = (
        sa.Index("ix_student_profiles_search_vector", "search_vector", postgresql_using="gin"),
        sa.Index(
            "ix_student_profiles_connection_goals", "connection_goals", postgresql_using="gin"
        ),
        trigram_index("ix_student_profiles_display_name_trgm", "display_name"),
        enum_array_check("connection_goals", ConnectionGoal),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    display_name: Mapped[str] = mapped_column(sa.String(60))
    headline: Mapped[str | None] = mapped_column(sa.String(120))
    bio: Mapped[str | None] = mapped_column(sa.String(1000))
    pronouns: Mapped[str | None] = mapped_column(sa.String(30))
    academic_year: Mapped[AcademicYear | None] = mapped_column(
        enum_column(AcademicYear, "academic_year")
    )
    # Graduation years live on memberships (they are university-specific).
    # Voluntary; shown on the profile only when set. Never used in matching (inference risk).
    is_international: Mapped[bool | None]
    mentorship: Mapped[MentorshipPreference] = mapped_column(
        enum_column(MentorshipPreference, "mentorship_preference"),
        default=MentorshipPreference.NONE,
        server_default=MentorshipPreference.NONE,
    )
    available_to_help: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    availability_note: Mapped[str | None] = mapped_column(sa.String(200))
    connection_goals: Mapped[list[str]] = mapped_column(
        ARRAY(sa.String(40)), default=list, server_default=sa.text("'{}'")
    )
    # JSONB (not text[]) so it can feed the generated tsvector: jsonb_to_tsvector is IMMUTABLE.
    clubs: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=sa.text("'[]'::jsonb")
    )
    career_goals: Mapped[str | None] = mapped_column(sa.String(500))
    projects: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=sa.text("'[]'::jsonb")
    )
    # visible | hidden (moderator-hidden profiles disappear from discovery and profile views)
    status: Mapped[ContentStatus] = mapped_column(
        enum_column(ContentStatus, "content_status"),
        default=ContentStatus.VISIBLE,
        server_default=ContentStatus.VISIBLE,
    )
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        sa.Computed(
            "setweight(to_tsvector('simple', coalesce(display_name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(headline, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(bio, '')), 'C') || "
            "setweight(to_tsvector('english', coalesce(career_goals, '')), 'C') || "
            "setweight(jsonb_to_tsvector('english', clubs, '[\"string\"]'), 'B') || "
            "setweight(jsonb_to_tsvector('english', projects, '[\"string\"]'), 'C')",
            persisted=True,
        ),
    )

    user: Mapped[User] = relationship(back_populates="profile", lazy="raise")


class Interest(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "interests"

    slug: Mapped[str] = mapped_column(sa.String(60), unique=True)
    name: Mapped[str] = mapped_column(sa.String(60))
    category: Mapped[str] = mapped_column(sa.String(40))


class UserInterest(CreatedAtMixin, Base):
    __tablename__ = "user_interests"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    interest_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("interests.id", ondelete="CASCADE"), primary_key=True, index=True
    )

    interest: Mapped[Interest] = relationship(lazy="raise")


class UserIntendedMajor(CreatedAtMixin, Base):
    """Majors a user intends to study, independent of any specific university (e.g. someone
    still exploring schools). Membership-level majors take precedence for a given university."""

    __tablename__ = "user_intended_majors"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    major_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("majors.id", ondelete="RESTRICT"), primary_key=True, index=True
    )


class Skill(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Curated skills plus user-added ones. Non-curated skills are only suggested to others once
    curated by a moderator or used by several members (they can otherwise identify a person)."""

    __tablename__ = "skills"
    __table_args__ = (trigram_index("ix_skills_name_trgm", "name"),)

    slug: Mapped[str] = mapped_column(sa.String(60), unique=True)
    name: Mapped[str] = mapped_column(sa.String(60))
    is_curated: Mapped[bool] = mapped_column(default=False, server_default=sa.false())


class UserSkill(CreatedAtMixin, Base):
    __tablename__ = "user_skills"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True, index=True
    )

    skill: Mapped[Skill] = relationship(lazy="raise")


class UserCourse(CreatedAtMixin, Base):
    __tablename__ = "user_courses"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    status: Mapped[CourseStatus] = mapped_column(enum_column(CourseStatus, "course_status"))
    term: Mapped[str | None] = mapped_column(sa.String(20))  # never shown to other members

    course: Mapped[Course] = relationship(lazy="raise")
