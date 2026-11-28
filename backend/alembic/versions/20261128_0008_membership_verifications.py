"""membership verifications: history, current-claim trust state, request scoping

D2 (UNIBRIDGE_D2_SCHEMA_PROPOSAL.md §7, PD-4/13/15, D2-3/4):

* ``membership_verifications``: every verification event (history). The membership row stays
  the single current claim; ``current_verification_id`` points at its record.
* ``university_memberships`` gains ``verification_state`` (trusted / pending_domain_review /
  suspended) and ``verification_scope`` (institution / shared / legacy_unreviewed), paired with
  ``verified_at`` by CHECKs. Only ``trusted`` grants anything (``app.services.trust``).
* ``verification_requests`` gains the exact domain/association checked at start, re-checked at
  confirmation.

Backfill (PD-15, D2-3): each verified membership gets a ``legacy_backfill`` record that keeps
its ``verified_at``, domain, keyed hash and expiry exactly, linked to the copied legacy domain
where one matches, with ``state = pending_domain_review``. The membership's claim is marked
``pending_domain_review`` / ``legacy_unreviewed``: preserved, **not** trusted. Trust comes back
per verification, only when its domain and association are approved and every D2-3 condition
holds (``domains.restore_historical_verifications``); otherwise the member verifies again.
No existing column is changed and nothing is deleted.

Downgrade refuses whenever dropping the history would lose verification records written since
(code-flow verifications), or the old schema would re-trust a claim that was suspended, needs a
fresh verification, or rests on a domain or association that was reviewed and ended.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-28 12:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPES = ("institution", "shared", "legacy_unreviewed")
CLAIM_STATES = ("trusted", "pending_domain_review", "suspended")
RECORD_STATES = ("trusted", "pending_domain_review", "suspended", "cleared", "superseded")
REASONS = (
    "legacy_unreviewed",
    "domain_revoked",
    "association_revoked",
    "needs_fresh_verification",
    "staff_restored",
    "staff_cleared",
)
SOURCES = ("code_flow", "legacy_backfill")
ASSOCIATION_SCOPES = ("institution", "shared")


def _enum(values: tuple[str, ...], name: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=40)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    conn = op.get_bind()
    incomplete = conn.scalar(
        sa.text(
            "SELECT count(*) FROM university_memberships WHERE verified_at IS NOT NULL "
            "AND (verified_domain IS NULL OR verified_email_hash IS NULL)"
        )
    )
    if incomplete:
        raise RuntimeError(
            f"{incomplete} verified memberships have no recorded domain or address hash, so "
            "their history can't be preserved faithfully. Nothing has been changed."
        )

    op.create_table(
        "membership_verifications",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("university_id", sa.Uuid(), nullable=False),
        sa.Column("method", _enum(("institutional_email",), "verification_method"), nullable=False),
        sa.Column("domain", sa.String(length=253), nullable=False),
        sa.Column("email_domain_id", sa.Uuid(), nullable=True),
        sa.Column("scope", _enum(SCOPES, "verification_scope"), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=True),
        sa.Column("email_hash", sa.String(length=64), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state", _enum(RECORD_STATES, "verification_record_state"), nullable=False),
        sa.Column("state_reason", _enum(REASONS, "verification_state_reason"), nullable=True),
        sa.Column("state_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state_changed_by_id", sa.Uuid(), nullable=True),
        sa.Column("source", _enum(SOURCES, "verification_record_source"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            _in("method", ("institutional_email",)),
            name=op.f("ck_membership_verifications_verification_method"),
        ),
        sa.CheckConstraint(
            "scope <> 'shared' OR group_id IS NOT NULL",
            name=op.f("ck_membership_verifications_shared_has_group"),
        ),
        sa.CheckConstraint(_in("scope", SCOPES), name=op.f("ck_membership_verifications_verification_scope")),
        sa.CheckConstraint(
            _in("source", SOURCES), name=op.f("ck_membership_verifications_verification_record_source")
        ),
        sa.CheckConstraint(
            _in("state", RECORD_STATES), name=op.f("ck_membership_verifications_verification_record_state")
        ),
        sa.CheckConstraint(
            _in("state_reason", REASONS), name=op.f("ck_membership_verifications_verification_state_reason")
        ),
        sa.ForeignKeyConstraint(
            ["email_domain_id"],
            ["email_domains.id"],
            name=op.f("fk_membership_verifications_email_domain_id_email_domains"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["institution_groups.id"],
            name=op.f("fk_membership_verifications_group_id_institution_groups"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["state_changed_by_id"],
            ["users.id"],
            name=op.f("fk_membership_verifications_state_changed_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["university_id"],
            ["universities.id"],
            name=op.f("fk_membership_verifications_university_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "membership_id"],
            ["university_memberships.user_id", "university_memberships.id"],
            name="fk_membership_verifications_membership",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership_verifications")),
    )
    op.create_index(
        "ix_membership_verifications_live_domain",
        "membership_verifications",
        ["email_domain_id"],
        unique=False,
        postgresql_where=sa.text("state IN ('trusted', 'pending_domain_review')"),
    )
    op.create_index(
        "ix_membership_verifications_membership_verified",
        "membership_verifications",
        ["membership_id", "verified_at"],
        unique=False,
    )
    op.create_index(
        "ix_membership_verifications_review",
        "membership_verifications",
        ["state"],
        unique=False,
        postgresql_where=sa.text("state IN ('pending_domain_review', 'suspended')"),
    )
    op.create_index(
        op.f("ix_membership_verifications_user_id"), "membership_verifications", ["user_id"], unique=False
    )

    op.add_column(
        "university_memberships",
        sa.Column("verification_state", _enum(CLAIM_STATES, "verification_state"), nullable=True),
    )
    op.add_column(
        "university_memberships",
        sa.Column("verification_scope", _enum(SCOPES, "verification_scope"), nullable=True),
    )
    op.add_column("university_memberships", sa.Column("current_verification_id", sa.Uuid(), nullable=True))

    # --- Preserve every existing verification as unreviewed history (PD-15) -----------------
    op.execute(
        """
        INSERT INTO membership_verifications (
            user_id, membership_id, university_id, method, domain, email_domain_id, scope,
            email_hash, verified_at, expires_at, state, state_reason, source
        )
        SELECT m.user_id, m.id, m.university_id,
               coalesce(m.verification_method, 'institutional_email'), m.verified_domain,
               d.id, 'legacy_unreviewed', m.verified_email_hash, m.verified_at,
               m.verification_expires_at, 'pending_domain_review', 'legacy_unreviewed',
               'legacy_backfill'
        FROM university_memberships m
        LEFT JOIN LATERAL (
            SELECT ed.id FROM email_domains ed
            JOIN email_domain_institutions a
              ON a.domain_id = ed.id AND a.university_id = m.university_id
            WHERE m.verified_domain = ed.domain
               OR (ed.allow_subdomains AND m.verified_domain LIKE '%.' || ed.domain)
            ORDER BY length(ed.domain) DESC
            LIMIT 1
        ) d ON true
        WHERE m.verified_at IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE university_memberships m SET
            verification_state = 'pending_domain_review',
            verification_scope = 'legacy_unreviewed',
            current_verification_id = v.id
        FROM membership_verifications v
        WHERE v.membership_id = m.id AND v.source = 'legacy_backfill'
        """
    )

    op.create_check_constraint(
        op.f("ck_university_memberships_verification_state"),
        "university_memberships",
        _in("verification_state", CLAIM_STATES),
    )
    op.create_check_constraint(
        op.f("ck_university_memberships_verification_scope"),
        "university_memberships",
        _in("verification_scope", SCOPES),
    )
    op.create_check_constraint(
        op.f("ck_university_memberships_verification_state_paired"),
        "university_memberships",
        "(verified_at IS NULL) = (verification_state IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_university_memberships_verification_scope_paired"),
        "university_memberships",
        "(verification_state IS NULL) = (verification_scope IS NULL)",
    )
    op.create_index(
        "ix_university_memberships_verification_review",
        "university_memberships",
        ["verification_state"],
        unique=False,
        postgresql_where=sa.text("verification_state IN ('pending_domain_review', 'suspended')"),
    )
    op.create_foreign_key(
        "fk_university_memberships_current_verification",
        "university_memberships",
        "membership_verifications",
        ["current_verification_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("verification_requests", sa.Column("email_domain_id", sa.Uuid(), nullable=True))
    op.add_column(
        "verification_requests",
        sa.Column("scope", _enum(ASSOCIATION_SCOPES, "domain_association_scope"), nullable=True),
    )
    op.add_column("verification_requests", sa.Column("group_id", sa.Uuid(), nullable=True))
    op.create_check_constraint(
        op.f("ck_verification_requests_domain_association_scope"),
        "verification_requests",
        _in("scope", ASSOCIATION_SCOPES),
    )
    op.create_foreign_key(
        op.f("fk_verification_requests_email_domain_id_email_domains"),
        "verification_requests",
        "email_domains",
        ["email_domain_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_verification_requests_group_id_institution_groups"),
        "verification_requests",
        "institution_groups",
        ["group_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    conn = op.get_bind()
    checks = {
        "verification records written since the upgrade": (
            "SELECT count(*) FROM membership_verifications WHERE source <> 'legacy_backfill'"
        ),
        "suspended, cleared or superseded verifications": (
            "SELECT count(*) FROM membership_verifications "
            "WHERE state IN ('suspended', 'cleared', 'superseded')"
        ),
        "verifications that need a fresh verification": (
            "SELECT count(*) FROM membership_verifications "
            "WHERE state_reason = 'needs_fresh_verification'"
        ),
        "memberships with a suspended claim": (
            "SELECT count(*) FROM university_memberships WHERE verification_state = 'suspended'"
        ),
        "verifications on a reviewed-and-ended domain or association": (
            "SELECT count(*) FROM membership_verifications v "
            "JOIN email_domains d ON d.id = v.email_domain_id "
            "LEFT JOIN email_domain_institutions a "
            "  ON a.domain_id = d.id AND a.university_id = v.university_id "
            "WHERE d.status IN ('rejected', 'retired', 'revoked') "
            "   OR a.status IN ('removed', 'revoked')"
        ),
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in checks.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0008: it would delete verification history or re-trust "
            "claims that were reviewed ("
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "). Roll forward instead."
        )

    op.drop_constraint(
        op.f("fk_verification_requests_group_id_institution_groups"), "verification_requests", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("fk_verification_requests_email_domain_id_email_domains"),
        "verification_requests",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("ck_verification_requests_domain_association_scope"), "verification_requests", type_="check"
    )
    op.drop_column("verification_requests", "group_id")
    op.drop_column("verification_requests", "scope")
    op.drop_column("verification_requests", "email_domain_id")

    op.drop_constraint("fk_university_memberships_current_verification", "university_memberships", type_="foreignkey")
    op.drop_index("ix_university_memberships_verification_review", table_name="university_memberships")
    for name in (
        "verification_scope_paired",
        "verification_state_paired",
        "verification_scope",
        "verification_state",
    ):
        op.drop_constraint(op.f(f"ck_university_memberships_{name}"), "university_memberships", type_="check")
    op.drop_column("university_memberships", "current_verification_id")
    op.drop_column("university_memberships", "verification_scope")
    op.drop_column("university_memberships", "verification_state")

    op.drop_index(op.f("ix_membership_verifications_user_id"), table_name="membership_verifications")
    op.drop_index("ix_membership_verifications_review", table_name="membership_verifications")
    op.drop_index("ix_membership_verifications_membership_verified", table_name="membership_verifications")
    op.drop_index("ix_membership_verifications_live_domain", table_name="membership_verifications")
    op.drop_table("membership_verifications")
