"""review decisions and background import jobs

D5 review: ``directory_review_decisions`` holds an administrator's decision (accept or hold) for
each institution in an applied import's validation sample; validating the release needs every one.
``directory_import_jobs`` tracks an apply or a rollback running in the staff service's background.
Both are written only in an administrator's staff session: ``unibridge_directory_review_guard``
stamps the reviewer (on every write) and the requester (once) from that session, freezes what a
decision is about and a finished job, and refuses deletes. The staff role may select, insert and
update them; the public role nothing.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-05 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# --- Frozen copies (app.models.staff, app.db.privileges at 0019) ----------------------------
REVIEW_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_directory_review_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_actor uuid;\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',\n                            'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    SELECT a.user_id INTO v_actor FROM public.unibridge_staff_actor() a WHERE a.role = 'admin';\n    IF current_user <> 'unibridge_staff' OR v_actor IS NULL THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator reviews the institution directory',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'DELETE' THEN\n        RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ' rows are kept',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_TABLE_NAME = 'directory_review_decisions' THEN\n        IF TG_OP = 'UPDATE' AND (NEW.run_id, NEW.unitid, NEW.source_release)\n                IS DISTINCT FROM (OLD.run_id, OLD.unitid, OLD.source_release) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a review decision stays about its institution and release',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        NEW.reviewer_id := v_actor;\n        NEW.decided_at := pg_catalog.now();\n    ELSIF TG_OP = 'INSERT' THEN\n        NEW.requested_by_id := v_actor;\n    ELSE\n        IF OLD.status <> 'running' OR NEW.kind IS DISTINCT FROM OLD.kind\n                OR NEW.run_id IS DISTINCT FROM OLD.run_id\n                OR NEW.requested_by_id IS DISTINCT FROM OLD.requested_by_id\n                OR NEW.started_at IS DISTINCT FROM OLD.started_at THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a finished import job, and who requested it, don''t change',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$\n"
TRIGGERS = (
    "CREATE TRIGGER directory_review_decisions_guard BEFORE INSERT OR UPDATE OR DELETE ON directory_review_decisions FOR EACH ROW EXECUTE FUNCTION unibridge_directory_review_guard()",
    "CREATE TRIGGER directory_import_jobs_guard BEFORE INSERT OR UPDATE OR DELETE ON directory_import_jobs FOR EACH ROW EXECUTE FUNCTION unibridge_directory_review_guard()",
)
TABLES = ("directory_review_decisions", "directory_import_jobs")


def upgrade() -> None:
    op.create_table(
        "directory_import_jobs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("result_run_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=12), server_default="running", nullable=False),
        sa.Column("requested_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column(
            "result",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('apply', 'rollback')", name=op.f("ck_directory_import_jobs_kind_known")
        ),
        sa.CheckConstraint(
            "status = 'running' OR finished_at IS NOT NULL",
            name=op.f("ck_directory_import_jobs_finished_has_date"),
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'interrupted')",
            name=op.f("ck_directory_import_jobs_status_known"),
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"],
            ["users.id"],
            name=op.f("fk_directory_import_jobs_requested_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["result_run_id"],
            ["directory_import_runs.id"],
            name=op.f("fk_directory_import_jobs_result_run_id_directory_import_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["directory_import_runs.id"],
            name=op.f("fk_directory_import_jobs_run_id_directory_import_runs"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_directory_import_jobs")),
    )
    op.create_index(
        "uq_directory_import_jobs_running",
        "directory_import_jobs",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_table(
        "directory_review_decisions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("unitid", sa.Integer(), nullable=False),
        sa.Column("university_id", sa.Uuid(), nullable=True),
        sa.Column("source_release", sa.String(length=40), nullable=False),
        sa.Column("decision", sa.String(length=10), nullable=False),
        sa.Column("note", sa.String(length=1000), nullable=True),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "decision <> 'hold' OR note IS NOT NULL",
            name=op.f("ck_directory_review_decisions_hold_has_note"),
        ),
        sa.CheckConstraint(
            "decision IN ('accept', 'hold')",
            name=op.f("ck_directory_review_decisions_decision_known"),
        ),
        sa.CheckConstraint(
            "unitid > 0", name=op.f("ck_directory_review_decisions_unitid_positive")
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f("fk_directory_review_decisions_reviewer_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["directory_import_runs.id"],
            name=op.f("fk_directory_review_decisions_run_id_directory_import_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["university_id"],
            ["universities.id"],
            name=op.f("fk_directory_review_decisions_university_id_universities"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_directory_review_decisions")),
        sa.UniqueConstraint("run_id", "unitid", name="uq_directory_review_decisions_run_unitid"),
    )
    op.execute(REVIEW_GUARD_FUNCTION)
    op.execute(
        "REVOKE ALL ON FUNCTION unibridge_directory_review_guard() FROM PUBLIC, unibridge_app, "
        "unibridge_staff, unibridge_mailer, unibridge_maintenance"
    )
    for statement in TRIGGERS:
        op.execute(statement)
    for table in TABLES:
        op.execute(
            f"REVOKE ALL ON TABLE {table} FROM PUBLIC, unibridge_app, unibridge_staff, "
            "unibridge_mailer, unibridge_maintenance"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE {table} TO unibridge_staff")


def downgrade() -> None:
    conn = op.get_bind()
    if conn.scalar(sa.text("SELECT count(*) FROM directory_review_decisions")):
        raise RuntimeError("Refusing to downgrade 0019: it would delete recorded review decisions.")
    for table in TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_guard ON {table}")
    op.execute("DROP FUNCTION IF EXISTS unibridge_directory_review_guard()")
    op.drop_table("directory_review_decisions")
    op.drop_index(
        "uq_directory_import_jobs_running",
        table_name="directory_import_jobs",
        postgresql_where=sa.text("status = 'running'"),
    )
    op.drop_table("directory_import_jobs")
