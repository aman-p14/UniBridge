"""Public questions and answers.

Answer counts and helpful-vote totals are computed per page with one aggregate each (no
denormalized counter to drift under concurrent writes, soft deletes and moderation). List
queries always filter ``status = 'visible' AND deleted_at IS NULL``; the partial indexes below
match that predicate.

Database guarantees (migration 0005): at most one accepted answer per question, and only a
visible, undeleted answer can be accepted; one helpful vote per member per answer.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import ContentStatus, QuestionCategory
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_column

VISIBLE_PREDICATE = "status = 'visible' AND deleted_at IS NULL"


class Question(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "questions"
    __table_args__ = (
        sa.Index("ix_questions_search_vector", "search_vector", postgresql_using="gin"),
        sa.Index(
            "ix_questions_visible_recent",
            "created_at",
            "id",
            postgresql_where=sa.text(VISIBLE_PREDICATE),
        ),
        sa.Index(
            "ix_questions_visible_university_recent",
            "university_id",
            "created_at",
            "id",
            postgresql_where=sa.text(VISIBLE_PREDICATE),
        ),
        sa.Index(
            "ix_questions_visible_category_recent",
            "category",
            "created_at",
            "id",
            postgresql_where=sa.text(VISIBLE_PREDICATE),
        ),
        # Partial-word title search ("algo" finds "Algorithms"); full words use search_vector.
        sa.Index(
            "ix_questions_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
    )

    author_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    university_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="SET NULL")
    )
    major_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("majors.id", ondelete="SET NULL"), index=True
    )
    course_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="SET NULL"), index=True
    )
    category: Mapped[QuestionCategory] = mapped_column(
        enum_column(QuestionCategory, "question_category")
    )
    title: Mapped[str] = mapped_column(sa.String(200))
    body: Mapped[str] = mapped_column(sa.String(5000))
    # Consent (per post) to show the asker's academic context next to the question.
    share_academic_context: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    status: Mapped[ContentStatus] = mapped_column(
        enum_column(ContentStatus, "content_status"),
        default=ContentStatus.VISIBLE,
        server_default=ContentStatus.VISIBLE,
    )
    edited_at: Mapped[datetime | None]
    deleted_at: Mapped[datetime | None]
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        sa.Computed(
            "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(body, '')), 'B')",
            persisted=True,
        ),
    )


class Answer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "answers"
    __table_args__ = (
        sa.Index("ix_answers_question_created", "question_id", "created_at", "id"),
        # Serves "unanswered" (NOT EXISTS visible answer) and per-page answer counts.
        sa.Index(
            "ix_answers_visible_question",
            "question_id",
            postgresql_where=sa.text(VISIBLE_PREDICATE),
        ),
        # One accepted answer per question; swapping it happens in one transaction.
        sa.Index(
            "uq_answers_one_accepted_per_question",
            "question_id",
            unique=True,
            postgresql_where=sa.text("is_accepted"),
        ),
        sa.CheckConstraint("is_accepted = (accepted_at IS NOT NULL)", name="accepted_state"),
        # Hiding, removing or deleting an answer must clear the acceptance in the same write.
        sa.CheckConstraint(
            "NOT is_accepted OR (status = 'visible' AND deleted_at IS NULL)",
            name="accepted_visible",
        ),
    )

    question_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("questions.id", ondelete="CASCADE")
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    body: Mapped[str] = mapped_column(sa.String(5000))
    # Consent (per post) to show the author's academic context next to the answer.
    share_academic_context: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    # Chosen by the question's author (renamed from is_helpful / helpful_marked_at in 0005).
    is_accepted: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    accepted_at: Mapped[datetime | None]
    status: Mapped[ContentStatus] = mapped_column(
        enum_column(ContentStatus, "content_status"),
        default=ContentStatus.VISIBLE,
        server_default=ContentStatus.VISIBLE,
    )
    edited_at: Mapped[datetime | None]
    deleted_at: Mapped[datetime | None]


class AnswerVote(CreatedAtMixin, Base):
    """A member's "helpful" vote on an answer: at most one per member and answer (primary key).
    Totals are counted, never stored, so concurrent votes can't drift."""

    __tablename__ = "answer_votes"

    answer_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("answers.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
