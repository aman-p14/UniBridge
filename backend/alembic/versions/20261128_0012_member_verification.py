"""member verification experience: outcome notifications, request outcomes, verification switch

D4c (UNIBRIDGE_D4C_MEMBER_VERIFICATION_PLAN.md, D4c-2/D4c-5, D4-11):

* ``notifications.type`` gains ``domain_request_decided``, ``verification_suspended``,
  ``verification_restored`` and ``verification_cleared`` (the CHECK constraint is widened).
* ``domain_requests.declined_notified_at`` / ``accepted_notified_domain_id``: what the requester
  has been told (a decline once; "you can now verify" once per newly approved link, D4c-1).
* D4c-2: a name whose most recent record was revoked comes back only through an administrator's
  reconsideration (``unibridge_email_domain_transition`` refuses other inserts); event type
  ``reconsidered``.
* ``verification_control_events``: the administrators' switch for new school-email
  verifications, as an append-only history (``unibridge_reject_change``, as for audit logs). No
  row means verification is on, as before this migration.

Additive. The downgrade refuses while any new notification type or switch history exists: the
0011 schema can't hold them, and the switch history is an audit record that must not be dropped
silently.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-28 23:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TYPES = (
    "connection_request_received",
    "connection_request_accepted",
    "new_message",
    "question_answered",
    "answer_marked_helpful",
    "verification_completed",
    "security_alert",
    "moderation_notice",
    "report_received",
)
NEW_TYPES = OLD_TYPES + (
    "domain_request_decided",
    "verification_suspended",
    "verification_restored",
    "verification_cleared",
)

NEW_EVENTS = ('discovered', 'rediscovered', 'review_started', 'approved', 'rejected', 'reopened', 'retired', 'revoked', 'association_proposed', 'association_approved', 'association_removed', 'association_revoked', 'evidence_added', 'subdomains_changed', 'verifications_suspended', 'verifications_restored', 'verification_restored', 'verification_cleared', 'reconsidered')
OLD_EVENTS = ('discovered', 'rediscovered', 'review_started', 'approved', 'rejected', 'reopened', 'retired', 'revoked', 'association_proposed', 'association_approved', 'association_removed', 'association_revoked', 'evidence_added', 'subdomains_changed', 'verifications_suspended', 'verifications_restored', 'verification_restored', 'verification_cleared')
DOMAIN_TRANSITION_0012 = "\nCREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$\nDECLARE\n    dismissal boolean;\nBEGIN\n    -- Deployed connections (staging, production) carry unibridge.deployed = 'on' (set by the\n    -- application for every connection): there, no demo fixture can be created, approved or\n    -- relabelled, so the demo_seed evidence exemption can't be used at all.\n    IF NEW.source = 'demo_seed' AND current_setting('unibridge.deployed', true) = 'on'\n            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'\n                 OR NEW.status IS DISTINCT FROM OLD.status) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        -- New records start unreviewed; only a marked demo fixture may start approved.\n        IF NEW.status NOT IN ('discovered', 'pending_review')\n                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a new email domain starts discovered or pending_review',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF NEW.dismissed_by_import_run_id IS NOT NULL THEN\n            RAISE EXCEPTION USING MESSAGE = 'a new email domain is not dismissed',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4c-2: a name whose most recent record was revoked comes back only through an\n        -- administrator's reconsideration (the acting role set by the service layer).\n        IF (SELECT d.status FROM email_domains d\n            WHERE d.domain = NEW.domain AND d.id <> NEW.id\n            ORDER BY d.created_at DESC, d.id DESC LIMIT 1) = 'revoked'\n                AND NOT unibridge_actor_may_decide_trust() THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a revoked email domain comes back only through an administrator''s '\n                    || 'reconsideration',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.domain IS DISTINCT FROM OLD.domain THEN\n        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.source IS DISTINCT FROM OLD.source\n            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-4: the matching scope changes only while under review.\n    IF NEW.allow_subdomains IS DISTINCT FROM OLD.allow_subdomains\n            AND OLD.status <> 'pending_review' THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'subdomain policy changes only while a domain is pending review',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D3-6/D4-10: the automatic-dismissal marker is set only by a rollback dismissing a\n    -- never-reviewed candidate, and cleared by any other status change.\n    dismissal := OLD.status = 'discovered' AND NEW.status = 'rejected'\n        AND NEW.dismissed_by_import_run_id IS NOT NULL;\n    IF NEW.dismissed_by_import_run_id IS DISTINCT FROM OLD.dismissed_by_import_run_id\n            AND NEW.dismissed_by_import_run_id IS NOT NULL AND NOT dismissal THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a rollback dismissing a candidate marks it as dismissed by an import',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND NOT dismissal THEN\n        NEW.dismissed_by_import_run_id := NULL;\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n        ('discovered', 'pending_review'), ('discovered', 'rejected'),\n        ('pending_review', 'approved'),\n        ('pending_review', 'rejected'), ('rejected', 'pending_review'),\n        ('rejected', 'discovered'),\n        ('approved', 'retired'), ('approved', 'revoked')\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status\n                || ' is not allowed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-10: rediscovery only of an automatic, import-owned dismissal that nobody acted on.\n    IF OLD.status = 'rejected' AND NEW.status = 'discovered' AND (\n            OLD.dismissed_by_import_run_id IS NULL\n            OR EXISTS (SELECT 1 FROM email_domain_evidence e WHERE e.domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM domain_requests r WHERE r.email_domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM membership_verifications v WHERE v.email_domain_id = NEW.id)\n            OR EXISTS (\n                SELECT 1 FROM email_domain_events ev\n                WHERE ev.domain_id = NEW.id\n                  AND ev.event NOT IN ('discovered', 'rediscovered', 'association_proposed',\n                                       'association_removed', 'rejected')\n            )) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a candidate dismissed automatically by an import rollback, with no '\n                || 'review, evidence or request since, can be rediscovered',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-2: decisions about trust are the administrators' (role set by the service layer).\n    IF NEW.status IS DISTINCT FROM OLD.status\n            AND (NEW.status IN ('approved', 'rejected', 'retired', 'revoked')\n                 OR OLD.status = 'rejected')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can make this email domain decision',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- PD-14: approval needs institution-authored evidence (not superseded), except for a\n    -- marked demo fixture (kept out of deployed databases by the launch gate).\n    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'\n            AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.id AND e.qualifies\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n            ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'approving an email domain needs institution-authored evidence',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
# Restored by the downgrade (as left by 0011).
DOMAIN_TRANSITION_0011 = "\nCREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$\nDECLARE\n    dismissal boolean;\nBEGIN\n    -- Deployed connections (staging, production) carry unibridge.deployed = 'on' (set by the\n    -- application for every connection): there, no demo fixture can be created, approved or\n    -- relabelled, so the demo_seed evidence exemption can't be used at all.\n    IF NEW.source = 'demo_seed' AND current_setting('unibridge.deployed', true) = 'on'\n            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'\n                 OR NEW.status IS DISTINCT FROM OLD.status) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        -- New records start unreviewed; only a marked demo fixture may start approved.\n        IF NEW.status NOT IN ('discovered', 'pending_review')\n                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a new email domain starts discovered or pending_review',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF NEW.dismissed_by_import_run_id IS NOT NULL THEN\n            RAISE EXCEPTION USING MESSAGE = 'a new email domain is not dismissed',\n                ERRCODE = 'check_violation';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.domain IS DISTINCT FROM OLD.domain THEN\n        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.source IS DISTINCT FROM OLD.source\n            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-4: the matching scope changes only while under review.\n    IF NEW.allow_subdomains IS DISTINCT FROM OLD.allow_subdomains\n            AND OLD.status <> 'pending_review' THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'subdomain policy changes only while a domain is pending review',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D3-6/D4-10: the automatic-dismissal marker is set only by a rollback dismissing a\n    -- never-reviewed candidate, and cleared by any other status change.\n    dismissal := OLD.status = 'discovered' AND NEW.status = 'rejected'\n        AND NEW.dismissed_by_import_run_id IS NOT NULL;\n    IF NEW.dismissed_by_import_run_id IS DISTINCT FROM OLD.dismissed_by_import_run_id\n            AND NEW.dismissed_by_import_run_id IS NOT NULL AND NOT dismissal THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a rollback dismissing a candidate marks it as dismissed by an import',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND NOT dismissal THEN\n        NEW.dismissed_by_import_run_id := NULL;\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n        ('discovered', 'pending_review'), ('discovered', 'rejected'),\n        ('pending_review', 'approved'),\n        ('pending_review', 'rejected'), ('rejected', 'pending_review'),\n        ('rejected', 'discovered'),\n        ('approved', 'retired'), ('approved', 'revoked')\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status\n                || ' is not allowed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-10: rediscovery only of an automatic, import-owned dismissal that nobody acted on.\n    IF OLD.status = 'rejected' AND NEW.status = 'discovered' AND (\n            OLD.dismissed_by_import_run_id IS NULL\n            OR EXISTS (SELECT 1 FROM email_domain_evidence e WHERE e.domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM domain_requests r WHERE r.email_domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM membership_verifications v WHERE v.email_domain_id = NEW.id)\n            OR EXISTS (\n                SELECT 1 FROM email_domain_events ev\n                WHERE ev.domain_id = NEW.id\n                  AND ev.event NOT IN ('discovered', 'rediscovered', 'association_proposed',\n                                       'association_removed', 'rejected')\n            )) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a candidate dismissed automatically by an import rollback, with no '\n                || 'review, evidence or request since, can be rediscovered',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-2: decisions about trust are the administrators' (role set by the service layer).\n    IF NEW.status IS DISTINCT FROM OLD.status\n            AND (NEW.status IN ('approved', 'rejected', 'retired', 'revoked')\n                 OR OLD.status = 'rejected')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can make this email domain decision',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- PD-14: approval needs institution-authored evidence (not superseded), except for a\n    -- marked demo fixture (kept out of deployed databases by the launch gate).\n    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'\n            AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.id AND e.qualifies\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n            ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'approving an email domain needs institution-authored evidence',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"

APPEND_ONLY_TRIGGER = (
    "CREATE TRIGGER verification_control_events_append_only BEFORE UPDATE OR DELETE "
    "ON verification_control_events FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()"
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_notifications_notification_type"), "notifications", type_="check")
    op.create_check_constraint(
        op.f("ck_notifications_notification_type"), "notifications", _in("type", NEW_TYPES)
    )
    op.add_column(
        "domain_requests",
        sa.Column("declined_notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "domain_requests", sa.Column("accepted_notified_domain_id", sa.Uuid(), nullable=True)
    )
    op.drop_constraint(
        op.f("ck_email_domain_events_domain_event_type"), "email_domain_events", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_email_domain_events_domain_event_type"),
        "email_domain_events",
        _in("event", NEW_EVENTS),
    )
    op.execute(DOMAIN_TRANSITION_0012)
    op.create_table(
        "verification_control_events",
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role", sa.String(length=20), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(btrim(reason)) >= 3",
            name=op.f("ck_verification_control_events_reason_required"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_control_events")),
    )
    op.create_index(
        "ix_verification_control_events_created_at",
        "verification_control_events",
        ["created_at"],
        unique=False,
    )
    # unibridge_reject_change() exists since 0003 (audit logs).
    op.execute(APPEND_ONLY_TRIGGER)


def downgrade() -> None:
    conn = op.get_bind()
    held = {
        "notifications of the new types": (
            "SELECT count(*) FROM notifications WHERE " + _in("type", NEW_TYPES[len(OLD_TYPES) :])
        ),
        "verification switch history": "SELECT count(*) FROM verification_control_events",
        "reconsiderations of revoked domains": (
            "SELECT count(*) FROM email_domain_events WHERE event = 'reconsidered'"
        ),
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in held.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0012: the 0011 schema can't keep "
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "."
        )
    op.execute(
        "DROP TRIGGER IF EXISTS verification_control_events_append_only "
        "ON verification_control_events"
    )
    op.drop_index(
        "ix_verification_control_events_created_at", table_name="verification_control_events"
    )
    op.drop_table("verification_control_events")
    op.execute(DOMAIN_TRANSITION_0011)
    op.drop_constraint(
        op.f("ck_email_domain_events_domain_event_type"), "email_domain_events", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_email_domain_events_domain_event_type"),
        "email_domain_events",
        _in("event", OLD_EVENTS),
    )
    op.drop_column("domain_requests", "accepted_notified_domain_id")
    op.drop_column("domain_requests", "declined_notified_at")
    op.drop_constraint(op.f("ck_notifications_notification_type"), "notifications", type_="check")
    op.create_check_constraint(
        op.f("ck_notifications_notification_type"), "notifications", _in("type", OLD_TYPES)
    )
