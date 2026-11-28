"""email domains: review lifecycle, institution associations, evidence, events

D2 (UNIBRIDGE_D2_SCHEMA_PROPOSAL.md §3-5, PD-2/3/13/14/15, D2-2/5/8):

* ``email_domains``: discovered → pending_review → approved | rejected (re-openable);
  approved → retired | revoked. Transitions are enforced by a trigger; one live record per
  domain (retired/revoked records stay as history).
* ``email_domain_institutions``: which institution(s) a domain is evidence for, reviewed
  separately from the domain. ``institution`` scope has exactly one institution; ``shared``
  (district/system) has one group and no institution-scope association (trigger + partial
  unique index). Verification needs both the domain and the association approved.
* ``email_domain_evidence`` / ``email_domain_events``: append-only (the existing
  ``unibridge_reject_change`` trigger, as for ``audit_logs``). ``qualifies`` is generated: only
  institution-authored evidence can approve.

Existing domains (PD-15): every ``university_email_domains`` row is **copied** into
``email_domains`` as ``legacy`` / ``pending_review`` (same id), with a ``proposed``
institution association and a ``discovered`` event. Nothing legacy is trusted automatically.
The old table is renamed ``legacy_university_email_domains`` (constraints too) and made
read-only; it is kept through the D7 rehearsal (D2-2).

Downgrade restores the old table exactly and drops the new ones, and refuses whenever that would
lose a review decision or history, or re-trust something reviewed: rejected/retired/revoked
domains, removed/revoked associations, staff- or import-sourced domains, any evidence, or any
event not written by this migration or the demo seed.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-28 12:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOMAIN_FORMAT = "^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$"
DOMAIN_STATUSES = ("discovered", "pending_review", "approved", "rejected", "retired", "revoked")
DOMAIN_SOURCES = ("ipeds_website", "staff", "member_request", "legacy", "demo_seed")
SCOPES = ("institution", "shared")
ASSOCIATION_STATUSES = ("proposed", "approved", "removed", "revoked")
EVIDENCE_KINDS = (
    "student_it_documentation",
    "institutional_confirmation",
    "edu_registration",
    "dns_mx",
    "website_match",
    "other",
)
EVENT_TYPES = (
    "discovered",
    "review_started",
    "approved",
    "rejected",
    "reopened",
    "retired",
    "revoked",
    "association_proposed",
    "association_approved",
    "association_removed",
    "association_revoked",
    "evidence_added",
    "subdomains_changed",
    "verifications_suspended",
    "verifications_restored",
    "verification_restored",
    "verification_cleared",
)
MIGRATION_ROLE = "migration"

DOMAIN_TRANSITION_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$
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
    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (
        ('discovered', 'pending_review'), ('pending_review', 'approved'),
        ('pending_review', 'rejected'), ('rejected', 'pending_review'),
        ('approved', 'retired'), ('approved', 'revoked')
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status
                || ' is not allowed',
            ERRCODE = 'check_violation';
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
ASSOCIATION_CHECK_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_domain_association_check() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (
            ('proposed', 'approved'), ('proposed', 'removed'),
            ('approved', 'removed'), ('approved', 'revoked')
        ) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'domain association status ' || OLD.status || ' -> ' || NEW.status
                    || ' is not allowed',
                ERRCODE = 'check_violation';
        END IF;
        IF OLD.status <> 'proposed' AND (NEW.scope IS DISTINCT FROM OLD.scope
                OR NEW.group_id IS DISTINCT FROM OLD.group_id) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'a reviewed domain association keeps its scope and group',
                ERRCODE = 'check_violation';
        END IF;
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
READ_ONLY_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_reject_write() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is read-only (' || TG_OP || ' rejected)',
        ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql
"""
TRIGGERS = {
    "email_domains_transition": (
        "CREATE TRIGGER email_domains_transition BEFORE INSERT OR UPDATE ON email_domains "
        "FOR EACH ROW EXECUTE FUNCTION unibridge_email_domain_transition()"
    ),
    "email_domain_institutions_check": (
        "CREATE TRIGGER email_domain_institutions_check BEFORE INSERT OR UPDATE "
        "ON email_domain_institutions "
        "FOR EACH ROW EXECUTE FUNCTION unibridge_domain_association_check()"
    ),
    "email_domain_evidence_append_only": (
        "CREATE TRIGGER email_domain_evidence_append_only BEFORE UPDATE OR DELETE "
        "ON email_domain_evidence FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
    ),
    "email_domain_events_append_only": (
        "CREATE TRIGGER email_domain_events_append_only BEFORE UPDATE OR DELETE "
        "ON email_domain_events FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
    ),
}
LEGACY_TRIGGER = (
    "CREATE TRIGGER legacy_university_email_domains_read_only "
    "BEFORE INSERT OR UPDATE OR DELETE ON legacy_university_email_domains "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_reject_write()"
)
# Renamed with the table so names match the model (and a future drop is unambiguous).
LEGACY_NAMES = {
    "pk_university_email_domains": "pk_legacy_university_email_domains",
    "uq_university_email_domains_domain": "uq_legacy_university_email_domains_domain",
    "fk_university_email_domains_university_id_universities": (
        "fk_legacy_university_email_domains_university_id_universities"
    ),
}
LEGACY_INDEX = ("ix_university_email_domains_university_id", "ix_legacy_university_email_domains_university_id")
# PostgreSQL 18 names NOT NULL constraints after the table; earlier versions don't list them.
LEGACY_COLUMNS = ("id", "university_id", "domain", "allow_subdomains", "created_at")


def _enum(values: tuple[str, ...], name: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=40)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _rename_legacy(old_table: str, new_table: str, forward: bool) -> None:
    op.rename_table(old_table, new_table)
    names = LEGACY_NAMES.items() if forward else ((n, o) for o, n in LEGACY_NAMES.items())
    for old, new in names:
        op.execute(f'ALTER TABLE {new_table} RENAME CONSTRAINT "{old}" TO "{new}"')
    old_index, new_index = LEGACY_INDEX if forward else LEGACY_INDEX[::-1]
    op.execute(f'ALTER INDEX "{old_index}" RENAME TO "{new_index}"')
    for column in LEGACY_COLUMNS:
        op.execute(
            f"""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_constraint
                           WHERE conname = '{old_table}_{column}_not_null'
                             AND conrelid = '{new_table}'::regclass) THEN
                    ALTER TABLE {new_table}
                        RENAME CONSTRAINT "{old_table}_{column}_not_null"
                        TO "{new_table}_{column}_not_null";
                END IF;
            END $$
            """
        )


def upgrade() -> None:
    conn = op.get_bind()
    malformed = conn.scalar(
        sa.text("SELECT count(*) FROM university_email_domains WHERE domain !~ :pattern"),
        {"pattern": DOMAIN_FORMAT},
    )
    if malformed:
        raise RuntimeError(
            f"{malformed} rows in university_email_domains aren't lower-case domains; fix them "
            "before upgrading (nothing has been changed)."
        )

    op.execute(DOMAIN_TRANSITION_FUNCTION)
    op.execute(ASSOCIATION_CHECK_FUNCTION)
    op.execute(READ_ONLY_FUNCTION)

    op.create_table(
        "email_domains",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("domain", sa.String(length=253), nullable=False),
        sa.Column("status", _enum(DOMAIN_STATUSES, "email_domain_status"), nullable=False),
        sa.Column("allow_subdomains", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("source", _enum(DOMAIN_SOURCES, "email_domain_source"), nullable=False),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status_changed_by_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("import_run_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(f"domain ~ '{DOMAIN_FORMAT}'", name=op.f("ck_email_domains_domain_format")),
        sa.CheckConstraint(_in("source", DOMAIN_SOURCES), name=op.f("ck_email_domains_email_domain_source")),
        sa.CheckConstraint(
            "status <> 'approved' OR approved_at IS NOT NULL", name=op.f("ck_email_domains_approved_has_date")
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR status_reason IS NOT NULL",
            name=op.f("ck_email_domains_rejected_has_reason"),
        ),
        sa.CheckConstraint(
            "status <> 'retired' OR retired_at IS NOT NULL", name=op.f("ck_email_domains_retired_has_date")
        ),
        sa.CheckConstraint(
            "status <> 'revoked' OR (revoked_at IS NOT NULL AND status_reason IS NOT NULL)",
            name=op.f("ck_email_domains_revoked_has_date_and_reason"),
        ),
        sa.CheckConstraint(_in("status", DOMAIN_STATUSES), name=op.f("ck_email_domains_email_domain_status")),
        sa.ForeignKeyConstraint(
            ["approved_by_id"], ["users.id"], name=op.f("fk_email_domains_approved_by_id_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["import_run_id"],
            ["directory_import_runs.id"],
            name=op.f("fk_email_domains_import_run_id_directory_import_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["status_changed_by_id"],
            ["users.id"],
            name=op.f("fk_email_domains_status_changed_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_domains")),
    )
    op.create_index(op.f("ix_email_domains_status"), "email_domains", ["status"], unique=False)
    op.create_index(
        "uq_email_domains_live_domain",
        "email_domains",
        ["domain"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('retired', 'revoked')"),
    )

    op.create_table(
        "email_domain_institutions",
        sa.Column("domain_id", sa.Uuid(), nullable=False),
        sa.Column("university_id", sa.Uuid(), nullable=False),
        sa.Column("scope", _enum(SCOPES, "domain_association_scope"), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=True),
        sa.Column("status", _enum(ASSOCIATION_STATUSES, "domain_association_status"), nullable=False),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "scope = 'institution' OR group_id IS NOT NULL",
            name=op.f("ck_email_domain_institutions_shared_has_group"),
        ),
        sa.CheckConstraint(_in("scope", SCOPES), name=op.f("ck_email_domain_institutions_domain_association_scope")),
        sa.CheckConstraint(
            "status <> 'approved' OR approved_at IS NOT NULL",
            name=op.f("ck_email_domain_institutions_approved_has_date"),
        ),
        sa.CheckConstraint(
            "status <> 'revoked' OR status_reason IS NOT NULL",
            name=op.f("ck_email_domain_institutions_revoked_has_reason"),
        ),
        sa.CheckConstraint(
            _in("status", ASSOCIATION_STATUSES),
            name=op.f("ck_email_domain_institutions_domain_association_status"),
        ),
        sa.CheckConstraint(
            "status NOT IN ('removed', 'revoked') OR ended_at IS NOT NULL",
            name=op.f("ck_email_domain_institutions_ended_has_date"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_id"],
            ["users.id"],
            name=op.f("fk_email_domain_institutions_approved_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_email_domain_institutions_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["domain_id"],
            ["email_domains.id"],
            name=op.f("fk_email_domain_institutions_domain_id_email_domains"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["institution_groups.id"],
            name=op.f("fk_email_domain_institutions_group_id_institution_groups"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["university_id"],
            ["universities.id"],
            name=op.f("fk_email_domain_institutions_university_id_universities"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("domain_id", "university_id", name=op.f("pk_email_domain_institutions")),
    )
    op.create_index(
        "ix_email_domain_institutions_approved_university",
        "email_domain_institutions",
        ["university_id"],
        unique=False,
        postgresql_where=sa.text("status = 'approved'"),
    )
    op.create_index(
        "uq_email_domain_institutions_single_institution",
        "email_domain_institutions",
        ["domain_id"],
        unique=True,
        postgresql_where=sa.text("scope = 'institution' AND status = 'approved'"),
    )

    op.create_table(
        "email_domain_evidence",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("domain_id", sa.Uuid(), nullable=False),
        sa.Column("university_id", sa.Uuid(), nullable=True),
        sa.Column("group_id", sa.Uuid(), nullable=True),
        sa.Column("kind", _enum(EVIDENCE_KINDS, "domain_evidence_kind"), nullable=False),
        sa.Column(
            "qualifies",
            sa.Boolean(),
            sa.Computed(
                "kind IN ('student_it_documentation', 'institutional_confirmation')", persisted=True
            ),
            nullable=False,
        ),
        sa.Column("reference", sa.String(length=500), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.String(length=2000), nullable=True),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("added_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(_in("kind", EVIDENCE_KINDS), name=op.f("ck_email_domain_evidence_domain_evidence_kind")),
        sa.CheckConstraint(
            "university_id IS NULL OR group_id IS NULL", name=op.f("ck_email_domain_evidence_one_subject")
        ),
        sa.ForeignKeyConstraint(
            ["domain_id"],
            ["email_domains.id"],
            name=op.f("fk_email_domain_evidence_domain_id_email_domains"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["institution_groups.id"],
            name=op.f("fk_email_domain_evidence_group_id_institution_groups"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["email_domain_evidence.id"],
            name=op.f("fk_email_domain_evidence_supersedes_id_email_domain_evidence"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["university_id"],
            ["universities.id"],
            name=op.f("fk_email_domain_evidence_university_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_domain_evidence")),
    )
    op.create_index(
        op.f("ix_email_domain_evidence_domain_id"), "email_domain_evidence", ["domain_id"], unique=False
    )

    op.create_table(
        "email_domain_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("domain_id", sa.Uuid(), nullable=False),
        sa.Column("university_id", sa.Uuid(), nullable=True),
        sa.Column("event", _enum(EVENT_TYPES, "domain_event_type"), nullable=False),
        sa.Column("from_status", sa.String(length=40), nullable=True),
        sa.Column("to_status", sa.String(length=40), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("affected_count", sa.Integer(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role", sa.String(length=20), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(_in("event", EVENT_TYPES), name=op.f("ck_email_domain_events_domain_event_type")),
        sa.ForeignKeyConstraint(
            ["domain_id"],
            ["email_domains.id"],
            name=op.f("fk_email_domain_events_domain_id_email_domains"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["university_id"],
            ["universities.id"],
            name=op.f("fk_email_domain_events_university_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_domain_events")),
    )
    op.create_index(
        "ix_email_domain_events_domain_created",
        "email_domain_events",
        ["domain_id", "created_at"],
        unique=False,
    )
    for statement in TRIGGERS.values():
        op.execute(statement)

    # --- Copy existing domains as unreviewed legacy candidates (PD-15) -----------------------
    op.execute(
        """
        INSERT INTO email_domains (id, domain, status, allow_subdomains, source, created_at)
        SELECT id, domain, 'pending_review', allow_subdomains, 'legacy', created_at
        FROM university_email_domains
        """
    )
    op.execute(
        """
        INSERT INTO email_domain_institutions (domain_id, university_id, scope, status, created_at)
        SELECT id, university_id, 'institution', 'proposed', created_at
        FROM university_email_domains
        """
    )
    op.execute(
        f"""
        INSERT INTO email_domain_events
            (domain_id, university_id, event, to_status, reason, actor_role)
        SELECT id, university_id, 'discovered', 'pending_review',
               'Copied from the pre-D2 domain list: unreviewed, not trusted until approved',
               '{MIGRATION_ROLE}'
        FROM university_email_domains
        """
    )

    _rename_legacy("university_email_domains", "legacy_university_email_domains", forward=True)
    op.execute(LEGACY_TRIGGER)


def downgrade() -> None:
    conn = op.get_bind()
    checks = {
        "reviewed domains (rejected, retired or revoked)": (
            "SELECT count(*) FROM email_domains WHERE status IN ('rejected', 'retired', 'revoked')"
        ),
        "ended associations (removed or revoked)": (
            "SELECT count(*) FROM email_domain_institutions WHERE status IN ('removed', 'revoked')"
        ),
        "domains added by staff, imports or member requests": (
            "SELECT count(*) FROM email_domains "
            "WHERE source IN ('ipeds_website', 'staff', 'member_request')"
        ),
        "evidence rows": "SELECT count(*) FROM email_domain_evidence",
        "review events": (
            "SELECT count(*) FROM email_domain_events "
            "WHERE actor_role IS DISTINCT FROM 'migration' AND actor_role IS DISTINCT FROM 'seed'"
        ),
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in checks.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0007: restoring the pre-D2 domain list would lose review "
            "decisions or history, or re-trust reviewed domains ("
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "). Roll forward instead."
        )

    op.execute("DROP TRIGGER IF EXISTS legacy_university_email_domains_read_only ON legacy_university_email_domains")
    _rename_legacy("legacy_university_email_domains", "university_email_domains", forward=False)
    for name in TRIGGERS:
        table = {
            "email_domains_transition": "email_domains",
            "email_domain_institutions_check": "email_domain_institutions",
            "email_domain_evidence_append_only": "email_domain_evidence",
            "email_domain_events_append_only": "email_domain_events",
        }[name]
        op.execute(f"DROP TRIGGER IF EXISTS {name} ON {table}")
    op.drop_index("ix_email_domain_events_domain_created", table_name="email_domain_events")
    op.drop_table("email_domain_events")
    op.drop_index(op.f("ix_email_domain_evidence_domain_id"), table_name="email_domain_evidence")
    op.drop_table("email_domain_evidence")
    op.drop_index("uq_email_domain_institutions_single_institution", table_name="email_domain_institutions")
    op.drop_index("ix_email_domain_institutions_approved_university", table_name="email_domain_institutions")
    op.drop_table("email_domain_institutions")
    op.drop_index("uq_email_domains_live_domain", table_name="email_domains")
    op.drop_index(op.f("ix_email_domains_status"), table_name="email_domains")
    op.drop_table("email_domains")
    op.execute("DROP FUNCTION IF EXISTS unibridge_reject_write()")
    op.execute("DROP FUNCTION IF EXISTS unibridge_domain_association_check()")
    op.execute("DROP FUNCTION IF EXISTS unibridge_email_domain_transition()")
