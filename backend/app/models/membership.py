"""A user's relationship with a university, and institutional email verification evidence."""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import (
    EXPERIENCED_RELATIONSHIPS,
    MembershipRelationship,
    VerificationMethod,
    VerificationStatus,
)
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_column
from app.models.university import Major, University


class UniversityMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per (user, university). The relationship evolves in place across the journey:
    prospective → applied → admitted → enrolled → alumni. No new account, no orphaned history.

    ``university_id`` is immutable after creation (verification evidence is tied to it).
    """

    __tablename__ = "university_memberships"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "university_id"),
        # Target of composite FKs that must stay within one user's memberships.
        sa.UniqueConstraint("user_id", "id", name="uq_university_memberships_user_id_id"),
        # One institutional address can verify only one account per university.
        sa.UniqueConstraint("university_id", "verified_email_hash"),
        sa.Index(
            "uq_university_memberships_one_primary",
            "user_id",
            unique=True,
            postgresql_where=sa.text("is_primary"),
        ),
        sa.Index(
            "ix_university_memberships_university_relationship",
            "university_id",
            "relationship_type",
        ),
        sa.CheckConstraint(
            "graduation_year IS NULL OR graduation_year BETWEEN 1950 AND 2100",
            name="graduation_year_range",
        ),
        sa.CheckConstraint(
            "start_year IS NULL OR start_year BETWEEN 1950 AND 2100", name="start_year_range"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="RESTRICT")
    )
    # API field name is "relationship"; the ORM/DB name avoids clashing with orm.relationship().
    relationship_type: Mapped[MembershipRelationship] = mapped_column(
        enum_column(MembershipRelationship, "membership_relationship")
    )
    is_primary: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    major_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("majors.id", ondelete="RESTRICT"), index=True
    )
    minor_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("majors.id", ondelete="RESTRICT"), index=True
    )
    start_year: Mapped[int | None]
    graduation_year: Mapped[int | None]
    is_transfer: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    transferred_from_university_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="SET NULL"), index=True
    )
    # Private by default. Services make the primary enrolled/alumni affiliation public unless
    # the user chooses otherwise; pre-enrollment interest stays private unless shared.
    is_public: Mapped[bool] = mapped_column(default=False, server_default=sa.false())

    # Verification evidence. The institutional address itself is never stored.
    verified_at: Mapped[datetime | None]
    verification_expires_at: Mapped[datetime | None]
    verification_method: Mapped[VerificationMethod | None] = mapped_column(
        enum_column(VerificationMethod, "verification_method")
    )
    verified_domain: Mapped[str | None] = mapped_column(sa.String(253))
    verified_email_hash: Mapped[str | None] = mapped_column(sa.String(64))

    university: Mapped[University] = relationship(lazy="raise", foreign_keys=[university_id])
    transferred_from: Mapped[University | None] = relationship(
        lazy="raise", foreign_keys=[transferred_from_university_id]
    )
    major: Mapped[Major | None] = relationship(lazy="raise", foreign_keys=[major_id])
    minor: Mapped[Major | None] = relationship(lazy="raise", foreign_keys=[minor_id])

    def verification_status(self, now: datetime) -> VerificationStatus:
        if self.verified_at is None:
            return VerificationStatus.UNVERIFIED
        if self.verification_expires_at is not None and self.verification_expires_at <= now:
            return VerificationStatus.EXPIRED
        return VerificationStatus.VERIFIED

    def is_verified(self, now: datetime) -> bool:
        return self.verification_status(now) is VerificationStatus.VERIFIED

    def has_trusted_verification(self, now: datetime) -> bool:
        """Currently valid, or (for alumni) ever verified: alumni often lose their institutional
        inbox, so a past verification still counts, labelled with its date."""
        if self.is_verified(now):
            return True
        return (
            self.relationship_type is MembershipRelationship.ALUMNI and self.verified_at is not None
        )

    @property
    def is_experienced(self) -> bool:
        return self.relationship_type in EXPERIENCED_RELATIONSHIPS


class VerificationRequest(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A pending institutional-email verification (link token + 6-digit code, both hashed).

    A new request supersedes earlier pending ones for the same membership. Code attempts are
    consumed with an atomic guarded UPDATE before comparison.
    """

    __tablename__ = "verification_requests"
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["user_id", "membership_id"],
            ["university_memberships.user_id", "university_memberships.id"],
            name="fk_verification_requests_membership",
            ondelete="CASCADE",
        ),
        sa.Index("ix_verification_requests_membership_created", "membership_id", "created_at"),
        sa.Index("ix_verification_requests_email_hash_created", "email_hash", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    membership_id: Mapped[uuid.UUID]
    email_domain: Mapped[str] = mapped_column(sa.String(253))
    email_hash: Mapped[str] = mapped_column(sa.String(64))
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    code_hash: Mapped[str] = mapped_column(sa.String(64))
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    expires_at: Mapped[datetime]
    verified_at: Mapped[datetime | None]
    superseded_at: Mapped[datetime | None]
