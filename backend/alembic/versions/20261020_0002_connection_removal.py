"""connection removal history

Adds the ``removed`` state to ``connection_requests``: an accepted request whose connection one
of the two members removed later, recorded with who removed it and when. Hand-written (enum
values live in CHECK constraints, which autogenerate can't see).

Non-destructive: two nullable columns, a foreign key, an index and two CHECK constraints are
added, and the status CHECK is widened. No rows are rewritten on upgrade.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-20 09:00:00.000000

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: str | Sequence[str] | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = "status IN ('pending', 'accepted', 'declined', 'canceled')"
NEW_STATUSES = "status IN ('pending', 'accepted', 'declined', 'canceled', 'removed')"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('connection_requests', sa.Column('removed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('connection_requests', sa.Column('removed_by_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f('fk_connection_requests_removed_by_id_users'),
        'connection_requests', 'users', ['removed_by_id'], ['id'], ondelete='SET NULL',
    )
    op.create_index(op.f('ix_connection_requests_removed_by_id'), 'connection_requests', ['removed_by_id'], unique=False)
    op.drop_constraint(op.f('ck_connection_requests_connection_request_status'), 'connection_requests', type_='check')
    op.create_check_constraint(op.f('ck_connection_requests_connection_request_status'), 'connection_requests', NEW_STATUSES)
    op.create_check_constraint(
        op.f('ck_connection_requests_removed_state'), 'connection_requests',
        "(status = 'removed') = (removed_at IS NOT NULL)",
    )
    op.create_check_constraint(
        op.f('ck_connection_requests_removed_by_party'), 'connection_requests',
        'removed_by_id IS NULL OR removed_by_id IN (sender_id, recipient_id)',
    )


def downgrade() -> None:
    """Downgrade schema.

    The pre-0002 schema has no 'removed' state: such rows go back to 'accepted' (the request
    was accepted; the connection row itself is already gone). Nothing is deleted.
    """
    op.drop_constraint(op.f('ck_connection_requests_removed_by_party'), 'connection_requests', type_='check')
    op.drop_constraint(op.f('ck_connection_requests_removed_state'), 'connection_requests', type_='check')
    op.drop_constraint(op.f('ck_connection_requests_connection_request_status'), 'connection_requests', type_='check')
    op.execute("UPDATE connection_requests SET status = 'accepted' WHERE status = 'removed'")
    op.create_check_constraint(op.f('ck_connection_requests_connection_request_status'), 'connection_requests', OLD_STATUSES)
    op.drop_index(op.f('ix_connection_requests_removed_by_id'), table_name='connection_requests')
    op.drop_constraint(op.f('fk_connection_requests_removed_by_id_users'), 'connection_requests', type_='foreignkey')
    op.drop_column('connection_requests', 'removed_by_id')
    op.drop_column('connection_requests', 'removed_at')
