"""staff domain review: database-enforced administrator decisions, subdomain policy,
rediscovery of import-dismissed candidates

D4a (UNIBRIDGE_D4_EMAIL_VERIFICATION_PLAN.md, D4-2/4/10):

* ``unibridge_actor_may_decide_trust()``: the acting role the service layer sets per transaction
  (``unibridge.actor_role``; ``seed`` counts only on a non-deployed connection). The triggers now
  require it for every trust decision: a domain becoming approved, rejected, retired or revoked
  (or leaving ``rejected``); a link becoming approved, removed or revoked; a verification record
  becoming trusted, suspended or cleared by an update. A forgotten check in application code
  can't grant or end trust.
* Subdomain policy changes only while ``pending_review`` (D4-4).
* Rediscovery (D4-10): ``email_domains.dismissed_by_import_run_id`` and
  ``email_domain_institutions.ended_by_import_run_id`` mark what a rollback ended automatically.
  Only such records can go ``rejected → discovered`` / ``removed → proposed``, and only with no
  evidence, request, verification or staff event since; any other status change clears the mark.
* New event type ``rediscovered``. New verification records start trusted (code flow) or pending.

Additive. Downgrade restores the 0010 rules exactly, and refuses while any rollback marker or
rediscovery exists (the older rules can't represent them).

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-28 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_EVENTS = ('discovered', 'review_started', 'approved', 'rejected', 'reopened', 'retired', 'revoked', 'association_proposed', 'association_approved', 'association_removed', 'association_revoked', 'evidence_added', 'subdomains_changed', 'verifications_suspended', 'verifications_restored', 'verification_restored', 'verification_cleared')
NEW_EVENTS = ('discovered', 'rediscovered', 'review_started', 'approved', 'rejected', 'reopened', 'retired', 'revoked', 'association_proposed', 'association_approved', 'association_removed', 'association_revoked', 'evidence_added', 'subdomains_changed', 'verifications_suspended', 'verifications_restored', 'verification_restored', 'verification_cleared')

ACTOR_FUNCTION = '\nCREATE OR REPLACE FUNCTION unibridge_actor_may_decide_trust() RETURNS boolean AS $$\n    -- The acting role is set per transaction by the service layer (app.services.domains),\n    -- never from request input. \'seed\' (demo fixtures) only counts on a non-deployed connection.\n    -- coalesce: on a connection that never set the role, current_setting() is NULL, and a NULL\n    -- here would make "IF NOT ..." skip the refusal. Unset means "not an administrator".\n    SELECT coalesce(current_setting(\'unibridge.actor_role\', true), \'\') = \'admin\'\n        OR (coalesce(current_setting(\'unibridge.actor_role\', true), \'\') = \'seed\'\n            AND coalesce(current_setting(\'unibridge.deployed\', true), \'\') <> \'on\');\n$$ LANGUAGE sql STABLE\n'
DOMAIN_TRANSITION_0011 = "\nCREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$\nDECLARE\n    dismissal boolean;\nBEGIN\n    -- Deployed connections (staging, production) carry unibridge.deployed = 'on' (set by the\n    -- application for every connection): there, no demo fixture can be created, approved or\n    -- relabelled, so the demo_seed evidence exemption can't be used at all.\n    IF NEW.source = 'demo_seed' AND current_setting('unibridge.deployed', true) = 'on'\n            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'\n                 OR NEW.status IS DISTINCT FROM OLD.status) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        -- New records start unreviewed; only a marked demo fixture may start approved.\n        IF NEW.status NOT IN ('discovered', 'pending_review')\n                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a new email domain starts discovered or pending_review',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF NEW.dismissed_by_import_run_id IS NOT NULL THEN\n            RAISE EXCEPTION USING MESSAGE = 'a new email domain is not dismissed',\n                ERRCODE = 'check_violation';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.domain IS DISTINCT FROM OLD.domain THEN\n        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.source IS DISTINCT FROM OLD.source\n            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-4: the matching scope changes only while under review.\n    IF NEW.allow_subdomains IS DISTINCT FROM OLD.allow_subdomains\n            AND OLD.status <> 'pending_review' THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'subdomain policy changes only while a domain is pending review',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D3-6/D4-10: the automatic-dismissal marker is set only by a rollback dismissing a\n    -- never-reviewed candidate, and cleared by any other status change.\n    dismissal := OLD.status = 'discovered' AND NEW.status = 'rejected'\n        AND NEW.dismissed_by_import_run_id IS NOT NULL;\n    IF NEW.dismissed_by_import_run_id IS DISTINCT FROM OLD.dismissed_by_import_run_id\n            AND NEW.dismissed_by_import_run_id IS NOT NULL AND NOT dismissal THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a rollback dismissing a candidate marks it as dismissed by an import',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND NOT dismissal THEN\n        NEW.dismissed_by_import_run_id := NULL;\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n        ('discovered', 'pending_review'), ('discovered', 'rejected'),\n        ('pending_review', 'approved'),\n        ('pending_review', 'rejected'), ('rejected', 'pending_review'),\n        ('rejected', 'discovered'),\n        ('approved', 'retired'), ('approved', 'revoked')\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status\n                || ' is not allowed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-10: rediscovery only of an automatic, import-owned dismissal that nobody acted on.\n    IF OLD.status = 'rejected' AND NEW.status = 'discovered' AND (\n            OLD.dismissed_by_import_run_id IS NULL\n            OR EXISTS (SELECT 1 FROM email_domain_evidence e WHERE e.domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM domain_requests r WHERE r.email_domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM membership_verifications v WHERE v.email_domain_id = NEW.id)\n            OR EXISTS (\n                SELECT 1 FROM email_domain_events ev\n                WHERE ev.domain_id = NEW.id\n                  AND ev.event NOT IN ('discovered', 'rediscovered', 'association_proposed',\n                                       'association_removed', 'rejected')\n            )) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a candidate dismissed automatically by an import rollback, with no '\n                || 'review, evidence or request since, can be rediscovered',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-2: decisions about trust are the administrators' (role set by the service layer).\n    IF NEW.status IS DISTINCT FROM OLD.status\n            AND (NEW.status IN ('approved', 'rejected', 'retired', 'revoked')\n                 OR OLD.status = 'rejected')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can make this email domain decision',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- PD-14: approval needs institution-authored evidence (not superseded), except for a\n    -- marked demo fixture (kept out of deployed databases by the launch gate).\n    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'\n            AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.id AND e.qualifies\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n            ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'approving an email domain needs institution-authored evidence',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
ASSOCIATION_CHECK_0011 = "\nCREATE OR REPLACE FUNCTION unibridge_domain_association_check() RETURNS trigger AS $$\nDECLARE\n    rollback_end boolean;\nBEGIN\n    IF TG_OP = 'INSERT' AND NEW.ended_by_import_run_id IS NOT NULL THEN\n        RAISE EXCEPTION USING MESSAGE = 'a new domain association has not ended',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF TG_OP = 'UPDATE' THEN\n        rollback_end := OLD.status = 'proposed' AND NEW.status = 'removed'\n            AND NEW.ended_by_import_run_id IS NOT NULL;\n        IF NEW.ended_by_import_run_id IS DISTINCT FROM OLD.ended_by_import_run_id\n                AND NEW.ended_by_import_run_id IS NOT NULL AND NOT rollback_end THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only a rollback ending a proposed association marks it as '\n                    || 'ended by an import',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF NEW.status IS DISTINCT FROM OLD.status AND NOT rollback_end THEN\n            NEW.ended_by_import_run_id := NULL;\n        END IF;\n        IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n            ('proposed', 'approved'), ('proposed', 'removed'),\n            ('approved', 'removed'), ('approved', 'revoked'),\n            ('removed', 'proposed')\n        ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'domain association status ' || OLD.status || ' -> ' || NEW.status\n                    || ' is not allowed',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4-10: a link comes back only if a rollback ended it and its domain was rediscovered.\n        IF OLD.status = 'removed' AND NEW.status = 'proposed' AND (\n                OLD.ended_by_import_run_id IS NULL\n                OR NOT EXISTS (SELECT 1 FROM email_domains d\n                               WHERE d.id = NEW.domain_id AND d.status = 'discovered')) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an association ended by an import rollback can be proposed again',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF OLD.status <> 'proposed' AND OLD.status <> 'removed'\n                AND (NEW.scope IS DISTINCT FROM OLD.scope\n                     OR NEW.group_id IS DISTINCT FROM OLD.group_id) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a reviewed domain association keeps its scope and group',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4-2: approving, ending and revoking links are the administrators' decisions.\n        IF NEW.status IS DISTINCT FROM OLD.status\n                AND NEW.status IN ('approved', 'removed', 'revoked')\n                AND NOT unibridge_actor_may_decide_trust() THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator can make this domain association decision',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    IF TG_OP = 'INSERT' AND NEW.status <> 'proposed'\n            AND NOT EXISTS (SELECT 1 FROM email_domains d\n                            WHERE d.id = NEW.domain_id AND d.source = 'demo_seed')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can create a reviewed domain association',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NEW.status = 'approved' AND (TG_OP = 'INSERT' OR OLD.status <> 'approved') THEN\n        -- PD-14: evidence about this institution (or, shared, its group), not superseded,\n        -- unless the domain is a marked demo fixture on a non-deployed connection.\n        IF NOT EXISTS (SELECT 1 FROM email_domains d\n                       WHERE d.id = NEW.domain_id AND d.source = 'demo_seed'\n                         AND current_setting('unibridge.deployed', true) IS DISTINCT FROM 'on')\n           AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.domain_id AND e.qualifies\n                  AND ((NEW.scope = 'institution' AND e.university_id = NEW.university_id)\n                       OR (NEW.scope = 'shared' AND e.group_id = NEW.group_id))\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n           ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'approving a domain association needs institution-authored evidence',\n                ERRCODE = 'check_violation';\n        END IF;\n    END IF;\n    IF NEW.status = 'approved' THEN\n        -- Serialize approvals of the same domain so concurrent ones can't mix scopes.\n        PERFORM 1 FROM email_domains WHERE id = NEW.domain_id FOR UPDATE;\n        IF EXISTS (\n            SELECT 1 FROM email_domain_institutions other\n            WHERE other.domain_id = NEW.domain_id\n              AND other.university_id <> NEW.university_id\n              AND other.status = 'approved'\n              AND (NEW.scope = 'institution' OR other.scope = 'institution'\n                   OR other.group_id IS DISTINCT FROM NEW.group_id)\n        ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'an institution domain has one institution; a shared domain has one '\n                    || 'group and no institution-scope association',\n                ERRCODE = 'unique_violation';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
VERIFICATION_STATE_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_verification_state_check() RETURNS trigger AS $$\nBEGIN\n    IF TG_OP = 'INSERT' THEN\n        IF NOT ((NEW.state = 'trusted' AND NEW.source = 'code_flow')\n                OR NEW.state = 'pending_domain_review') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a verification record starts trusted (code flow) or pending review',\n                ERRCODE = 'check_violation';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.state IS DISTINCT FROM OLD.state\n            AND NEW.state IN ('trusted', 'suspended', 'cleared')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can change whether a verification is trusted',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
VERIFICATION_STATE_TRIGGER = 'CREATE TRIGGER membership_verifications_state_check BEFORE INSERT OR UPDATE ON membership_verifications FOR EACH ROW EXECUTE FUNCTION unibridge_verification_state_check()'
# Restored by the downgrade (as left by 0010 and 0007).
DOMAIN_TRANSITION_0010 = "\nCREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$\nBEGIN\n    -- Deployed connections (staging, production) carry unibridge.deployed = 'on' (set by the\n    -- application for every connection): there, no demo fixture can be created, approved or\n    -- relabelled, so the demo_seed evidence exemption can't be used at all.\n    IF NEW.source = 'demo_seed' AND current_setting('unibridge.deployed', true) = 'on'\n            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'\n                 OR NEW.status IS DISTINCT FROM OLD.status) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        -- New records start unreviewed; only a marked demo fixture may start approved.\n        IF NEW.status NOT IN ('discovered', 'pending_review')\n                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a new email domain starts discovered or pending_review',\n                ERRCODE = 'check_violation';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.domain IS DISTINCT FROM OLD.domain THEN\n        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.source IS DISTINCT FROM OLD.source\n            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n        ('discovered', 'pending_review'), ('discovered', 'rejected'),\n        ('pending_review', 'approved'),\n        ('pending_review', 'rejected'), ('rejected', 'pending_review'),\n        ('approved', 'retired'), ('approved', 'revoked')\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status\n                || ' is not allowed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- PD-14: approval needs institution-authored evidence (not superseded), except for a\n    -- marked demo fixture (kept out of deployed databases by the launch gate).\n    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'\n            AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.id AND e.qualifies\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n            ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'approving an email domain needs institution-authored evidence',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
ASSOCIATION_CHECK_0007 = "\nCREATE OR REPLACE FUNCTION unibridge_domain_association_check() RETURNS trigger AS $$\nBEGIN\n    IF TG_OP = 'UPDATE' THEN\n        IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n            ('proposed', 'approved'), ('proposed', 'removed'),\n            ('approved', 'removed'), ('approved', 'revoked')\n        ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'domain association status ' || OLD.status || ' -> ' || NEW.status\n                    || ' is not allowed',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF OLD.status <> 'proposed' AND (NEW.scope IS DISTINCT FROM OLD.scope\n                OR NEW.group_id IS DISTINCT FROM OLD.group_id) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a reviewed domain association keeps its scope and group',\n                ERRCODE = 'check_violation';\n        END IF;\n    END IF;\n    IF NEW.status = 'approved' AND (TG_OP = 'INSERT' OR OLD.status <> 'approved') THEN\n        -- PD-14: evidence about this institution (or, shared, its group), not superseded,\n        -- unless the domain is a marked demo fixture on a non-deployed connection.\n        IF NOT EXISTS (SELECT 1 FROM email_domains d\n                       WHERE d.id = NEW.domain_id AND d.source = 'demo_seed'\n                         AND current_setting('unibridge.deployed', true) IS DISTINCT FROM 'on')\n           AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.domain_id AND e.qualifies\n                  AND ((NEW.scope = 'institution' AND e.university_id = NEW.university_id)\n                       OR (NEW.scope = 'shared' AND e.group_id = NEW.group_id))\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n           ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'approving a domain association needs institution-authored evidence',\n                ERRCODE = 'check_violation';\n        END IF;\n    END IF;\n    IF NEW.status = 'approved' THEN\n        -- Serialize approvals of the same domain so concurrent ones can't mix scopes.\n        PERFORM 1 FROM email_domains WHERE id = NEW.domain_id FOR UPDATE;\n        IF EXISTS (\n            SELECT 1 FROM email_domain_institutions other\n            WHERE other.domain_id = NEW.domain_id\n              AND other.university_id <> NEW.university_id\n              AND other.status = 'approved'\n              AND (NEW.scope = 'institution' OR other.scope = 'institution'\n                   OR other.group_id IS DISTINCT FROM NEW.group_id)\n        ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'an institution domain has one institution; a shared domain has one '\n                    || 'group and no institution-scope association',\n                ERRCODE = 'unique_violation';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.add_column("email_domains", sa.Column("dismissed_by_import_run_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_email_domains_dismissed_by_import_run_id_directory_import_runs"),
        "email_domains",
        "directory_import_runs",
        ["dismissed_by_import_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "email_domain_institutions", sa.Column("ended_by_import_run_id", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        op.f("fk_email_domain_institutions_ended_by_import_run_id_directory_import_runs"),
        "email_domain_institutions",
        "directory_import_runs",
        ["ended_by_import_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        op.f("ck_email_domain_events_domain_event_type"), "email_domain_events", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_email_domain_events_domain_event_type"),
        "email_domain_events",
        _in("event", NEW_EVENTS),
    )
    op.execute(ACTOR_FUNCTION)
    op.execute(DOMAIN_TRANSITION_0011)
    op.execute(ASSOCIATION_CHECK_0011)
    op.execute(VERIFICATION_STATE_FUNCTION)
    op.execute(VERIFICATION_STATE_TRIGGER)


def downgrade() -> None:
    conn = op.get_bind()
    held = {
        "candidates dismissed by an import rollback": (
            "SELECT count(*) FROM email_domains WHERE dismissed_by_import_run_id IS NOT NULL"
        ),
        "links ended by an import rollback": (
            "SELECT count(*) FROM email_domain_institutions WHERE ended_by_import_run_id IS NOT NULL"
        ),
        "rediscoveries": "SELECT count(*) FROM email_domain_events WHERE event = 'rediscovered'",
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in held.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0011: the 0010 rules can't represent "
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "."
        )
    op.execute(
        "DROP TRIGGER IF EXISTS membership_verifications_state_check ON membership_verifications"
    )
    op.execute("DROP FUNCTION IF EXISTS unibridge_verification_state_check()")
    op.execute(DOMAIN_TRANSITION_0010)
    op.execute(ASSOCIATION_CHECK_0007)
    op.execute("DROP FUNCTION IF EXISTS unibridge_actor_may_decide_trust()")
    op.drop_constraint(
        op.f("ck_email_domain_events_domain_event_type"), "email_domain_events", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_email_domain_events_domain_event_type"),
        "email_domain_events",
        _in("event", OLD_EVENTS),
    )
    op.drop_constraint(
        op.f("fk_email_domain_institutions_ended_by_import_run_id_directory_import_runs"),
        "email_domain_institutions",
        type_="foreignkey",
    )
    op.drop_column("email_domain_institutions", "ended_by_import_run_id")
    op.drop_constraint(
        op.f("fk_email_domains_dismissed_by_import_run_id_directory_import_runs"),
        "email_domains",
        type_="foreignkey",
    )
    op.drop_column("email_domains", "dismissed_by_import_run_id")
