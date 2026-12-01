"""email delivery: encrypted recipients, delivery deadlines and states, suppressions, provider events

D4e (UNIBRIDGE_D4E_EMAIL_DELIVERY_PLAN.md):

* ``email_outbox.to_email`` holds an authenticated-encryption envelope (TEXT), like the content.
  New columns: ``deliver_by``, ``verification_request_id`` (checked before every attempt),
  ``provider_message_id``, ``failure_class`` and a keyed ``recipient_hash`` (with its key
  version) so provider events annotate only the row they concern. New states: ``suppressed``, ``expired``,
  ``cancelled``.
* ``email_suppressions``: versioned keyed hashes of suppressed recipients (never addresses).
* ``email_provider_events``: processed provider events for deduplication and metrics (no
  address, no payload).

Encryption keys live outside the database (``EMAIL_ENCRYPTION_KEYS``); rows queued before this
revision (plain recipient, Fernet content) are still read and re-encrypted by a maintenance job.

The downgrade refuses while suppressions or provider events exist, while any row is in a new
state, or while a pending row holds an encrypted recipient (the 0013 code couldn't read it).

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-29 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = ("pending", "sending", "sent", "failed")
NEW_STATUSES = OLD_STATUSES + ("suppressed", "expired", "cancelled")
REASONS = ("soft_bounce", "hard_bounce", "complaint")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.alter_column(
        "email_outbox",
        "to_email",
        existing_type=sa.String(length=320),
        type_=sa.Text(),
        existing_nullable=True,
    )
    op.add_column("email_outbox", sa.Column("deliver_by", sa.DateTime(timezone=True), nullable=True))
    op.add_column("email_outbox", sa.Column("verification_request_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_email_outbox_verification_request_id_verification_requests"),
        "email_outbox",
        "verification_requests",
        ["verification_request_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_email_outbox_verification_request_id"),
        "email_outbox",
        ["verification_request_id"],
        unique=False,
    )
    op.add_column(
        "email_outbox", sa.Column("provider_message_id", sa.String(length=128), nullable=True)
    )
    op.add_column("email_outbox", sa.Column("failure_class", sa.String(length=40), nullable=True))
    op.add_column("email_outbox", sa.Column("recipient_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "email_outbox", sa.Column("recipient_key_version", sa.String(length=10), nullable=True)
    )
    op.drop_constraint(op.f("ck_email_outbox_email_status"), "email_outbox", type_="check")
    op.create_check_constraint(
        op.f("ck_email_outbox_email_status"), "email_outbox", _in("status", NEW_STATUSES)
    )

    op.create_table(
        "email_suppressions",
        sa.Column("address_hmac", sa.String(length=64), nullable=False),
        sa.Column("key_version", sa.String(length=10), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("first_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_after", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_event_key", sa.String(length=200), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "length(address_hmac) = 64", name=op.f("ck_email_suppressions_hmac_length")
        ),
        sa.CheckConstraint(
            "(reason = 'soft_bounce') = (expires_at IS NOT NULL)",
            name=op.f("ck_email_suppressions_only_soft_bounces_expire"),
        ),
        sa.CheckConstraint(
            _in("reason", REASONS), name=op.f("ck_email_suppressions_suppression_reason")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_suppressions")),
        sa.UniqueConstraint(
            "address_hmac",
            "key_version",
            name=op.f("uq_email_suppressions_address_hmac_key_version"),
        ),
    )
    op.create_table(
        "email_provider_events",
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("event_key", sa.String(length=200), nullable=False),
        sa.Column("record_type", sa.String(length=40), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("outbox_id", sa.Uuid(), nullable=True),
        sa.Column("category", sa.String(length=60), nullable=True),
        sa.Column("outcome", sa.String(length=40), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_provider_events")),
        sa.UniqueConstraint(
            "provider", "event_key", name=op.f("uq_email_provider_events_provider_event_key")
        ),
    )
    op.create_index(
        "ix_email_provider_events_received_at",
        "email_provider_events",
        ["received_at"],
        unique=False,
    )


def downgrade() -> None:
    conn = op.get_bind()
    held = {
        "suppressions": "SELECT count(*) FROM email_suppressions",
        "provider events": "SELECT count(*) FROM email_provider_events",
        "outbox rows in a D4e state": (
            "SELECT count(*) FROM email_outbox WHERE status IN ('suppressed', 'expired', "
            "'cancelled')"
        ),
        "pending outbox rows with an encrypted recipient": (
            "SELECT count(*) FROM email_outbox WHERE status IN ('pending', 'sending') "
            "AND to_email LIKE 'enc1:%'"
        ),
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in held.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0014: the 0013 schema and code can't keep or read "
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "."
        )
    op.drop_index("ix_email_provider_events_received_at", table_name="email_provider_events")
    op.drop_table("email_provider_events")
    op.drop_table("email_suppressions")
    op.drop_constraint(op.f("ck_email_outbox_email_status"), "email_outbox", type_="check")
    op.create_check_constraint(
        op.f("ck_email_outbox_email_status"), "email_outbox", _in("status", OLD_STATUSES)
    )
    op.drop_column("email_outbox", "recipient_key_version")
    op.drop_column("email_outbox", "recipient_hash")
    op.drop_column("email_outbox", "failure_class")
    op.drop_column("email_outbox", "provider_message_id")
    op.drop_index(op.f("ix_email_outbox_verification_request_id"), table_name="email_outbox")
    op.drop_constraint(
        op.f("fk_email_outbox_verification_request_id_verification_requests"),
        "email_outbox",
        type_="foreignkey",
    )
    op.drop_column("email_outbox", "verification_request_id")
    op.drop_column("email_outbox", "deliver_by")
    # Sent and failed rows were scrubbed; any remaining recipient is plain text again.
    op.execute("UPDATE email_outbox SET to_email = NULL WHERE to_email LIKE 'enc1:%'")
    op.alter_column(
        "email_outbox",
        "to_email",
        existing_type=sa.Text(),
        type_=sa.String(length=320),
        existing_nullable=True,
    )
