"""domain requests: members report a missing institutional email domain

D2 (UNIBRIDGE_D2_SCHEMA_PROPOSAL.md §6): "my school uses this domain". Stores the domain only,
never the member's address or free text; one open request per member, institution and domain.
Erased with the account. A request only ever creates a ``discovered`` candidate.

Downgrade refuses while any request exists (they're member submissions; nothing is silently
deleted).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-28 12:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOMAIN_FORMAT = "^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$"
STATUSES = ("open", "accepted", "declined", "withdrawn")
DECISIONS = (
    "approved",
    "already_known",
    "not_institutional",
    "insufficient_evidence",
    "consumer_provider",
)


def _enum(values: tuple[str, ...], name: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=40)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.create_table(
        "domain_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("university_id", sa.Uuid(), nullable=False),
        sa.Column("domain", sa.String(length=253), nullable=False),
        sa.Column("status", _enum(STATUSES, "domain_request_status"), server_default="open", nullable=False),
        sa.Column("email_domain_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by_id", sa.Uuid(), nullable=True),
        sa.Column("decision_reason", _enum(DECISIONS, "domain_request_decision"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "(status = 'open') = (decided_at IS NULL)", name=op.f("ck_domain_requests_decided_unless_open")
        ),
        sa.CheckConstraint(
            _in("decision_reason", DECISIONS), name=op.f("ck_domain_requests_domain_request_decision")
        ),
        sa.CheckConstraint(f"domain ~ '{DOMAIN_FORMAT}'", name=op.f("ck_domain_requests_domain_format")),
        sa.CheckConstraint(_in("status", STATUSES), name=op.f("ck_domain_requests_domain_request_status")),
        sa.ForeignKeyConstraint(
            ["decided_by_id"], ["users.id"], name=op.f("fk_domain_requests_decided_by_id_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["email_domain_id"],
            ["email_domains.id"],
            name=op.f("fk_domain_requests_email_domain_id_email_domains"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["university_id"],
            ["universities.id"],
            name=op.f("fk_domain_requests_university_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_domain_requests_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_domain_requests")),
    )
    op.create_index("ix_domain_requests_domain", "domain_requests", ["domain"], unique=False)
    op.create_index(
        "ix_domain_requests_status_created", "domain_requests", ["status", "created_at"], unique=False
    )
    op.create_index(op.f("ix_domain_requests_user_id"), "domain_requests", ["user_id"], unique=False)
    op.create_index(
        "uq_domain_requests_open",
        "domain_requests",
        ["user_id", "university_id", "domain"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    requests = op.get_bind().scalar(sa.text("SELECT count(*) FROM domain_requests"))
    if requests:
        raise RuntimeError(
            f"Refusing to downgrade 0009: it would delete {requests} member domain requests."
        )
    op.drop_index("uq_domain_requests_open", table_name="domain_requests")
    op.drop_index(op.f("ix_domain_requests_user_id"), table_name="domain_requests")
    op.drop_index("ix_domain_requests_status_created", table_name="domain_requests")
    op.drop_index("ix_domain_requests_domain", table_name="domain_requests")
    op.drop_table("domain_requests")
