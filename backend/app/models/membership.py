"""A user's relationship with a university, and institutional email verification evidence.

Trust (D2): the membership row holds the single **current claim** (``verified_*`` columns plus
``verification_state`` / ``verification_scope``); ``membership_verifications`` keeps every
verification event, including legacy ones copied at migration. Whether a claim grants anything is
decided in one place, ``app.services.trust``: only ``verification_state = 'trusted'`` does.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import (
    EXPERIENCED_RELATIONSHIPS,
    DomainAssociationScope,
    MembershipRelationship,
    VerificationMethod,
    VerificationRecordSource,
    VerificationRecordState,
    VerificationScope,
    VerificationState,
    VerificationStateReason,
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
        # A claim always carries its trust state and scope; an unverified membership has none.
        sa.CheckConstraint(
            "(verified_at IS NULL) = (verification_state IS NULL)", name="verification_state_paired"
        ),
        sa.CheckConstraint(
            "(verification_state IS NULL) = (verification_scope IS NULL)",
            name="verification_scope_paired",
        ),
        sa.Index(
            "ix_university_memberships_verification_review",
            "verification_state",
            postgresql_where=sa.text(
                "verification_state IN ('pending_domain_review', 'suspended')"
            ),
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
    verification_state: Mapped[VerificationState | None] = mapped_column(
        enum_column(VerificationState, "verification_state")
    )
    verification_scope: Mapped[VerificationScope | None] = mapped_column(
        enum_column(VerificationScope, "verification_scope")
    )
    # D4d: the relationship recorded when the current claim was verified (copied from its history
    # record so the SQL trust clause stays a one-row check). NULL for legacy claims: no alumni
    # extension. Set only by a new verification (database rule below).
    verification_relationship: Mapped[MembershipRelationship | None] = mapped_column(
        enum_column(MembershipRelationship, "verification_relationship")
    )
    current_verification_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey(
            "membership_verifications.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_university_memberships_current_verification",
        )
    )

    university: Mapped[University] = relationship(lazy="raise", foreign_keys=[university_id])
    transferred_from: Mapped[University | None] = relationship(
        lazy="raise", foreign_keys=[transferred_from_university_id]
    )
    major: Mapped[Major | None] = relationship(lazy="raise", foreign_keys=[major_id])
    minor: Mapped[Major | None] = relationship(lazy="raise", foreign_keys=[minor_id])

    # The trust policy lives in ``app.services.trust``; these delegate so every caller agrees.
    def verification_status(self, now: datetime) -> VerificationStatus:
        from app.services.trust import verification_status

        return verification_status(self, now)

    def is_verified(self, now: datetime) -> bool:
        return self.verification_status(now) is VerificationStatus.VERIFIED

    def has_trusted_verification(self, now: datetime) -> bool:
        """Mailbox control is currently trusted (badges). See ``trust.is_trusted``."""
        from app.services.trust import is_trusted

        return is_trusted(self, now)

    def has_campus_trusted_verification(self, now: datetime) -> bool:
        """Trusted *for this campus*: excludes shared district/system domains (PD-13)."""
        from app.services.trust import is_campus_trusted

        return is_campus_trusted(self, now)

    @property
    def is_experienced(self) -> bool:
        return self.relationship_type in EXPERIENCED_RELATIONSHIPS


class MembershipVerification(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One verification event (history). Never holds the address or a code: only the keyed hash
    the membership already used for uniqueness. Erased with the membership or account, as the
    membership's own evidence always was."""

    __tablename__ = "membership_verifications"
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["user_id", "membership_id"],
            ["university_memberships.user_id", "university_memberships.id"],
            name="fk_membership_verifications_membership",
            ondelete="CASCADE",
        ),
        sa.Index("ix_membership_verifications_membership_verified", "membership_id", "verified_at"),
        sa.Index(
            "ix_membership_verifications_live_domain",
            "email_domain_id",
            postgresql_where=sa.text("state IN ('trusted', 'pending_domain_review')"),
        ),
        sa.Index(
            "ix_membership_verifications_review",
            "state",
            postgresql_where=sa.text("state IN ('pending_domain_review', 'suspended')"),
        ),
        sa.CheckConstraint("scope <> 'shared' OR group_id IS NOT NULL", name="shared_has_group"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    membership_id: Mapped[uuid.UUID]
    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="RESTRICT")
    )
    method: Mapped[VerificationMethod] = mapped_column(
        enum_column(VerificationMethod, "verification_method")
    )
    domain: Mapped[str] = mapped_column(sa.String(253))
    email_domain_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("email_domains.id", ondelete="SET NULL")
    )
    scope: Mapped[VerificationScope] = mapped_column(
        enum_column(VerificationScope, "verification_scope")
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("institution_groups.id", ondelete="SET NULL")
    )
    email_hash: Mapped[str] = mapped_column(sa.String(64))
    verified_at: Mapped[datetime]
    expires_at: Mapped[datetime | None]
    state: Mapped[VerificationRecordState] = mapped_column(
        enum_column(VerificationRecordState, "verification_record_state")
    )
    state_reason: Mapped[VerificationStateReason | None] = mapped_column(
        enum_column(VerificationStateReason, "verification_state_reason")
    )
    state_changed_at: Mapped[datetime | None]
    state_changed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    source: Mapped[VerificationRecordSource] = mapped_column(
        enum_column(VerificationRecordSource, "verification_record_source")
    )
    # D4d: the member's relationship at confirmation (code flow only; NULL for legacy records,
    # which therefore never get an alumni extension). Fixed once recorded.
    relationship_at_verification: Mapped[MembershipRelationship | None] = mapped_column(
        enum_column(MembershipRelationship, "relationship_at_verification")
    )
    # D4d-7: when the member was told this verification's normal validity ended (once).
    expiry_notified_at: Mapped[datetime | None]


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
    # The exact domain and association checked at start; confirmation re-checks them (D2).
    email_domain_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("email_domains.id", ondelete="SET NULL")
    )
    scope: Mapped[DomainAssociationScope | None] = mapped_column(
        enum_column(DomainAssociationScope, "domain_association_scope")
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("institution_groups.id", ondelete="SET NULL")
    )


# --- Database-level rule: trust-changing state transitions (D4-2) ----------------------------
# A history record becomes trusted, suspended or cleared through an *update* only by an
# administrator decision (restore, revoke, clear) or a local demo fixture; the acting role is set
# per transaction by app.services.domains. A code-flow verification is *inserted* trusted, and a
# superseded record is updated by the member's own new verification: both stay allowed.
VERIFICATION_STATE_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_verification_state_check() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NOT ((NEW.state = 'trusted' AND NEW.source = 'code_flow')
                OR NEW.state = 'pending_domain_review') THEN
            RAISE EXCEPTION USING
                MESSAGE = 'a verification record starts trusted (code flow) or pending review',
                ERRCODE = 'check_violation';
        END IF;
        -- D4d: only a completed code-flow verification records a relationship.
        IF NEW.source <> 'code_flow' AND NEW.relationship_at_verification IS NOT NULL THEN
            RAISE EXCEPTION USING
                MESSAGE = 'only a code-flow verification records a relationship',
                ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    -- D4d: what was checked, when, and as what relationship never changes afterwards.
    IF (NEW.relationship_at_verification IS DISTINCT FROM OLD.relationship_at_verification
            OR NEW.verified_at IS DISTINCT FROM OLD.verified_at
            OR NEW.expires_at IS DISTINCT FROM OLD.expires_at)
            AND NOT unibridge_test_clock_allowed() THEN
        RAISE EXCEPTION USING
            MESSAGE = 'a verification record''s relationship and dates are fixed when it is '
                || 'recorded',
            ERRCODE = 'check_violation';
    END IF;
    IF NEW.state IS DISTINCT FROM OLD.state
            AND NEW.state IN ('trusted', 'suspended', 'cleared')
            AND NOT unibridge_actor_may_decide_trust() THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only an administrator can change whether a verification is trusted',
            ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
# D4d: the verification clock and recorded relationship on a membership change only with a new
# verification (verified_at or the current record changes) or when the claim is cleared.
#
# ``unibridge_test_clock_allowed()`` lets local tests backdate data. Every condition must hold, and
# anything missing or malformed means "no" (fail closed):
# - ``unibridge.test_clock`` is exactly 'on' (set per transaction by the test harness only; no
#   application code sets it);
# - ``unibridge.deployed`` is exactly 'off' (deployed connections carry 'on'; a connection with no
#   marker doesn't qualify);
# - the database is a disposable test database by name (``*_test``, ``*_test_*``, ``*_e2e``). A
#   connection can't change which database it's on, so this holds even against a role that forges
#   both settings; deployed databases must not use such names (the launch gate checks).
# The two settings alone are NOT a security boundary: any role that can run SQL can set them.
TEST_CLOCK_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_test_clock_allowed() RETURNS boolean AS $$
    SELECT coalesce(current_setting('unibridge.test_clock', true), '') = 'on'
        AND coalesce(current_setting('unibridge.deployed', true), '') = 'off'
        AND current_database() ~ '_(test|e2e)($|_)';
$$ LANGUAGE sql STABLE
"""
MEMBERSHIP_CLOCK_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_membership_verification_clock() RETURNS trigger AS $$
BEGIN
    IF (NEW.verification_relationship IS DISTINCT FROM OLD.verification_relationship
            OR NEW.verification_expires_at IS DISTINCT FROM OLD.verification_expires_at)
            AND NEW.verified_at IS NOT DISTINCT FROM OLD.verified_at
            AND NEW.current_verification_id IS NOT DISTINCT FROM OLD.current_verification_id
            AND NOT unibridge_test_clock_allowed() THEN
        RAISE EXCEPTION USING
            MESSAGE = 'a membership''s verification clock and recorded relationship change only '
                || 'with a new verification',
            ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
MEMBERSHIP_CLOCK_TRIGGER = (
    "CREATE TRIGGER university_memberships_verification_clock BEFORE UPDATE "
    "ON university_memberships "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_membership_verification_clock()"
)
VERIFICATION_STATE_TRIGGER = (
    "CREATE TRIGGER membership_verifications_state_check BEFORE INSERT OR UPDATE "
    "ON membership_verifications "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_verification_state_check()"
)


def _register_verification_trigger() -> None:
    # unibridge_actor_may_decide_trust() comes from app.models.staff (after all tables).
    for statement in (
        TEST_CLOCK_FUNCTION,
        VERIFICATION_STATE_FUNCTION,
        VERIFICATION_STATE_TRIGGER,
    ):
        sa.event.listen(MembershipVerification.__table__, "after_create", sa.DDL(statement))
    for statement in (TEST_CLOCK_FUNCTION, MEMBERSHIP_CLOCK_FUNCTION, MEMBERSHIP_CLOCK_TRIGGER):
        sa.event.listen(UniversityMembership.__table__, "after_create", sa.DDL(statement))


_register_verification_trigger()
