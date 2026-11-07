"""Identity, sessions, account tokens, preferences and privacy-light activity tracking."""

from __future__ import annotations

import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import (
    AuthTokenPurpose,
    OnboardingGoal,
    ProfileVisibility,
    UserRole,
    UserStatus,
)
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_array_check, enum_column


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (enum_array_check("onboarding_goals", OnboardingGoal),)

    # Stored lower-cased; mail is always sent to this address.
    email: Mapped[str] = mapped_column(sa.String(320), unique=True)
    # Canonical form (lower-case, "+tag" removed, Gmail dots removed) prevents one inbox from
    # registering many accounts (sock puppets). See app.services.identity.canonical_email.
    email_canonical: Mapped[str] = mapped_column(sa.String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(sa.String(255))
    role: Mapped[UserRole] = mapped_column(
        enum_column(UserRole, "user_role"), default=UserRole.USER, server_default=UserRole.USER
    )
    status: Mapped[UserStatus] = mapped_column(
        enum_column(UserStatus, "user_status"),
        default=UserStatus.ACTIVE,
        server_default=UserStatus.ACTIVE,
    )
    # End of a timed restriction/suspension (NULL = indefinite). Effective status is computed
    # by ``effective_status`` / ``app.services.identity.effective_status_clause``.
    status_until: Mapped[datetime | None]
    email_verified_at: Mapped[datetime | None]
    onboarding_completed_at: Mapped[datetime | None]
    onboarding_goals: Mapped[list[str]] = mapped_column(
        ARRAY(sa.String(40)), default=list, server_default=sa.text("'{}'")
    )
    age_confirmed_at: Mapped[datetime]
    terms_accepted_at: Mapped[datetime]
    is_demo: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    last_active_date: Mapped[date | None]

    profile: Mapped[StudentProfile] = relationship(  # noqa: F821
        back_populates="user", uselist=False, lazy="raise", passive_deletes="all"
    )
    preferences: Mapped[UserPreferences] = relationship(
        back_populates="user",
        uselist=False,
        lazy="raise",
        passive_deletes="all",
        foreign_keys="UserPreferences.user_id",
    )

    @property
    def is_email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def is_staff(self) -> bool:
        return self.role in (UserRole.MODERATOR, UserRole.ADMIN)

    def effective_status(self, now: datetime) -> UserStatus:
        if (
            self.status is not UserStatus.ACTIVE
            and self.status_until is not None
            and self.status_until <= now
        ):
            return UserStatus.ACTIVE
        return self.status


class UserSession(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "user_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(sa.String(64))
    user_agent: Mapped[str | None] = mapped_column(sa.String(200))
    last_seen_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    # Set when the user re-enters their password (required for sensitive admin actions).
    reauthenticated_at: Mapped[datetime | None]


class AuthToken(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Single-use account tokens (email verification, password reset, email change).
    Only SHA-256 hashes are stored; consumption is an atomic guarded UPDATE."""

    __tablename__ = "auth_tokens"
    __table_args__ = (sa.Index("ix_auth_tokens_user_purpose", "user_id", "purpose"),)

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[AuthTokenPurpose] = mapped_column(
        enum_column(AuthTokenPurpose, "auth_token_purpose")
    )
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    new_email: Mapped[str | None] = mapped_column(sa.String(320))  # pending email change only
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class UserPreferences(TimestampMixin, Base):
    """Privacy, discovery, connection and notification preferences (1:1 with users)."""

    __tablename__ = "user_preferences"
    __table_args__ = (
        # Composite FK: the active context must be one of *this user's* memberships. Deleting
        # the membership nulls only active_membership_id (PostgreSQL 15+ column-list SET NULL).
        sa.ForeignKeyConstraint(
            ["user_id", "active_membership_id"],
            ["university_memberships.user_id", "university_memberships.id"],
            name="fk_user_preferences_active_membership",
            ondelete="SET NULL (active_membership_id)",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    discoverable: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    profile_visibility: Mapped[ProfileVisibility] = mapped_column(
        enum_column(ProfileVisibility, "profile_visibility"),
        default=ProfileVisibility.MEMBERS,
        server_default=ProfileVisibility.MEMBERS,
    )
    # Who may see my courses (and therefore use them in matching / shared-course hints).
    course_visibility: Mapped[ProfileVisibility] = mapped_column(
        enum_column(ProfileVisibility, "course_visibility"),
        default=ProfileVisibility.UNIVERSITY,
        server_default=ProfileVisibility.UNIVERSITY,
    )
    accepts_connection_requests: Mapped[bool] = mapped_column(
        default=True, server_default=sa.true()
    )
    accepts_prospective_questions: Mapped[bool] = mapped_column(
        default=True, server_default=sa.true()
    )
    # Opt-in: show my academic context (affiliation, major) next to my public Q&A posts.
    show_academic_context: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    email_connection_requests: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    email_connection_accepted: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    email_messages: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    email_answers: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    active_membership_id: Mapped[uuid.UUID | None]

    user: Mapped[User] = relationship(
        back_populates="preferences", lazy="raise", foreign_keys=[user_id]
    )


class UserActivityDay(Base):
    """One row per user per active day. The only behavioral data we keep (WAU, retention)."""

    __tablename__ = "user_activity_days"
    __table_args__ = (sa.Index("ix_user_activity_days_day", "day"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(primary_key=True)
