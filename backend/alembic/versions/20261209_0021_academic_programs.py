"""academic programs (IPEDS Completions)

``university_programs`` holds the programs institutions reported to IPEDS Completions: one row per
institution, CIP 2020 code, award level and release, with the number of awards. Rows arrive as
drafts from an import run (``directory_import_runs``, source ``ipeds_completions``) and are
published only by an administrator with a fresh step-up, after every institution in the run's
validation sample has a reviewer decision and none of the row's institution says "hold"
(``unibridge_program_guard``, ``unibridge_program_publication_check``). A reviewed row keeps its
official values; a newer release withdraws older rows instead of overwriting them.

The institution guard's "latest decision is hold" rule now reads directory (HD) review decisions
only, so a program review never masks an institution hold.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-09 19:30:57.108394
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# --- Frozen copies (app.models.staff at 0021) -----------------------------------------------
PROGRAM_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_program_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',\n                            'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff'\n            OR NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                           WHERE a.role = 'admin') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator changes academic programs',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        IF NEW.publication_status <> 'draft' THEN\n            RAISE EXCEPTION USING MESSAGE = 'imported programs arrive as drafts',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF TG_OP = 'DELETE' THEN\n        IF OLD.publication_status <> 'draft' THEN\n            RAISE EXCEPTION USING MESSAGE = 'only unpublished program drafts are removed',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN OLD;\n    END IF;\n    IF OLD.publication_status <> 'draft'\n            AND (NEW.university_id, NEW.cip_code, NEW.cip_title, NEW.award_level,\n                 NEW.first_major_completions, NEW.second_major_completions, NEW.source_release,\n                 NEW.award_year, NEW.import_run_id)\n            IS DISTINCT FROM\n                (OLD.university_id, OLD.cip_code, OLD.cip_title, OLD.award_level,\n                 OLD.first_major_completions, OLD.second_major_completions, OLD.source_release,\n                 OLD.award_year, OLD.import_run_id) THEN\n        RAISE EXCEPTION USING MESSAGE = 'a reviewed program keeps its official values',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NEW.publication_status IS DISTINCT FROM OLD.publication_status THEN\n        IF NEW.publication_status = 'draft' THEN\n            RAISE EXCEPTION USING MESSAGE = 'a reviewed program never returns to draft',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                       WHERE a.role = 'admin' AND a.step_up) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator with a fresh step-up publishes or withdraws '\n                    || 'academic programs',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$\n"
PROGRAM_PUBLICATION_CHECK_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_program_publication_check() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',\n                            'unibridge_maintenance') THEN\n        RETURN NULL;\n    END IF;\n    IF EXISTS (\n        SELECT 1\n        FROM (SELECT DISTINCT n.import_run_id FROM new_rows n JOIN old_rows o ON o.id = n.id\n              WHERE n.publication_status = 'published'\n                AND o.publication_status = 'draft') p\n        JOIN public.directory_import_runs r ON r.id = p.import_run_id\n        WHERE r.source <> 'ipeds_completions' OR r.status <> 'applied'\n           OR pg_catalog.jsonb_typeof(r.counts -> 'validation_sample') IS DISTINCT FROM 'array'\n           OR pg_catalog.jsonb_array_length(r.counts -> 'validation_sample') = 0\n           OR EXISTS (\n                SELECT 1 FROM pg_catalog.jsonb_array_elements(r.counts -> 'validation_sample') s\n                WHERE NOT EXISTS (\n                    SELECT 1 FROM public.directory_review_decisions d\n                    WHERE d.run_id = r.id AND d.unitid = (s ->> 'unitid')::integer))) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'programs are published only after every sampled institution has a '\n                || 'reviewer decision',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF EXISTS (\n        SELECT 1 FROM new_rows n JOIN old_rows o ON o.id = n.id\n        JOIN public.universities u ON u.id = n.university_id\n        JOIN public.directory_review_decisions d\n          ON d.run_id = n.import_run_id AND d.unitid = u.ipeds_unitid\n        WHERE n.publication_status = 'published' AND o.publication_status = 'draft'\n          AND d.decision = 'hold') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a reviewer held this institution''s programs; record a new decision first',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NULL;\nEND;\n$$\n"
PROGRAM_TRIGGERS = (
    "CREATE TRIGGER university_programs_guard BEFORE INSERT OR UPDATE OR DELETE ON university_programs FOR EACH ROW EXECUTE FUNCTION unibridge_program_guard()",
    "CREATE TRIGGER university_programs_publication_check AFTER UPDATE ON university_programs REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows FOR EACH STATEMENT EXECUTE FUNCTION unibridge_program_publication_check()",
)
UNIVERSITY_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_university_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_sample jsonb;\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff' THEN\n        IF TG_OP <> 'INSERT' THEN\n            RAISE EXCEPTION USING MESSAGE = 'only staff change institution records',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF NEW.data_source <> 'user_submitted' OR NEW.is_active\n                OR NEW.publication_status = 'published' THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'members only suggest unpublished institutions',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    -- Stage D3: the staff credential alone changes nothing; an administrator's session does.\n    IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a WHERE a.role = 'admin') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator changes institution records',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF (TG_OP = 'DELETE')\n            OR (TG_OP = 'INSERT' AND (NEW.is_active OR NEW.publication_status = 'published'\n                OR NEW.publication_hold_reason IS NOT NULL))\n            OR (TG_OP = 'UPDATE' AND (NEW.is_active IS DISTINCT FROM OLD.is_active\n                OR NEW.publication_status IS DISTINCT FROM OLD.publication_status\n                OR NEW.publication_hold_reason IS DISTINCT FROM OLD.publication_hold_reason)) THEN\n        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                       WHERE a.role = 'admin' AND a.step_up) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator with a fresh step-up publishes, withdraws, '\n                    || 'holds or removes an institution',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    -- D5 review: an imported record's source counts as validated only once every institution in\n    -- its import's validation sample has a reviewer decision and every one decided as held is\n    -- still held; and an institution whose latest decision is \"hold\" is never published.\n    IF TG_OP = 'UPDATE' AND NEW.data_source = 'official' AND NEW.import_run_id IS NOT NULL\n            AND NEW.source_validated_at IS NOT NULL\n            AND NEW.source_validated_at IS DISTINCT FROM OLD.source_validated_at THEN\n        SELECT r.counts -> 'validation_sample' INTO v_sample\n          FROM public.directory_import_runs r WHERE r.id = NEW.import_run_id;\n        IF v_sample IS NULL OR pg_catalog.jsonb_typeof(v_sample) <> 'array'\n                OR pg_catalog.jsonb_array_length(v_sample) = 0\n                OR EXISTS (\n                    SELECT 1 FROM pg_catalog.jsonb_array_elements(v_sample) s\n                    WHERE NOT EXISTS (\n                        SELECT 1 FROM public.directory_review_decisions d\n                        WHERE d.run_id = NEW.import_run_id\n                          AND d.unitid = (s ->> 'unitid')::integer))\n                OR EXISTS (\n                    SELECT 1 FROM public.directory_review_decisions d\n                    JOIN public.universities u ON u.ipeds_unitid = d.unitid\n                    WHERE d.run_id = NEW.import_run_id AND d.decision = 'hold'\n                      AND u.publication_hold_reason IS NULL) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'an import is validated only after every sampled institution has a '\n                    || 'reviewer decision and every held one is still held',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    IF TG_OP <> 'DELETE' AND NEW.publication_status = 'published' AND NEW.ipeds_unitid IS NOT NULL\n            AND (TG_OP = 'INSERT' OR OLD.publication_status <> 'published')\n            AND (SELECT d.decision FROM public.directory_review_decisions d\n                 JOIN public.directory_import_runs r ON r.id = d.run_id\n                 WHERE d.unitid = NEW.ipeds_unitid AND r.source = 'ipeds_hd'\n                 ORDER BY d.decided_at DESC LIMIT 1) = 'hold' THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a reviewer decided to hold this institution; record a new decision first',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- A hold names who placed it (the authenticated administrator) and when; nobody edits that.\n    IF TG_OP <> 'DELETE' THEN\n        IF NEW.publication_hold_reason IS NULL THEN\n            NEW.publication_hold_by_id := NULL;\n            NEW.publication_hold_at := NULL;\n        ELSIF TG_OP = 'INSERT'\n                OR NEW.publication_hold_reason IS DISTINCT FROM OLD.publication_hold_reason THEN\n            NEW.publication_hold_by_id := (SELECT a.user_id FROM public.unibridge_staff_actor() a);\n            NEW.publication_hold_at := pg_catalog.now();\n        ELSE\n            NEW.publication_hold_by_id := OLD.publication_hold_by_id;\n            NEW.publication_hold_at := OLD.publication_hold_at;\n        END IF;\n    END IF;\n    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\nEND;\n$$\n"
OLD_UNIVERSITY_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_university_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_sample jsonb;\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff' THEN\n        IF TG_OP <> 'INSERT' THEN\n            RAISE EXCEPTION USING MESSAGE = 'only staff change institution records',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF NEW.data_source <> 'user_submitted' OR NEW.is_active\n                OR NEW.publication_status = 'published' THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'members only suggest unpublished institutions',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    -- Stage D3: the staff credential alone changes nothing; an administrator's session does.\n    IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a WHERE a.role = 'admin') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator changes institution records',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF (TG_OP = 'DELETE')\n            OR (TG_OP = 'INSERT' AND (NEW.is_active OR NEW.publication_status = 'published'\n                OR NEW.publication_hold_reason IS NOT NULL))\n            OR (TG_OP = 'UPDATE' AND (NEW.is_active IS DISTINCT FROM OLD.is_active\n                OR NEW.publication_status IS DISTINCT FROM OLD.publication_status\n                OR NEW.publication_hold_reason IS DISTINCT FROM OLD.publication_hold_reason)) THEN\n        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                       WHERE a.role = 'admin' AND a.step_up) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator with a fresh step-up publishes, withdraws, '\n                    || 'holds or removes an institution',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    -- D5 review: an imported record's source counts as validated only once every institution in\n    -- its import's validation sample has a reviewer decision and every one decided as held is\n    -- still held; and an institution whose latest decision is \"hold\" is never published.\n    IF TG_OP = 'UPDATE' AND NEW.data_source = 'official' AND NEW.import_run_id IS NOT NULL\n            AND NEW.source_validated_at IS NOT NULL\n            AND NEW.source_validated_at IS DISTINCT FROM OLD.source_validated_at THEN\n        SELECT r.counts -> 'validation_sample' INTO v_sample\n          FROM public.directory_import_runs r WHERE r.id = NEW.import_run_id;\n        IF v_sample IS NULL OR pg_catalog.jsonb_typeof(v_sample) <> 'array'\n                OR pg_catalog.jsonb_array_length(v_sample) = 0\n                OR EXISTS (\n                    SELECT 1 FROM pg_catalog.jsonb_array_elements(v_sample) s\n                    WHERE NOT EXISTS (\n                        SELECT 1 FROM public.directory_review_decisions d\n                        WHERE d.run_id = NEW.import_run_id\n                          AND d.unitid = (s ->> 'unitid')::integer))\n                OR EXISTS (\n                    SELECT 1 FROM public.directory_review_decisions d\n                    JOIN public.universities u ON u.ipeds_unitid = d.unitid\n                    WHERE d.run_id = NEW.import_run_id AND d.decision = 'hold'\n                      AND u.publication_hold_reason IS NULL) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'an import is validated only after every sampled institution has a '\n                    || 'reviewer decision and every held one is still held',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    IF TG_OP <> 'DELETE' AND NEW.publication_status = 'published' AND NEW.ipeds_unitid IS NOT NULL\n            AND (TG_OP = 'INSERT' OR OLD.publication_status <> 'published')\n            AND (SELECT d.decision FROM public.directory_review_decisions d\n                 WHERE d.unitid = NEW.ipeds_unitid\n                 ORDER BY d.decided_at DESC LIMIT 1) = 'hold' THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a reviewer decided to hold this institution; record a new decision first',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- A hold names who placed it (the authenticated administrator) and when; nobody edits that.\n    IF TG_OP <> 'DELETE' THEN\n        IF NEW.publication_hold_reason IS NULL THEN\n            NEW.publication_hold_by_id := NULL;\n            NEW.publication_hold_at := NULL;\n        ELSIF TG_OP = 'INSERT'\n                OR NEW.publication_hold_reason IS DISTINCT FROM OLD.publication_hold_reason THEN\n            NEW.publication_hold_by_id := (SELECT a.user_id FROM public.unibridge_staff_actor() a);\n            NEW.publication_hold_at := pg_catalog.now();\n        ELSE\n            NEW.publication_hold_by_id := OLD.publication_hold_by_id;\n            NEW.publication_hold_at := OLD.publication_hold_at;\n        END IF;\n    END IF;\n    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\nEND;\n$$\n"
ROLES = "PUBLIC, unibridge_app, unibridge_staff, unibridge_mailer, unibridge_maintenance"


def upgrade() -> None:
    op.create_table(
        "university_programs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("university_id", sa.Uuid(), nullable=False),
        sa.Column("cip_code", sa.String(length=7), nullable=False),
        sa.Column("cip_title", sa.String(length=200), nullable=False),
        sa.Column("award_level", sa.SmallInteger(), nullable=False),
        sa.Column("first_major_completions", sa.Integer(), server_default="0", nullable=False),
        sa.Column("second_major_completions", sa.Integer(), server_default="0", nullable=False),
        sa.Column("source_release", sa.String(length=40), nullable=False),
        sa.Column("award_year", sa.String(length=9), nullable=False),
        sa.Column("import_run_id", sa.Uuid(), nullable=False),
        sa.Column(
            "publication_status",
            sa.Enum(
                "draft",
                "published",
                "withdrawn",
                name="publication_status",
                native_enum=False,
                length=40,
            ),
            server_default="draft",
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cip_code ~ '^[0-9]{2}\\.[0-9]{4}$'",
            name=op.f("ck_university_programs_cip_code_format"),
        ),
        sa.CheckConstraint(
            "publication_status <> 'published' OR published_at IS NOT NULL",
            name=op.f("ck_university_programs_published_has_date"),
        ),
        sa.CheckConstraint(
            "publication_status IN ('draft', 'published', 'withdrawn')",
            name=op.f("ck_university_programs_publication_status"),
        ),
        sa.CheckConstraint(
            "award_level IN (2, 3, 4, 5, 6, 7, 8, 17, 18, 19, 20, 21)",
            name=op.f("ck_university_programs_award_level_known"),
        ),
        sa.CheckConstraint(
            "first_major_completions >= 0 AND second_major_completions >= 0",
            name=op.f("ck_university_programs_completions_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["import_run_id"],
            ["directory_import_runs.id"],
            name=op.f("fk_university_programs_import_run_id_directory_import_runs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["university_id"],
            ["universities.id"],
            name=op.f("fk_university_programs_university_id_universities"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_university_programs")),
        sa.UniqueConstraint(
            "university_id",
            "cip_code",
            "award_level",
            "source_release",
            name="uq_university_programs_release_row",
        ),
    )
    op.create_index(
        "ix_university_programs_import_run_id",
        "university_programs",
        ["import_run_id"],
        unique=False,
    )
    op.create_index(
        "ix_university_programs_published",
        "university_programs",
        ["university_id", "award_level"],
        unique=False,
        postgresql_where=sa.text("publication_status = 'published'"),
    )
    op.create_index(
        op.f("ix_university_programs_university_id"),
        "university_programs",
        ["university_id"],
        unique=False,
    )
    op.execute(UNIVERSITY_GUARD_FUNCTION)
    for function in (PROGRAM_GUARD_FUNCTION, PROGRAM_PUBLICATION_CHECK_FUNCTION):
        op.execute(function)
    for name in ("unibridge_program_guard()", "unibridge_program_publication_check()"):
        op.execute(f"REVOKE ALL ON FUNCTION {name} FROM {ROLES}")
    for statement in PROGRAM_TRIGGERS:
        op.execute(statement)
    op.execute(f"REVOKE ALL ON TABLE university_programs FROM {ROLES}")
    op.execute("GRANT SELECT ON TABLE university_programs TO unibridge_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE university_programs TO unibridge_staff"
    )


def downgrade() -> None:
    conn = op.get_bind()
    if conn.scalar(sa.text("SELECT count(*) FROM university_programs")):
        raise RuntimeError("Refusing to downgrade 0021: it would delete imported program records.")
    op.execute(
        "DROP TRIGGER IF EXISTS university_programs_publication_check ON university_programs"
    )
    op.execute("DROP TRIGGER IF EXISTS university_programs_guard ON university_programs")
    op.execute("DROP FUNCTION IF EXISTS unibridge_program_publication_check()")
    op.execute("DROP FUNCTION IF EXISTS unibridge_program_guard()")
    op.execute(OLD_UNIVERSITY_GUARD_FUNCTION)
    op.drop_index(op.f("ix_university_programs_university_id"), table_name="university_programs")
    op.drop_index("ix_university_programs_published", table_name="university_programs")
    op.drop_index("ix_university_programs_import_run_id", table_name="university_programs")
    op.drop_table("university_programs")
