"""direct messaging guarantees

Direct messaging's tables exist since 0001; this adds the database-level guarantees the
messaging API relies on (docs/architecture.md D41-D46):

* ``conversations``: ``direct_key`` must name two *different* members in canonical order
  (no self-conversation, no second spelling of a pair); ``last_message_seq >= 0``.
* ``conversation_participants``: ``last_read_seq >= 0``.
* ``messages``: the sender must be a participant of the conversation (composite foreign key
  to ``conversation_participants``; ``ON DELETE SET NULL (sender_id)`` keeps the message when
  the sender's account is deleted), bodies can't be blank, ``seq > 0``.

Non-destructive: constraints only, no rows are rewritten or deleted. If existing rows would
violate a new constraint the upgrade stops with an explanation instead of changing data.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-20 18:00:00.000000

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: str | Sequence[str] | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DIRECT_PAIR = (
    "kind <> 'direct' OR (direct_key IS NOT NULL AND "
    "split_part(direct_key, ':', 1)::uuid < split_part(direct_key, ':', 2)::uuid)"
)
# Rows the new constraints would reject (checked before adding them, so the upgrade explains
# itself rather than failing halfway with a constraint error).
PREFLIGHT = {
    "conversations with a malformed, unordered or self direct_key": (
        "SELECT count(*) FROM conversations WHERE kind = 'direct' AND (direct_key IS NULL "
        "OR direct_key !~ '^[0-9a-f-]{36}:[0-9a-f-]{36}$' "
        "OR split_part(direct_key, ':', 1)::uuid >= split_part(direct_key, ':', 2)::uuid)"
    ),
    "messages whose sender isn't a participant": (
        "SELECT count(*) FROM messages m WHERE m.sender_id IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM conversation_participants p "
        "WHERE p.conversation_id = m.conversation_id AND p.user_id = m.sender_id)"
    ),
    "blank messages": "SELECT count(*) FROM messages WHERE body !~ '[^[:space:]]'",
    "messages with seq <= 0": "SELECT count(*) FROM messages WHERE seq <= 0",
    "negative sequence counters": (
        "SELECT (SELECT count(*) FROM conversations WHERE last_message_seq < 0) + "
        "(SELECT count(*) FROM conversation_participants WHERE last_read_seq < 0)"
    ),
}


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    problems = [
        f"{count} {label}"
        for label, query in PREFLIGHT.items()
        if (count := bind.execute(sa.text(query)).scalar_one())
    ]
    if problems:
        raise RuntimeError(
            "Migration 0004 found rows that violate the new messaging constraints: "
            + "; ".join(problems)
            + ". Nothing was changed. Review these rows before upgrading."
        )

    op.create_check_constraint(op.f('ck_conversations_direct_pair'), 'conversations', DIRECT_PAIR)
    op.create_check_constraint(
        op.f('ck_conversations_last_message_seq_nonnegative'), 'conversations', 'last_message_seq >= 0'
    )
    op.create_check_constraint(
        op.f('ck_conversation_participants_last_read_seq_nonnegative'),
        'conversation_participants',
        'last_read_seq >= 0',
    )
    op.create_foreign_key(
        op.f('fk_messages_conversation_id_conversation_participants'),
        'messages',
        'conversation_participants',
        ['conversation_id', 'sender_id'],
        ['conversation_id', 'user_id'],
        ondelete='SET NULL (sender_id)',
    )
    op.create_check_constraint(op.f('ck_messages_body_not_blank'), 'messages', "body ~ '[^[:space:]]'")
    op.create_check_constraint(op.f('ck_messages_seq_positive'), 'messages', 'seq > 0')


def downgrade() -> None:
    """Downgrade schema (drops only the constraints added above; no data changes)."""
    op.drop_constraint(op.f('ck_messages_seq_positive'), 'messages', type_='check')
    op.drop_constraint(op.f('ck_messages_body_not_blank'), 'messages', type_='check')
    op.drop_constraint(
        op.f('fk_messages_conversation_id_conversation_participants'), 'messages', type_='foreignkey'
    )
    op.drop_constraint(
        op.f('ck_conversation_participants_last_read_seq_nonnegative'),
        'conversation_participants',
        type_='check',
    )
    op.drop_constraint(op.f('ck_conversations_last_message_seq_nonnegative'), 'conversations', type_='check')
    op.drop_constraint(op.f('ck_conversations_direct_pair'), 'conversations', type_='check')
