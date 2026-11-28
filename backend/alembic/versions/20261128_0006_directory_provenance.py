"""directory provenance: institution groups, import runs, UNITID, publication state

D2 (UNIBRIDGE_D2_SCHEMA_PROPOSAL.md §1-2):

* ``directory_import_runs`` / ``directory_import_changes``: every staff-run import of an official
  release, with the previous values of every row it changed (reversible). One applied run per
  file checksum (partial unique index).
* ``institution_groups``: multi-campus systems and community-college districts, never listed as
  institutions.
* ``universities`` gains the stable IPEDS ``ipeds_unitid`` (unique), OPEID, level, control,
  degree-granting, aliases (added to ``search_vector``), group, operating status (closed/merged),
  and its approval state: ``publication_status`` with source validation. ``is_active`` stays the
  flag every read uses (D2-1), kept consistent by a CHECK: only a published record is active.

Backfill: active rows are ``published`` (since their creation), inactive member suggestions are
``draft``, other inactive rows ``withdrawn``. Nothing is deleted or changed otherwise. The upgrade
stops, with an explanation, if an active ``official`` record has no validated source.

Downgrade refuses if anything here holds data the old schema can't keep (import runs, groups,
UNITIDs, validations, closures or merges), so nothing is silently lost.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-28 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_SEARCH_VECTOR = (
    "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(short_name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(city, '')), 'B') || "
    "setweight(to_tsvector('english', coalesce(state, '')), 'B')"
)
NEW_SEARCH_VECTOR = (
    "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(short_name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(aliases, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(city, '')), 'B') || "
    "setweight(to_tsvector('english', coalesce(state, '')), 'B')"
)

UNIVERSITY_ENUMS = {
    "institution_level": ("institution_level", ("four_year", "two_year", "less_than_two_year")),
    "control": ("institution_control", ("public", "private_nonprofit", "private_for_profit")),
    "operating_status": ("operating_status", ("open", "closed", "merged")),
    "publication_status": ("publication_status", ("draft", "published", "withdrawn")),
}
UNIVERSITY_CHECKS = {
    "ipeds_unitid_positive": "ipeds_unitid IS NULL OR ipeds_unitid > 0",
    "opeid_format": "opeid IS NULL OR opeid ~ '^[0-9]{6,8}$'",
    "closed_has_date": "operating_status <> 'closed' OR closed_on IS NOT NULL",
    "merged_has_successor": "operating_status <> 'merged' OR merged_into_id IS NOT NULL",
    "not_merged_into_self": "merged_into_id IS NULL OR merged_into_id <> id",
    "active_is_published": "NOT is_active OR publication_status = 'published'",
    "published_has_date": "publication_status <> 'published' OR published_at IS NOT NULL",
    "official_published_is_validated": (
        "data_source <> 'official' OR publication_status <> 'published' "
        "OR (source_release IS NOT NULL AND source_validated_at IS NOT NULL)"
    ),
}
NEW_UNIVERSITY_COLUMNS = (
    "import_run_id",
    "source_imported_at",
    "source_release",
    "source_validated_by_id",
    "source_validated_at",
    "published_at",
    "publication_status",
    "merged_into_id",
    "closed_on",
    "operating_status",
    "group_id",
    "aliases",
    "is_degree_granting",
    "control",
    "institution_level",
    "opeid",
    "ipeds_unitid",
)


def _enum(values: tuple[str, ...], name: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=40)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _rebuild_search_vector(expression: str) -> None:
    op.drop_index("ix_universities_search_vector", table_name="universities")
    op.drop_column("universities", "search_vector")
    op.add_column(
        "universities",
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed(expression, persisted=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_universities_search_vector",
        "universities",
        ["search_vector"],
        unique=False,
        postgresql_using="gin",
    )


def upgrade() -> None:
    op.create_table(
        "directory_import_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source", _enum(("ipeds_hd", "ipeds_completions"), "import_source"), nullable=False),
        sa.Column("release", sa.String(length=40), nullable=False),
        sa.Column("file_name", sa.String(length=200), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("row_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("dry_run", sa.Boolean(), nullable=False),
        sa.Column(
            "status",
            _enum(("running", "applied", "failed", "rolled_back", "dry_run"), "import_run_status"),
            server_default="running",
            nullable=False,
        ),
        sa.Column("started_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rolled_back_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rolled_back_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "counts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "dry_run = (status = 'dry_run')", name=op.f("ck_directory_import_runs_dry_run_matches_status")
        ),
        sa.CheckConstraint(
            "file_sha256 ~ '^[0-9a-f]{64}$'", name=op.f("ck_directory_import_runs_file_sha256_hex")
        ),
        sa.CheckConstraint(
            _in("source", ("ipeds_hd", "ipeds_completions")),
            name=op.f("ck_directory_import_runs_import_source"),
        ),
        sa.CheckConstraint(
            "status <> 'rolled_back' OR rolled_back_at IS NOT NULL",
            name=op.f("ck_directory_import_runs_rolled_back_has_date"),
        ),
        sa.CheckConstraint(
            "status = 'running' OR finished_at IS NOT NULL",
            name=op.f("ck_directory_import_runs_finished_has_date"),
        ),
        sa.CheckConstraint(
            _in("status", ("running", "applied", "failed", "rolled_back", "dry_run")),
            name=op.f("ck_directory_import_runs_import_run_status"),
        ),
        sa.CheckConstraint("row_count >= 0", name=op.f("ck_directory_import_runs_row_count_non_negative")),
        sa.ForeignKeyConstraint(
            ["rolled_back_by_id"],
            ["users.id"],
            name=op.f("fk_directory_import_runs_rolled_back_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["started_by_id"],
            ["users.id"],
            name=op.f("fk_directory_import_runs_started_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_directory_import_runs")),
    )
    op.create_index(
        "ix_directory_import_runs_source_started",
        "directory_import_runs",
        ["source", "started_at"],
        unique=False,
    )
    op.create_index(
        "uq_directory_import_runs_applied_file",
        "directory_import_runs",
        ["source", "file_sha256"],
        unique=True,
        postgresql_where=sa.text("status = 'applied'"),
    )

    actions = ("insert", "update", "close", "merge", "discover")
    entities = ("university", "institution_group", "email_domain", "email_domain_institution")
    op.create_table(
        "directory_import_changes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("entity_type", _enum(entities, "import_entity_type"), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("action", _enum(actions, "import_action"), nullable=False),
        sa.Column("previous", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("current", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "(action = 'insert' OR action = 'discover') = (previous IS NULL)",
            name=op.f("ck_directory_import_changes_previous_unless_new"),
        ),
        sa.CheckConstraint(_in("action", actions), name=op.f("ck_directory_import_changes_import_action")),
        sa.CheckConstraint(
            _in("entity_type", entities), name=op.f("ck_directory_import_changes_import_entity_type")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["directory_import_runs.id"],
            name=op.f("fk_directory_import_changes_run_id_directory_import_runs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_directory_import_changes")),
    )
    op.create_index(
        "ix_directory_import_changes_entity",
        "directory_import_changes",
        ["entity_type", "entity_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_directory_import_changes_run_id"), "directory_import_changes", ["run_id"], unique=False
    )

    data_sources = ("demo_seed", "official", "admin", "user_submitted")
    op.create_table(
        "institution_groups",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", _enum(("system", "district"), "institution_group_kind"), nullable=False),
        sa.Column("ipeds_system_code", sa.String(length=10), nullable=True),
        sa.Column(
            "data_source", _enum(data_sources, "data_source"), server_default="admin", nullable=False
        ),
        sa.Column("source_release", sa.String(length=40), nullable=True),
        sa.Column("import_run_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(_in("data_source", data_sources), name=op.f("ck_institution_groups_data_source")),
        sa.CheckConstraint(
            _in("kind", ("system", "district")), name=op.f("ck_institution_groups_institution_group_kind")
        ),
        sa.ForeignKeyConstraint(
            ["import_run_id"],
            ["directory_import_runs.id"],
            name=op.f("fk_institution_groups_import_run_id_directory_import_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_institution_groups")),
        sa.UniqueConstraint("ipeds_system_code", name=op.f("uq_institution_groups_ipeds_system_code")),
    )

    # --- universities ------------------------------------------------------------------------
    conn = op.get_bind()
    unvalidated = conn.scalar(
        sa.text("SELECT count(*) FROM universities WHERE is_active AND data_source = 'official'")
    )
    if unvalidated:
        raise RuntimeError(
            f"{unvalidated} active 'official' universities have no validated source, which D2 "
            "requires before publication. Deactivate them (or mark their source) first."
        )

    op.add_column("universities", sa.Column("ipeds_unitid", sa.Integer(), nullable=True))
    op.add_column("universities", sa.Column("opeid", sa.String(length=8), nullable=True))
    for column in ("institution_level", "control"):
        name, values = UNIVERSITY_ENUMS[column]
        op.add_column("universities", sa.Column(column, _enum(values, name), nullable=True))
    op.add_column("universities", sa.Column("is_degree_granting", sa.Boolean(), nullable=True))
    op.add_column("universities", sa.Column("aliases", sa.Text(), nullable=True))
    op.add_column("universities", sa.Column("group_id", sa.Uuid(), nullable=True))
    op.add_column(
        "universities",
        sa.Column(
            "operating_status",
            _enum(UNIVERSITY_ENUMS["operating_status"][1], "operating_status"),
            server_default="open",
            nullable=False,
        ),
    )
    op.add_column("universities", sa.Column("closed_on", sa.Date(), nullable=True))
    op.add_column("universities", sa.Column("merged_into_id", sa.Uuid(), nullable=True))
    op.add_column(
        "universities",
        sa.Column(
            "publication_status",
            _enum(UNIVERSITY_ENUMS["publication_status"][1], "publication_status"),
            server_default="draft",
            nullable=False,
        ),
    )
    op.add_column("universities", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "universities", sa.Column("source_validated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("universities", sa.Column("source_validated_by_id", sa.Uuid(), nullable=True))
    op.add_column("universities", sa.Column("source_release", sa.String(length=40), nullable=True))
    op.add_column(
        "universities", sa.Column("source_imported_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("universities", sa.Column("import_run_id", sa.Uuid(), nullable=True))

    # Publication state from what exists today (no other column changes).
    op.execute(
        """
        UPDATE universities SET
            publication_status = CASE
                WHEN is_active THEN 'published'
                WHEN data_source = 'user_submitted' THEN 'draft'
                ELSE 'withdrawn'
            END,
            published_at = CASE WHEN is_active THEN created_at END
        """
    )

    for column, (name, values) in UNIVERSITY_ENUMS.items():
        op.create_check_constraint(op.f(f"ck_universities_{name}"), "universities", _in(column, values))
    for name, condition in UNIVERSITY_CHECKS.items():
        op.create_check_constraint(op.f(f"ck_universities_{name}"), "universities", condition)
    op.create_index(op.f("ix_universities_group_id"), "universities", ["group_id"], unique=False)
    op.create_unique_constraint(op.f("uq_universities_ipeds_unitid"), "universities", ["ipeds_unitid"])
    op.create_foreign_key(
        op.f("fk_universities_source_validated_by_id_users"),
        "universities",
        "users",
        ["source_validated_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_universities_merged_into_id_universities"),
        "universities",
        "universities",
        ["merged_into_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_universities_group_id_institution_groups"),
        "universities",
        "institution_groups",
        ["group_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_universities_import_run_id_directory_import_runs"),
        "universities",
        "directory_import_runs",
        ["import_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    _rebuild_search_vector(NEW_SEARCH_VECTOR)


def downgrade() -> None:
    conn = op.get_bind()
    held = {
        "import runs": "SELECT count(*) FROM directory_import_runs",
        "institution groups": "SELECT count(*) FROM institution_groups",
        "universities with IPEDS identifiers, validations, groups, aliases, closures or merges": (
            "SELECT count(*) FROM universities WHERE ipeds_unitid IS NOT NULL OR opeid IS NOT NULL "
            "OR group_id IS NOT NULL OR aliases IS NOT NULL OR source_validated_at IS NOT NULL "
            "OR source_release IS NOT NULL OR operating_status <> 'open' "
            "OR merged_into_id IS NOT NULL OR institution_level IS NOT NULL OR control IS NOT NULL"
        ),
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in held.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0006: it would delete directory provenance ("
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "). Roll the imports back and clear these first."
        )

    _rebuild_search_vector(OLD_SEARCH_VECTOR)
    for name in (
        "fk_universities_import_run_id_directory_import_runs",
        "fk_universities_group_id_institution_groups",
        "fk_universities_merged_into_id_universities",
        "fk_universities_source_validated_by_id_users",
    ):
        op.drop_constraint(op.f(name), "universities", type_="foreignkey")
    op.drop_constraint(op.f("uq_universities_ipeds_unitid"), "universities", type_="unique")
    op.drop_index(op.f("ix_universities_group_id"), table_name="universities")
    for name in UNIVERSITY_CHECKS:
        op.drop_constraint(op.f(f"ck_universities_{name}"), "universities", type_="check")
    for name, _ in UNIVERSITY_ENUMS.values():
        op.drop_constraint(op.f(f"ck_universities_{name}"), "universities", type_="check")
    for column in NEW_UNIVERSITY_COLUMNS:
        op.drop_column("universities", column)
    op.drop_table("institution_groups")
    op.drop_index(op.f("ix_directory_import_changes_run_id"), table_name="directory_import_changes")
    op.drop_index("ix_directory_import_changes_entity", table_name="directory_import_changes")
    op.drop_table("directory_import_changes")
    op.drop_index("uq_directory_import_runs_applied_file", table_name="directory_import_runs")
    op.drop_index("ix_directory_import_runs_source_started", table_name="directory_import_runs")
    op.drop_table("directory_import_runs")
