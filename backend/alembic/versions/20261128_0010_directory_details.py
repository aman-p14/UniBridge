"""directory details: former names, official HBCU/tribal indicators, IPEDS organizations,
candidate dismissal

D3 (UNIBRIDGE_D3_IPEDS_IMPORT_PLAN.md, D3-2/5/6/7):

* ``universities.former_names``: earlier official names after a rename (the slug and URL never
  change), included in ``search_vector``.
* ``hbcu_indicator`` / ``tribal_indicator`` (yes / no / unknown) with
  ``designations_source_year``: official IPEDS designations, never inferred.
* ``institution_groups.kind`` gains ``organization`` (what IPEDS states: a multi-institution or
  multi-campus organization, without saying which kind) and ``suggested_kind`` records what the
  source only suggests (e.g. "district"), for staff review. Neither is ever assumed.
* Email domains may go ``discovered → rejected`` (dismissal of a never-reviewed candidate, with
  an audited reason), so a rolled-back import can dismiss the candidates it alone created.
* ``ix_universities_published_level_control`` for the directory's level/control filters.

Additive; no existing row changes. Downgrade refuses if anything here holds data (former names,
indicators, organization groups or suggestions, or a dismissed candidate), so nothing is lost.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-28 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDICATORS = ("yes", "no", "unknown")
OLD_KINDS = ("system", "district")
NEW_KINDS = ("organization", "system", "district")

SEARCH_0006 = (
    "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(short_name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(aliases, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(city, '')), 'B') || "
    "setweight(to_tsvector('english', coalesce(state, '')), 'B')"
)
SEARCH_0010 = (
    "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(short_name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(aliases, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(former_names, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(city, '')), 'B') || "
    "setweight(to_tsvector('english', coalesce(state, '')), 'B')"
)

# Same function as 0007 plus ('discovered', 'rejected').
TRANSITION_0010 = "\nCREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$\nBEGIN\n    -- Deployed connections (staging, production) carry unibridge.deployed = 'on' (set by the\n    -- application for every connection): there, no demo fixture can be created, approved or\n    -- relabelled, so the demo_seed evidence exemption can't be used at all.\n    IF NEW.source = 'demo_seed' AND current_setting('unibridge.deployed', true) = 'on'\n            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'\n                 OR NEW.status IS DISTINCT FROM OLD.status) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        -- New records start unreviewed; only a marked demo fixture may start approved.\n        IF NEW.status NOT IN ('discovered', 'pending_review')\n                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a new email domain starts discovered or pending_review',\n                ERRCODE = 'check_violation';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.domain IS DISTINCT FROM OLD.domain THEN\n        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.source IS DISTINCT FROM OLD.source\n            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n        ('discovered', 'pending_review'), ('discovered', 'rejected'),\n        ('pending_review', 'approved'),\n        ('pending_review', 'rejected'), ('rejected', 'pending_review'),\n        ('approved', 'retired'), ('approved', 'revoked')\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status\n                || ' is not allowed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- PD-14: approval needs institution-authored evidence (not superseded), except for a\n    -- marked demo fixture (kept out of deployed databases by the launch gate).\n    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'\n            AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.id AND e.qualifies\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n            ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'approving an email domain needs institution-authored evidence',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
TRANSITION_0007 = "\nCREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$\nBEGIN\n    -- Deployed connections (staging, production) carry unibridge.deployed = 'on' (set by the\n    -- application for every connection): there, no demo fixture can be created, approved or\n    -- relabelled, so the demo_seed evidence exemption can't be used at all.\n    IF NEW.source = 'demo_seed' AND current_setting('unibridge.deployed', true) = 'on'\n            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'\n                 OR NEW.status IS DISTINCT FROM OLD.status) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        -- New records start unreviewed; only a marked demo fixture may start approved.\n        IF NEW.status NOT IN ('discovered', 'pending_review')\n                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a new email domain starts discovered or pending_review',\n                ERRCODE = 'check_violation';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.domain IS DISTINCT FROM OLD.domain THEN\n        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.source IS DISTINCT FROM OLD.source\n            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n        ('discovered', 'pending_review'), ('pending_review', 'approved'),\n        ('pending_review', 'rejected'), ('rejected', 'pending_review'),\n        ('approved', 'retired'), ('approved', 'revoked')\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status\n                || ' is not allowed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- PD-14: approval needs institution-authored evidence (not superseded), except for a\n    -- marked demo fixture (kept out of deployed databases by the launch gate).\n    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'\n            AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.id AND e.qualifies\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n            ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'approving an email domain needs institution-authored evidence',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"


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
    op.add_column("universities", sa.Column("former_names", sa.Text(), nullable=True))
    for column in ("hbcu_indicator", "tribal_indicator"):
        op.add_column(
            "universities", sa.Column(column, _enum(INDICATORS, column), nullable=True)
        )
        op.create_check_constraint(
            op.f(f"ck_universities_{column}"), "universities", _in(column, INDICATORS)
        )
    op.add_column(
        "universities", sa.Column("designations_source_year", sa.SmallInteger(), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_universities_designations_have_year"),
        "universities",
        "(hbcu_indicator IS NULL AND tribal_indicator IS NULL) "
        "OR designations_source_year IS NOT NULL",
    )
    op.create_index(
        "ix_universities_published_level_control",
        "universities",
        ["institution_level", "control"],
        unique=False,
        postgresql_where=sa.text("publication_status = 'published'"),
    )
    _rebuild_search_vector(SEARCH_0010)

    op.drop_constraint(
        op.f("ck_institution_groups_institution_group_kind"), "institution_groups", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_institution_groups_institution_group_kind"),
        "institution_groups",
        _in("kind", NEW_KINDS),
    )
    op.add_column(
        "institution_groups",
        sa.Column(
            "suggested_kind", _enum(NEW_KINDS, "institution_group_suggested_kind"), nullable=True
        ),
    )
    op.create_check_constraint(
        op.f("ck_institution_groups_institution_group_suggested_kind"),
        "institution_groups",
        _in("suggested_kind", NEW_KINDS),
    )

    op.execute(TRANSITION_0010)


def downgrade() -> None:
    conn = op.get_bind()
    held = {
        "universities with former names or official indicators": (
            "SELECT count(*) FROM universities WHERE former_names IS NOT NULL "
            "OR hbcu_indicator IS NOT NULL OR tribal_indicator IS NOT NULL"
        ),
        "organization groups or kind suggestions": (
            "SELECT count(*) FROM institution_groups "
            "WHERE kind = 'organization' OR suggested_kind IS NOT NULL"
        ),
        "dismissed domain candidates": (
            "SELECT count(*) FROM email_domain_events "
            "WHERE from_status = 'discovered' AND to_status = 'rejected'"
        ),
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in held.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0010: it would lose directory details ("
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + ")."
        )
    op.execute(TRANSITION_0007)
    op.drop_constraint(
        op.f("ck_institution_groups_institution_group_suggested_kind"),
        "institution_groups",
        type_="check",
    )
    op.drop_column("institution_groups", "suggested_kind")
    op.drop_constraint(
        op.f("ck_institution_groups_institution_group_kind"), "institution_groups", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_institution_groups_institution_group_kind"),
        "institution_groups",
        _in("kind", OLD_KINDS),
    )
    _rebuild_search_vector(SEARCH_0006)
    op.drop_index("ix_universities_published_level_control", table_name="universities")
    op.drop_constraint(op.f("ck_universities_designations_have_year"), "universities", type_="check")
    op.drop_column("universities", "designations_source_year")
    for column in ("tribal_indicator", "hbcu_indicator"):
        op.drop_constraint(op.f(f"ck_universities_{column}"), "universities", type_="check")
        op.drop_column("universities", column)
    op.drop_column("universities", "former_names")
