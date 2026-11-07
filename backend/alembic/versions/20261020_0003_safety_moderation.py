"""safety and moderation

Hand-written (enum values live in CHECK constraints, which autogenerate can't see).

* reports: statuses ``in_review`` and ``resolved_no_action``; reason ``privacy_violation``; the
  one-active-report-per-reporter-and-target index now also covers ``in_review``.
* moderation_actions: ``warn_user`` and ``disable_user`` (indefinite suspension).
* notifications: ``report_received`` (to the reporter).
* report_notes: append-only staff notes on a report.
* audit_logs: append-only, enforced by a trigger (UPDATE/DELETE rejected unless a maintenance
  transaction sets ``unibridge.audit_maintenance = 'on'``).

Non-destructive upgrade: nothing is dropped or rewritten. The downgrade maps the new report
values back to their nearest old ones and refuses to run while report notes or warnings exist
(it would otherwise destroy moderation history).

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-20 18:00:00.000000

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: str | Sequence[str] | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECKS = {
    # (table, constraint): (old, new)
    ('reports', 'ck_reports_report_status'): (
        "status IN ('open', 'resolved', 'dismissed')",
        "status IN ('open', 'in_review', 'resolved', 'resolved_no_action', 'dismissed')",
    ),
    ('reports', 'ck_reports_report_reason'): (
        "reason IN ('spam', 'harassment', 'hate', 'inappropriate', 'impersonation', 'misinformation', 'safety_concern', 'other')",
        "reason IN ('spam', 'harassment', 'hate', 'inappropriate', 'impersonation', 'misinformation', 'privacy_violation', 'safety_concern', 'other')",
    ),
    ('moderation_actions', 'ck_moderation_actions_moderation_action_type'): (
        "action IN ('hide_content', 'remove_content', 'restore_content', 'restrict_user', 'suspend_user', 'reinstate_user', 'resolve_report', 'dismiss_report', 'change_role', 'revoke_verification', 'approve_catalog_item', 'reject_catalog_item')",
        "action IN ('hide_content', 'remove_content', 'restore_content', 'warn_user', 'restrict_user', 'suspend_user', 'disable_user', 'reinstate_user', 'resolve_report', 'dismiss_report', 'change_role', 'revoke_verification', 'approve_catalog_item', 'reject_catalog_item')",
    ),
    ('notifications', 'ck_notifications_notification_type'): (
        "type IN ('connection_request_received', 'connection_request_accepted', 'new_message', 'question_answered', 'answer_marked_helpful', 'verification_completed', 'security_alert', 'moderation_notice')",
        "type IN ('connection_request_received', 'connection_request_accepted', 'new_message', 'question_answered', 'answer_marked_helpful', 'verification_completed', 'security_alert', 'moderation_notice', 'report_received')",
    ),
}

APPEND_ONLY_FUNCTION = """
CREATE OR REPLACE FUNCTION unibridge_reject_change() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('unibridge.audit_maintenance', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is append-only (' || TG_OP || ' rejected)',
        ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql
"""


def _replace_check(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(name), table, type_='check')
    op.create_check_constraint(op.f(name), table, condition)


def upgrade() -> None:
    """Upgrade schema."""
    for (table, name), (_old, new) in CHECKS.items():
        _replace_check(table, name, new)
    op.drop_index('uq_reports_open_per_reporter_target', table_name='reports', postgresql_where=sa.text("status = 'open'"))
    op.create_index(
        'uq_reports_open_per_reporter_target', 'reports', ['reporter_id', 'target_type', 'target_id'],
        unique=True, postgresql_where=sa.text("status IN ('open', 'in_review')"),
    )
    op.create_table('report_notes',
    sa.Column('report_id', sa.Uuid(), nullable=False),
    sa.Column('author_id', sa.Uuid(), nullable=True),
    sa.Column('author_role', sa.String(length=20), nullable=True),
    sa.Column('body', sa.String(length=2000), nullable=False),
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['report_id'], ['reports.id'], name=op.f('fk_report_notes_report_id_reports'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_report_notes'))
    )
    op.create_index('ix_report_notes_report_created', 'report_notes', ['report_id', 'created_at'], unique=False)
    op.execute(APPEND_ONLY_FUNCTION)
    op.execute(
        "CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs "
        "FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
    )
    op.execute(
        "CREATE TRIGGER report_notes_append_only BEFORE UPDATE ON report_notes "
        "FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
    )


def downgrade() -> None:
    """Downgrade schema (refuses rather than destroying moderation history)."""
    bind = op.get_bind()
    notes = bind.execute(sa.text("SELECT count(*) FROM report_notes")).scalar()
    warnings = bind.execute(sa.text("SELECT count(*) FROM moderation_actions WHERE action = 'warn_user'")).scalar()
    if notes or warnings:
        raise RuntimeError(
            f"Refusing to downgrade 0003: {notes} report notes and {warnings} warnings would be lost."
        )
    op.execute("DROP TRIGGER IF EXISTS report_notes_append_only ON report_notes")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_append_only ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS unibridge_reject_change()")
    op.drop_index('ix_report_notes_report_created', table_name='report_notes')
    op.drop_table('report_notes')
    op.drop_index('uq_reports_open_per_reporter_target', table_name='reports', postgresql_where=sa.text("status IN ('open', 'in_review')"))
    for (table, name), _ in CHECKS.items():
        op.drop_constraint(op.f(name), table, type_='check')
    # Nearest pre-0003 meaning for rows that use the new values (nothing is deleted except
    # "we received your report" notifications, which have no older equivalent).
    op.execute("UPDATE reports SET status = 'open' WHERE status = 'in_review'")
    op.execute("UPDATE reports SET status = 'resolved' WHERE status = 'resolved_no_action'")
    op.execute("UPDATE reports SET reason = 'other' WHERE reason = 'privacy_violation'")
    op.execute("UPDATE moderation_actions SET action = 'suspend_user' WHERE action = 'disable_user'")
    op.execute("DELETE FROM notifications WHERE type = 'report_received'")
    for (table, name), (old, _new) in CHECKS.items():
        op.create_check_constraint(op.f(name), table, old)
    op.create_index(
        'uq_reports_open_per_reporter_target', 'reports', ['reporter_id', 'target_type', 'target_id'],
        unique=True, postgresql_where=sa.text("status = 'open'"),
    )
