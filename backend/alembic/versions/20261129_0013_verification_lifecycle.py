"""verification lifecycle: relationship at verification, alumni policy rules, expiry notices

D4d (UNIBRIDGE_D4D_VERIFICATION_LIFECYCLE_PLAN.md, D4d-1/2/7):

* ``membership_verifications.relationship_at_verification`` and
  ``university_memberships.verification_relationship``: the relationship recorded when a code-flow
  verification completed. Existing rows stay NULL, which means "no alumni extension" (D4d-1).
* ``membership_verifications.expiry_notified_at``: the one expiry notice per verification (D4d-7).
* Database rules: a record's relationship and dates are fixed once recorded, and a membership's
  verification clock and recorded relationship change only with a new verification
  (``unibridge_test_clock_allowed()`` lets local tests backdate data only on a disposable
  test database with explicit markers; see app.models.membership).
* ``notifications.type`` gains ``verification_expired``.

Additive. The downgrade refuses while any recorded relationship or expiry notice exists (the 0012
schema can't keep them).

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-29 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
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
    "domain_request_decided",
    "verification_suspended",
    "verification_restored",
    "verification_cleared",
)
NEW_TYPES = OLD_TYPES + ("verification_expired",)
RELATIONSHIPS = ("prospective", "applied", "admitted", "enrolled", "alumni")
TEST_CLOCK_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_test_clock_allowed() RETURNS boolean AS $$\n    SELECT coalesce(current_setting('unibridge.test_clock', true), '') = 'on'\n        AND coalesce(current_setting('unibridge.deployed', true), '') = 'off'\n        AND current_database() ~ '_(test|e2e)($|_)';\n$$ LANGUAGE sql STABLE\n"
VERIFICATION_STATE_0013 = "\nCREATE OR REPLACE FUNCTION unibridge_verification_state_check() RETURNS trigger AS $$\nBEGIN\n    IF TG_OP = 'INSERT' THEN\n        IF NOT ((NEW.state = 'trusted' AND NEW.source = 'code_flow')\n                OR NEW.state = 'pending_domain_review') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a verification record starts trusted (code flow) or pending review',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4d: only a completed code-flow verification records a relationship.\n        IF NEW.source <> 'code_flow' AND NEW.relationship_at_verification IS NOT NULL THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only a code-flow verification records a relationship',\n                ERRCODE = 'check_violation';\n        END IF;\n        RETURN NEW;\n    END IF;\n    -- D4d: what was checked, when, and as what relationship never changes afterwards.\n    IF (NEW.relationship_at_verification IS DISTINCT FROM OLD.relationship_at_verification\n            OR NEW.verified_at IS DISTINCT FROM OLD.verified_at\n            OR NEW.expires_at IS DISTINCT FROM OLD.expires_at)\n            AND NOT unibridge_test_clock_allowed() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a verification record''s relationship and dates are fixed when it is '\n                || 'recorded',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.state IS DISTINCT FROM OLD.state\n            AND NEW.state IN ('trusted', 'suspended', 'cleared')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can change whether a verification is trusted',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
MEMBERSHIP_CLOCK_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_membership_verification_clock() RETURNS trigger AS $$\nBEGIN\n    IF (NEW.verification_relationship IS DISTINCT FROM OLD.verification_relationship\n            OR NEW.verification_expires_at IS DISTINCT FROM OLD.verification_expires_at)\n            AND NEW.verified_at IS NOT DISTINCT FROM OLD.verified_at\n            AND NEW.current_verification_id IS NOT DISTINCT FROM OLD.current_verification_id\n            AND NOT unibridge_test_clock_allowed() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a membership''s verification clock and recorded relationship change only '\n                || 'with a new verification',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
MEMBERSHIP_CLOCK_TRIGGER = "CREATE TRIGGER university_memberships_verification_clock BEFORE UPDATE ON university_memberships FOR EACH ROW EXECUTE FUNCTION unibridge_membership_verification_clock()"
# Restored by the downgrade (as left by 0011).
VERIFICATION_STATE_0011 = "\nCREATE OR REPLACE FUNCTION unibridge_verification_state_check() RETURNS trigger AS $$\nBEGIN\n    IF TG_OP = 'INSERT' THEN\n        IF NOT ((NEW.state = 'trusted' AND NEW.source = 'code_flow')\n                OR NEW.state = 'pending_domain_review') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a verification record starts trusted (code flow) or pending review',\n                ERRCODE = 'check_violation';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.state IS DISTINCT FROM OLD.state\n            AND NEW.state IN ('trusted', 'suspended', 'cleared')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can change whether a verification is trusted',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.add_column(
        "membership_verifications",
        sa.Column("relationship_at_verification", sa.String(length=40), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_membership_verifications_relationship_at_verification"),
        "membership_verifications",
        _in("relationship_at_verification", RELATIONSHIPS),
    )
    op.add_column(
        "membership_verifications",
        sa.Column("expiry_notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "university_memberships",
        sa.Column("verification_relationship", sa.String(length=40), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_university_memberships_verification_relationship"),
        "university_memberships",
        _in("verification_relationship", RELATIONSHIPS),
    )
    op.drop_constraint(op.f("ck_notifications_notification_type"), "notifications", type_="check")
    op.create_check_constraint(
        op.f("ck_notifications_notification_type"), "notifications", _in("type", NEW_TYPES)
    )
    op.execute(TEST_CLOCK_FUNCTION)
    op.execute(VERIFICATION_STATE_0013)
    op.execute(MEMBERSHIP_CLOCK_FUNCTION)
    op.execute(MEMBERSHIP_CLOCK_TRIGGER)


def downgrade() -> None:
    conn = op.get_bind()
    held = {
        "recorded relationships": (
            "SELECT count(*) FROM membership_verifications "
            "WHERE relationship_at_verification IS NOT NULL"
        ),
        "expiry notices": (
            "SELECT count(*) FROM notifications WHERE type = 'verification_expired'"
        ),
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in held.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0013: the 0012 schema can't keep "
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "."
        )
    op.execute(
        "DROP TRIGGER IF EXISTS university_memberships_verification_clock ON university_memberships"
    )
    op.execute("DROP FUNCTION IF EXISTS unibridge_membership_verification_clock()")
    op.execute(VERIFICATION_STATE_0011)
    op.execute("DROP FUNCTION IF EXISTS unibridge_test_clock_allowed()")
    op.drop_constraint(op.f("ck_notifications_notification_type"), "notifications", type_="check")
    op.create_check_constraint(
        op.f("ck_notifications_notification_type"), "notifications", _in("type", OLD_TYPES)
    )
    op.drop_constraint(
        op.f("ck_university_memberships_verification_relationship"),
        "university_memberships",
        type_="check",
    )
    op.drop_column("university_memberships", "verification_relationship")
    op.drop_column("membership_verifications", "expiry_notified_at")
    op.drop_constraint(
        op.f("ck_membership_verifications_relationship_at_verification"),
        "membership_verifications",
        type_="check",
    )
    op.drop_column("membership_verifications", "relationship_at_verification")
