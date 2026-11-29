"""Institutional email domains: review lifecycle, institution associations, evidence, history (D2).

Publication is not trust. Importing an institution grants no email-domain trust; a member can
verify through a domain only when **both** the domain (``email_domains.status = 'approved'``)
**and** its association with the member's institution (``email_domain_institutions.status =
'approved'``) were approved. The database enforces what it can:

* allowed status transitions for domains and associations (triggers);
* one institution per ``institution``-scope approved domain (partial unique index), and no mixing
  of scopes or groups on a shared domain (trigger, which locks the domain row against races);
* evidence and events are append-only (``unibridge_reject_change``, as for ``audit_logs``). A
  correction is a new evidence row (``supersedes_id``); the only way to remove a row is a
  deliberate maintenance transaction (``SET LOCAL unibridge.audit_maintenance = 'on'``), which no
  application path does;
* ``qualifies`` is generated from ``kind``: only institution-authored evidence can approve a
  domain (PD-14). Website matching, ``.edu`` registration and DNS records never qualify.

No table here stores an email address, a verification code or free text about a member.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import (
    DomainAssociationScope,
    DomainAssociationStatus,
    DomainEventType,
    DomainEvidenceKind,
    DomainRequestDecision,
    DomainRequestStatus,
    EmailDomainSource,
    EmailDomainStatus,
)
from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_column
from app.models.safety import APPEND_ONLY_FUNCTION

# Lower-case IDNA/ASCII labels separated by dots: no '@', spaces, empty labels or edge hyphens.
DOMAIN_FORMAT = "^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$"


def domain_format_check(column: str, name: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(f"{column} ~ '{DOMAIN_FORMAT}'", name=name)


class EmailDomain(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "email_domains"
    __table_args__ = (
        domain_format_check("domain", "domain_format"),
        sa.CheckConstraint(
            "status <> 'approved' OR approved_at IS NOT NULL", name="approved_has_date"
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR status_reason IS NOT NULL", name="rejected_has_reason"
        ),
        sa.CheckConstraint(
            "status <> 'retired' OR retired_at IS NOT NULL", name="retired_has_date"
        ),
        sa.CheckConstraint(
            "status <> 'revoked' OR (revoked_at IS NOT NULL AND status_reason IS NOT NULL)",
            name="revoked_has_date_and_reason",
        ),
        # One live record per domain. Retired and revoked records stay as history, so a domain
        # can be reviewed again later as a new record with new evidence.
        sa.Index(
            "uq_email_domains_live_domain",
            "domain",
            unique=True,
            postgresql_where=sa.text("status NOT IN ('retired', 'revoked')"),
        ),
    )

    domain: Mapped[str] = mapped_column(sa.String(253))
    status: Mapped[EmailDomainStatus] = mapped_column(
        enum_column(EmailDomainStatus, "email_domain_status"), index=True
    )
    allow_subdomains: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    source: Mapped[EmailDomainSource] = mapped_column(
        enum_column(EmailDomainSource, "email_domain_source")
    )
    status_reason: Mapped[str | None] = mapped_column(sa.Text)
    status_changed_at: Mapped[datetime | None]
    status_changed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    approved_at: Mapped[datetime | None]
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    retired_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    import_run_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("directory_import_runs.id", ondelete="SET NULL")
    )
    # Set only when an import rollback dismissed this never-reviewed candidate (D4-10).
    dismissed_by_import_run_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("directory_import_runs.id", ondelete="SET NULL")
    )


class EmailDomainInstitution(CreatedAtMixin, Base):
    """Which institution(s) a domain is evidence for. ``shared`` = a district or system mailbox:
    verifying through it never proves a specific campus (PD-13)."""

    __tablename__ = "email_domain_institutions"
    __table_args__ = (
        sa.CheckConstraint(
            "scope = 'institution' OR group_id IS NOT NULL", name="shared_has_group"
        ),
        sa.CheckConstraint(
            "status <> 'approved' OR approved_at IS NOT NULL", name="approved_has_date"
        ),
        sa.CheckConstraint(
            "status <> 'revoked' OR status_reason IS NOT NULL", name="revoked_has_reason"
        ),
        sa.CheckConstraint(
            "status NOT IN ('removed', 'revoked') OR ended_at IS NOT NULL", name="ended_has_date"
        ),
        sa.Index(
            "uq_email_domain_institutions_single_institution",
            "domain_id",
            unique=True,
            postgresql_where=sa.text("scope = 'institution' AND status = 'approved'"),
        ),
        sa.Index(
            "ix_email_domain_institutions_approved_university",
            "university_id",
            postgresql_where=sa.text("status = 'approved'"),
        ),
    )

    domain_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("email_domains.id", ondelete="RESTRICT"), primary_key=True
    )
    # CASCADE like the pre-D2 table: the application never deletes universities (they're
    # withdrawn), and evidence/events about one keep it from being deleted at all (RESTRICT).
    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="CASCADE"), primary_key=True
    )
    scope: Mapped[DomainAssociationScope] = mapped_column(
        enum_column(DomainAssociationScope, "domain_association_scope")
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("institution_groups.id", ondelete="RESTRICT")
    )
    status: Mapped[DomainAssociationStatus] = mapped_column(
        enum_column(DomainAssociationStatus, "domain_association_status")
    )
    status_reason: Mapped[str | None] = mapped_column(sa.Text)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    approved_at: Mapped[datetime | None]
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    ended_at: Mapped[datetime | None]
    # Set only when an import rollback ended this proposed link (D4-10).
    ended_by_import_run_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("directory_import_runs.id", ondelete="SET NULL")
    )


class EmailDomainEvidence(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only. ``added_by_id`` has no foreign key (like ``audit_logs.actor_id``) so account
    deletion never needs to modify an evidence row."""

    __tablename__ = "email_domain_evidence"
    __table_args__ = (
        sa.CheckConstraint("university_id IS NULL OR group_id IS NULL", name="one_subject"),
    )

    domain_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("email_domains.id", ondelete="RESTRICT"), index=True
    )
    university_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="RESTRICT")
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("institution_groups.id", ondelete="RESTRICT")
    )
    kind: Mapped[DomainEvidenceKind] = mapped_column(
        enum_column(DomainEvidenceKind, "domain_evidence_kind")
    )
    qualifies: Mapped[bool] = mapped_column(
        sa.Computed(
            "kind IN ('student_it_documentation', 'institutional_confirmation')", persisted=True
        )
    )
    reference: Mapped[str] = mapped_column(sa.String(500))
    captured_at: Mapped[datetime]
    summary: Mapped[str | None] = mapped_column(sa.String(2000))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("email_domain_evidence.id", ondelete="RESTRICT")
    )
    added_by_id: Mapped[uuid.UUID | None]


class EmailDomainEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only history of a domain and its associations. Holds counts, never member ids."""

    __tablename__ = "email_domain_events"
    __table_args__ = (sa.Index("ix_email_domain_events_domain_created", "domain_id", "created_at"),)

    domain_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("email_domains.id", ondelete="RESTRICT")
    )
    university_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="RESTRICT")
    )
    event: Mapped[DomainEventType] = mapped_column(
        enum_column(DomainEventType, "domain_event_type")
    )
    from_status: Mapped[str | None] = mapped_column(sa.String(40))
    to_status: Mapped[str | None] = mapped_column(sa.String(40))
    reason: Mapped[str | None] = mapped_column(sa.Text)
    affected_count: Mapped[int | None]
    actor_id: Mapped[uuid.UUID | None]
    actor_role: Mapped[str | None] = mapped_column(sa.String(20))
    request_id: Mapped[str | None] = mapped_column(sa.String(64))


class DomainRequest(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """ "My school uses this domain": the domain only, never the member's address or free text."""

    __tablename__ = "domain_requests"
    __table_args__ = (
        domain_format_check("domain", "domain_format"),
        sa.CheckConstraint("(status = 'open') = (decided_at IS NULL)", name="decided_unless_open"),
        sa.Index(
            "uq_domain_requests_open",
            "user_id",
            "university_id",
            "domain",
            unique=True,
            postgresql_where=sa.text("status = 'open'"),
        ),
        sa.Index("ix_domain_requests_status_created", "status", "created_at"),
        sa.Index("ix_domain_requests_domain", "domain"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="RESTRICT")
    )
    domain: Mapped[str] = mapped_column(sa.String(253))
    status: Mapped[DomainRequestStatus] = mapped_column(
        enum_column(DomainRequestStatus, "domain_request_status"),
        default=DomainRequestStatus.OPEN,
        server_default=DomainRequestStatus.OPEN,
    )
    email_domain_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("email_domains.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None]
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    decision_reason: Mapped[DomainRequestDecision | None] = mapped_column(
        enum_column(DomainRequestDecision, "domain_request_decision")
    )
    # D4c: what the requester has been told, so nobody is notified twice. A decline is told once;
    # "you can now verify" is told once per approved link, identified by the email-domain record
    # whose link to this institution was approved (D4c-1: also after an earlier decline).
    declined_notified_at: Mapped[datetime | None]
    accepted_notified_domain_id: Mapped[uuid.UUID | None]  # no FK: a notice record, not a link


class LegacyUniversityEmailDomain(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """The pre-D2 ``university_email_domains`` table, renamed and read-only (D2-2). Kept, unread
    by the application, through the D7 staging rehearsal; a later, separately approved migration
    drops it. Its rows were copied into ``email_domains`` as unreviewed ``legacy`` domains."""

    __tablename__ = "legacy_university_email_domains"

    university_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="CASCADE"), index=True
    )
    domain: Mapped[str] = mapped_column(sa.String(253), unique=True)
    allow_subdomains: Mapped[bool] = mapped_column(default=False, server_default=sa.false())


# --- Database-level rules (also created by ``create_all`` for the test database) --------------
ACTOR_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_actor_may_decide_trust() RETURNS boolean AS $$
    -- The acting role is set per transaction by the service layer (app.services.domains),
    -- never from request input. 'seed' (demo fixtures) only counts on a non-deployed connection.
    -- coalesce: on a connection that never set the role, current_setting() is NULL, and a NULL
    -- here would make "IF NOT ..." skip the refusal. Unset means "not an administrator".
    SELECT coalesce(current_setting('unibridge.actor_role', true), '') = 'admin'
        OR (coalesce(current_setting('unibridge.actor_role', true), '') = 'seed'
            AND coalesce(current_setting('unibridge.deployed', true), '') <> 'on');
$$ LANGUAGE sql STABLE
"""

DOMAIN_TRANSITION_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$
DECLARE
    dismissal boolean;
BEGIN
    -- Deployed connections (staging, production) carry unibridge.deployed = 'on' (set by the
    -- application for every connection): there, no demo fixture can be created, approved or
    -- relabelled, so the demo_seed evidence exemption can't be used at all.
    IF NEW.source = 'demo_seed' AND current_setting('unibridge.deployed', true) = 'on'
            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'
                 OR NEW.status IS DISTINCT FROM OLD.status) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF TG_OP = 'INSERT' THEN
        -- New records start unreviewed; only a marked demo fixture may start approved.
        IF NEW.status NOT IN ('discovered', 'pending_review')
                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN
            RAISE EXCEPTION USING
                MESSAGE = 'a new email domain starts discovered or pending_review',
                ERRCODE = 'check_violation';
        END IF;
        IF NEW.dismissed_by_import_run_id IS NOT NULL THEN
            RAISE EXCEPTION USING MESSAGE = 'a new email domain is not dismissed',
                ERRCODE = 'check_violation';
        END IF;
        -- D4c-2: a name whose most recent record was revoked comes back only through an
        -- administrator's reconsideration (the acting role set by the service layer).
        IF (SELECT d.status FROM email_domains d
            WHERE d.domain = NEW.domain AND d.id <> NEW.id
            ORDER BY d.created_at DESC, d.id DESC LIMIT 1) = 'revoked'
                AND NOT unibridge_actor_may_decide_trust() THEN
            RAISE EXCEPTION USING
                MESSAGE = 'a revoked email domain comes back only through an administrator''s '
                    || 'reconsideration',
                ERRCODE = 'insufficient_privilege';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.domain IS DISTINCT FROM OLD.domain THEN
        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',
            ERRCODE = 'check_violation';
    END IF;
    IF NEW.source IS DISTINCT FROM OLD.source
            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN
        RAISE EXCEPTION USING
            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',
            ERRCODE = 'check_violation';
    END IF;
    -- D4-4: the matching scope changes only while under review.
    IF NEW.allow_subdomains IS DISTINCT FROM OLD.allow_subdomains
            AND OLD.status <> 'pending_review' THEN
        RAISE EXCEPTION USING
            MESSAGE = 'subdomain policy changes only while a domain is pending review',
            ERRCODE = 'check_violation';
    END IF;
    -- D3-6/D4-10: the automatic-dismissal marker is set only by a rollback dismissing a
    -- never-reviewed candidate, and cleared by any other status change.
    dismissal := OLD.status = 'discovered' AND NEW.status = 'rejected'
        AND NEW.dismissed_by_import_run_id IS NOT NULL;
    IF NEW.dismissed_by_import_run_id IS DISTINCT FROM OLD.dismissed_by_import_run_id
            AND NEW.dismissed_by_import_run_id IS NOT NULL AND NOT dismissal THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only a rollback dismissing a candidate marks it as dismissed by an import',
            ERRCODE = 'check_violation';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT dismissal THEN
        NEW.dismissed_by_import_run_id := NULL;
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (
        ('discovered', 'pending_review'), ('discovered', 'rejected'),
        ('pending_review', 'approved'),
        ('pending_review', 'rejected'), ('rejected', 'pending_review'),
        ('rejected', 'discovered'),
        ('approved', 'retired'), ('approved', 'revoked')
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status
                || ' is not allowed',
            ERRCODE = 'check_violation';
    END IF;
    -- D4-10: rediscovery only of an automatic, import-owned dismissal that nobody acted on.
    IF OLD.status = 'rejected' AND NEW.status = 'discovered' AND (
            OLD.dismissed_by_import_run_id IS NULL
            OR EXISTS (SELECT 1 FROM email_domain_evidence e WHERE e.domain_id = NEW.id)
            OR EXISTS (SELECT 1 FROM domain_requests r WHERE r.email_domain_id = NEW.id)
            OR EXISTS (SELECT 1 FROM membership_verifications v WHERE v.email_domain_id = NEW.id)
            OR EXISTS (
                SELECT 1 FROM email_domain_events ev
                WHERE ev.domain_id = NEW.id
                  AND ev.event NOT IN ('discovered', 'rediscovered', 'association_proposed',
                                       'association_removed', 'rejected')
            )) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only a candidate dismissed automatically by an import rollback, with no '
                || 'review, evidence or request since, can be rediscovered',
            ERRCODE = 'check_violation';
    END IF;
    -- D4-2: decisions about trust are the administrators' (role set by the service layer).
    IF NEW.status IS DISTINCT FROM OLD.status
            AND (NEW.status IN ('approved', 'rejected', 'retired', 'revoked')
                 OR OLD.status = 'rejected')
            AND NOT unibridge_actor_may_decide_trust() THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only an administrator can make this email domain decision',
            ERRCODE = 'insufficient_privilege';
    END IF;
    -- PD-14: approval needs institution-authored evidence (not superseded), except for a
    -- marked demo fixture (kept out of deployed databases by the launch gate).
    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'
            AND NOT EXISTS (
                SELECT 1 FROM email_domain_evidence e
                WHERE e.domain_id = NEW.id AND e.qualifies
                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s
                                  WHERE s.supersedes_id = e.id)
            ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'approving an email domain needs institution-authored evidence',
            ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
DOMAIN_TRANSITION_TRIGGER = (
    "CREATE TRIGGER email_domains_transition BEFORE INSERT OR UPDATE ON email_domains "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_email_domain_transition()"
)

ASSOCIATION_CHECK_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_domain_association_check() RETURNS trigger AS $$
DECLARE
    rollback_end boolean;
BEGIN
    IF TG_OP = 'INSERT' AND NEW.ended_by_import_run_id IS NOT NULL THEN
        RAISE EXCEPTION USING MESSAGE = 'a new domain association has not ended',
            ERRCODE = 'check_violation';
    END IF;
    IF TG_OP = 'UPDATE' THEN
        rollback_end := OLD.status = 'proposed' AND NEW.status = 'removed'
            AND NEW.ended_by_import_run_id IS NOT NULL;
        IF NEW.ended_by_import_run_id IS DISTINCT FROM OLD.ended_by_import_run_id
                AND NEW.ended_by_import_run_id IS NOT NULL AND NOT rollback_end THEN
            RAISE EXCEPTION USING
                MESSAGE = 'only a rollback ending a proposed association marks it as '
                    || 'ended by an import',
                ERRCODE = 'check_violation';
        END IF;
        IF NEW.status IS DISTINCT FROM OLD.status AND NOT rollback_end THEN
            NEW.ended_by_import_run_id := NULL;
        END IF;
        IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (
            ('proposed', 'approved'), ('proposed', 'removed'),
            ('approved', 'removed'), ('approved', 'revoked'),
            ('removed', 'proposed')
        ) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'domain association status ' || OLD.status || ' -> ' || NEW.status
                    || ' is not allowed',
                ERRCODE = 'check_violation';
        END IF;
        -- D4-10: a link comes back only if a rollback ended it and its domain was rediscovered.
        IF OLD.status = 'removed' AND NEW.status = 'proposed' AND (
                OLD.ended_by_import_run_id IS NULL
                OR NOT EXISTS (SELECT 1 FROM email_domains d
                               WHERE d.id = NEW.domain_id AND d.status = 'discovered')) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'only an association ended by an import rollback can be proposed again',
                ERRCODE = 'check_violation';
        END IF;
        IF OLD.status <> 'proposed' AND OLD.status <> 'removed'
                AND (NEW.scope IS DISTINCT FROM OLD.scope
                     OR NEW.group_id IS DISTINCT FROM OLD.group_id) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'a reviewed domain association keeps its scope and group',
                ERRCODE = 'check_violation';
        END IF;
        -- D4-2: approving, ending and revoking links are the administrators' decisions.
        IF NEW.status IS DISTINCT FROM OLD.status
                AND NEW.status IN ('approved', 'removed', 'revoked')
                AND NOT unibridge_actor_may_decide_trust() THEN
            RAISE EXCEPTION USING
                MESSAGE = 'only an administrator can make this domain association decision',
                ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    IF TG_OP = 'INSERT' AND NEW.status <> 'proposed'
            AND NOT EXISTS (SELECT 1 FROM email_domains d
                            WHERE d.id = NEW.domain_id AND d.source = 'demo_seed')
            AND NOT unibridge_actor_may_decide_trust() THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only an administrator can create a reviewed domain association',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.status = 'approved' AND (TG_OP = 'INSERT' OR OLD.status <> 'approved') THEN
        -- PD-14: evidence about this institution (or, shared, its group), not superseded,
        -- unless the domain is a marked demo fixture on a non-deployed connection.
        IF NOT EXISTS (SELECT 1 FROM email_domains d
                       WHERE d.id = NEW.domain_id AND d.source = 'demo_seed'
                         AND current_setting('unibridge.deployed', true) IS DISTINCT FROM 'on')
           AND NOT EXISTS (
                SELECT 1 FROM email_domain_evidence e
                WHERE e.domain_id = NEW.domain_id AND e.qualifies
                  AND ((NEW.scope = 'institution' AND e.university_id = NEW.university_id)
                       OR (NEW.scope = 'shared' AND e.group_id = NEW.group_id))
                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s
                                  WHERE s.supersedes_id = e.id)
           ) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'approving a domain association needs institution-authored evidence',
                ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF NEW.status = 'approved' THEN
        -- Serialize approvals of the same domain so concurrent ones can't mix scopes.
        PERFORM 1 FROM email_domains WHERE id = NEW.domain_id FOR UPDATE;
        IF EXISTS (
            SELECT 1 FROM email_domain_institutions other
            WHERE other.domain_id = NEW.domain_id
              AND other.university_id <> NEW.university_id
              AND other.status = 'approved'
              AND (NEW.scope = 'institution' OR other.scope = 'institution'
                   OR other.group_id IS DISTINCT FROM NEW.group_id)
        ) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'an institution domain has one institution; a shared domain has one '
                    || 'group and no institution-scope association',
                ERRCODE = 'unique_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
ASSOCIATION_CHECK_TRIGGER = (
    "CREATE TRIGGER email_domain_institutions_check BEFORE INSERT OR UPDATE "
    "ON email_domain_institutions "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_domain_association_check()"
)

EVIDENCE_APPEND_ONLY_TRIGGER = (
    "CREATE TRIGGER email_domain_evidence_append_only BEFORE UPDATE OR DELETE "
    "ON email_domain_evidence FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
)
EVENTS_APPEND_ONLY_TRIGGER = (
    "CREATE TRIGGER email_domain_events_append_only BEFORE UPDATE OR DELETE "
    "ON email_domain_events FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
)

READ_ONLY_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_reject_write() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is read-only (' || TG_OP || ' rejected)',
        ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql
"""
LEGACY_READ_ONLY_TRIGGER = (
    "CREATE TRIGGER legacy_university_email_domains_read_only "
    "BEFORE INSERT OR UPDATE OR DELETE ON legacy_university_email_domains "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_reject_write()"
)

for _table, _ddl in (
    (
        EmailDomain.__table__,
        (ACTOR_FUNCTION, DOMAIN_TRANSITION_FUNCTION, DOMAIN_TRANSITION_TRIGGER),
    ),
    (
        EmailDomainInstitution.__table__,
        (ACTOR_FUNCTION, ASSOCIATION_CHECK_FUNCTION, ASSOCIATION_CHECK_TRIGGER),
    ),
    (EmailDomainEvidence.__table__, (APPEND_ONLY_FUNCTION, EVIDENCE_APPEND_ONLY_TRIGGER)),
    (EmailDomainEvent.__table__, (APPEND_ONLY_FUNCTION, EVENTS_APPEND_ONLY_TRIGGER)),
    (LegacyUniversityEmailDomain.__table__, (READ_ONLY_FUNCTION, LEGACY_READ_ONLY_TRIGGER)),
):
    for _statement in _ddl:
        sa.event.listen(_table, "after_create", sa.DDL(_statement))
