"""publication holds: a reviewer stops an institution from being published

D5 review: an administrator can place an institution on hold (a disputed status, website or
identity). ``universities.publication_hold_*`` record why, who and when; a check constraint keeps
a held record unpublished and invisible, and ``universities_guard`` lets only an administrator
with a fresh step-up place or release a hold, stamping who placed it from the authenticated
staff session (nobody can edit that afterwards).

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-05 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# --- Frozen copies (app.models.staff at 0018 and 0017) ----------------------------------------
UNIVERSITY_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_university_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff' THEN\n        IF TG_OP <> 'INSERT' THEN\n            RAISE EXCEPTION USING MESSAGE = 'only staff change institution records',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF NEW.data_source <> 'user_submitted' OR NEW.is_active\n                OR NEW.publication_status = 'published' THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'members only suggest unpublished institutions',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    -- Stage D3: the staff credential alone changes nothing; an administrator's session does.\n    IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a WHERE a.role = 'admin') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator changes institution records',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF (TG_OP = 'DELETE')\n            OR (TG_OP = 'INSERT' AND (NEW.is_active OR NEW.publication_status = 'published'\n                OR NEW.publication_hold_reason IS NOT NULL))\n            OR (TG_OP = 'UPDATE' AND (NEW.is_active IS DISTINCT FROM OLD.is_active\n                OR NEW.publication_status IS DISTINCT FROM OLD.publication_status\n                OR NEW.publication_hold_reason IS DISTINCT FROM OLD.publication_hold_reason)) THEN\n        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                       WHERE a.role = 'admin' AND a.step_up) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator with a fresh step-up publishes, withdraws, '\n                    || 'holds or removes an institution',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    -- A hold names who placed it (the authenticated administrator) and when; nobody edits that.\n    IF TG_OP <> 'DELETE' THEN\n        IF NEW.publication_hold_reason IS NULL THEN\n            NEW.publication_hold_by_id := NULL;\n            NEW.publication_hold_at := NULL;\n        ELSIF TG_OP = 'INSERT'\n                OR NEW.publication_hold_reason IS DISTINCT FROM OLD.publication_hold_reason THEN\n            NEW.publication_hold_by_id := (SELECT a.user_id FROM public.unibridge_staff_actor() a);\n            NEW.publication_hold_at := pg_catalog.now();\n        ELSE\n            NEW.publication_hold_by_id := OLD.publication_hold_by_id;\n            NEW.publication_hold_at := OLD.publication_hold_at;\n        END IF;\n    END IF;\n    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\nEND;\n$$\n"
OLD_UNIVERSITY_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_university_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff' THEN\n        IF TG_OP <> 'INSERT' THEN\n            RAISE EXCEPTION USING MESSAGE = 'only staff change institution records',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF NEW.data_source <> 'user_submitted' OR NEW.is_active\n                OR NEW.publication_status = 'published' THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'members only suggest unpublished institutions',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    -- Stage D3: the staff credential alone changes nothing; an administrator's session does.\n    IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a WHERE a.role = 'admin') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator changes institution records',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF (TG_OP = 'DELETE')\n            OR (TG_OP = 'INSERT' AND (NEW.is_active OR NEW.publication_status = 'published'))\n            OR (TG_OP = 'UPDATE' AND (NEW.is_active IS DISTINCT FROM OLD.is_active\n                OR NEW.publication_status IS DISTINCT FROM OLD.publication_status)) THEN\n        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                       WHERE a.role = 'admin' AND a.step_up) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator with a fresh step-up publishes, withdraws or '\n                    || 'removes an institution',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\nEND;\n$$\n"


def upgrade() -> None:
    op.add_column(
        "universities", sa.Column("publication_hold_reason", sa.String(length=1000), nullable=True)
    )
    op.add_column(
        "universities",
        sa.Column("publication_hold_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("universities", sa.Column("publication_hold_by_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_universities_publication_hold_by_id_users"),
        "universities",
        "users",
        ["publication_hold_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_universities_held_is_unpublished"),
        "universities",
        "publication_hold_reason IS NULL OR (publication_status <> 'published' AND NOT is_active)",
    )
    op.create_check_constraint(
        op.f("ck_universities_hold_has_date"),
        "universities",
        "(publication_hold_reason IS NULL) = (publication_hold_at IS NULL)",
    )
    op.execute(UNIVERSITY_GUARD_FUNCTION)


def downgrade() -> None:
    conn = op.get_bind()
    if conn.scalar(
        sa.text("SELECT count(*) FROM universities WHERE publication_hold_reason IS NOT NULL")
    ):
        raise RuntimeError(
            "Refusing to downgrade 0018: institutions are on hold, and the older schema can't "
            "keep them from being published. Release or record the holds first."
        )
    op.execute(OLD_UNIVERSITY_GUARD_FUNCTION)
    op.drop_constraint(op.f("ck_universities_hold_has_date"), "universities", type_="check")
    op.drop_constraint(op.f("ck_universities_held_is_unpublished"), "universities", type_="check")
    op.drop_constraint(
        op.f("fk_universities_publication_hold_by_id_users"), "universities", type_="foreignkey"
    )
    op.drop_column("universities", "publication_hold_by_id")
    op.drop_column("universities", "publication_hold_at")
    op.drop_column("universities", "publication_hold_reason")
