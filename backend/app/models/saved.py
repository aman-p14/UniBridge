"""Bookmarks: saved universities, profiles, questions and answers."""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin


class SavedUniversity(CreatedAtMixin, Base):
    __tablename__ = "saved_universities"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class SavedProfile(CreatedAtMixin, Base):
    __tablename__ = "saved_profiles"
    __table_args__ = (sa.CheckConstraint("user_id <> saved_user_id", name="not_self"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    saved_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class SavedQuestion(CreatedAtMixin, Base):
    __tablename__ = "saved_questions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class SavedAnswer(CreatedAtMixin, Base):
    __tablename__ = "saved_answers"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    answer_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("answers.id", ondelete="CASCADE"), primary_key=True, index=True
    )
