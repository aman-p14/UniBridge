"""What each runtime database role may do, table by table (security plan, stage A).

The single source of truth for grants. Applied by migration 0015 (a frozen copy) and by the test
harness after it builds the schema from the models; ``tests/test_db_privileges.py`` checks the
two agree with each other and with this registry, and that every table is classified.

Every new table must be added here, and every migration that adds one must grant it (the
migration-equality test catches a migration that forgets).

Roles (``db/roles.sql``): ``unibridge_app`` (public API and the worker's maintenance),
``unibridge_staff`` (staff service), ``unibridge_mailer`` (email delivery, stage D1: the only role
that receives verification codes), ``unibridge_maintenance`` (reviewed manual purges of
append-only audit history).
``unibridge_owner`` owns everything and needs no grants.

Narrowest where trust is decided:

* staff grants, sessions and action contexts: nothing for the public role; the staff role reads
  grants only, and writes all three only through definer functions;
* append-only audit history: insert and read, never update or delete (maintenance may delete);
* trust decisions (domain and link status, verification state): both roles may write rows, but
  only an authenticated administrator context passes the triggers (``app.models.staff``);
* ``users.role``: no runtime role may update it (``unibridge_set_staff_role`` only);
  ``users.status``: column grant plus the ``users_guard`` trigger.
"""

from __future__ import annotations

APP = "unibridge_app"
STAFF = "unibridge_staff"
MAILER = "unibridge_mailer"
MAINTENANCE = "unibridge_maintenance"
RUNTIME_ROLES = (APP, STAFF, MAILER, MAINTENANCE)

FULL = "SELECT, INSERT, UPDATE, DELETE"
READ = "SELECT"
APPEND = "SELECT, INSERT"
WRITE = "SELECT, INSERT, UPDATE"

# Tables written as ordinary member or content data by both services.
_SHARED = (
    "answer_votes",
    "answers",
    "auth_tokens",
    "connection_requests",
    "connections",
    "conversation_feedback",
    "conversation_participants",
    "conversations",
    "courses",
    "email_provider_events",
    "interests",
    "messages",
    "metrics_daily",
    "notifications",
    "questions",
    "rate_limit_buckets",
    "reports",
    "sanctioned_identifiers",
    "saved_answers",
    "saved_profiles",
    "saved_questions",
    "saved_universities",
    "skills",
    "student_profiles",
    "user_activity_days",
    "user_blocks",
    "user_courses",
    "user_intended_majors",
    "user_interests",
    "user_preferences",
    "user_sessions",
    "user_skills",
    "domain_requests",
)

TABLES: dict[str, dict[str, str]] = {
    **{table: {APP: FULL, STAFF: FULL} for table in _SHARED},
    # Email delivery (stage D1): the mailer claims and finishes outbox rows, reads what the
    # pre-send checks need, and records suppressions. Outbox pruning is maintenance (app).
    "email_outbox": {APP: FULL, STAFF: FULL, MAILER: "SELECT, UPDATE"},
    "email_suppressions": {APP: FULL, STAFF: FULL, MAILER: WRITE},
    "university_memberships": {APP: FULL, STAFF: FULL, MAILER: READ},
    # Member verification (stage D1): requests are read-only; they, their proofs and attempts
    # are written only by definer functions, and redemptions are owner-only.
    "verification_requests": {APP: READ, STAFF: READ, MAILER: READ},
    "verification_proofs": {},
    "verification_redemptions": {},
    # Append-only audit history (triggers also refuse UPDATE/DELETE).
    "audit_logs": {APP: APPEND, STAFF: APPEND, MAINTENANCE: "SELECT, DELETE"},
    "email_domain_events": {APP: APPEND, STAFF: APPEND, MAINTENANCE: "SELECT, DELETE"},
    "email_domain_evidence": {APP: READ, STAFF: APPEND, MAINTENANCE: "SELECT, DELETE"},
    "report_notes": {STAFF: APPEND, MAINTENANCE: "SELECT, DELETE"},
    "verification_control_events": {
        APP: READ,
        STAFF: APPEND,
        MAILER: READ,
        MAINTENANCE: "SELECT, DELETE",
    },
    "staff_grant_events": {STAFF: READ, MAINTENANCE: "SELECT, DELETE"},
    "moderation_actions": {APP: READ, STAFF: APPEND},
    # Trust state: writes pass only the triggers' checks. Members only propose (stage D3: a new
    # candidate domain or link, through the triggers' unreviewed-only rules); staff review.
    "email_domains": {APP: APPEND, STAFF: WRITE, MAILER: READ},
    "email_domain_institutions": {APP: APPEND, STAFF: WRITE, MAILER: READ},
    "membership_verifications": {APP: WRITE, STAFF: WRITE},
    "legacy_university_email_domains": {APP: READ, STAFF: READ},
    # Staff authority: written only through definer functions.
    "staff_grants": {STAFF: READ},
    "staff_sessions": {},
    "staff_action_contexts": {},
    # Stage C: passkeys (public keys are not secret), challenges, enrollments, history, keys.
    "staff_credentials": {STAFF: READ},
    "staff_challenges": {STAFF: READ},
    "staff_enrollments": {},
    "staff_auth_events": {STAFF: READ, MAINTENANCE: "SELECT, DELETE"},
    "staff_attestation_keys": {},
    # Directory (stage C): members read and suggest (the universities_guard trigger allows only
    # unpublished, inactive, user-submitted rows); imports, validation and publication are staff
    # operations, and publication needs an administrator with a fresh step-up.
    "universities": {APP: APPEND, STAFF: FULL},
    "institution_groups": {APP: READ, STAFF: FULL},
    "majors": {APP: READ, STAFF: FULL},
    "university_majors": {APP: READ, STAFF: FULL},
    # Official programs (IPEDS Completions): read by members; written by the staff service in an
    # administrator's session, published only after review (university_programs_guard).
    "university_programs": {APP: READ, STAFF: FULL},
    "directory_import_runs": {APP: READ, STAFF: FULL},
    "directory_import_changes": {APP: READ, STAFF: FULL},
    # D5: reviewer decisions and background import jobs (administrators' staff sessions only;
    # unibridge_directory_review_guard stamps who and refuses deletes).
    "directory_review_decisions": {STAFF: WRITE},
    "directory_import_jobs": {STAFF: WRITE},
    "unibridge_deployment": {APP: READ, STAFF: READ, MAILER: READ, MAINTENANCE: READ},
    # Accounts: column grants below.
    "users": {APP: "SELECT, INSERT, DELETE", STAFF: READ},
}

USER_COLUMNS_APP = (
    "email",
    "email_canonical",
    "password_hash",
    "status",
    "status_until",
    "email_verified_at",
    "onboarding_completed_at",
    "onboarding_goals",
    "age_confirmed_at",
    "terms_accepted_at",
    "is_demo",
    "last_active_date",
    "updated_at",
)
USER_COLUMNS_STAFF = ("status", "status_until", "updated_at")

# EXECUTE on the security functions (everything else: owner only). Trigger helpers are called
# by the triggers as the writing role, so both runtime roles need them.
FUNCTIONS: dict[str, tuple[str, ...]] = {
    "unibridge_is_deployed()": (APP, STAFF, MAILER, MAINTENANCE),
    "unibridge_staff_actor()": (APP, STAFF, MAINTENANCE),
    "unibridge_actor_may_decide_trust()": (APP, STAFF, MAINTENANCE),
    "unibridge_test_clock_allowed()": (APP, STAFF, MAINTENANCE),
    "unibridge_seed_begin()": (APP, STAFF),
    "unibridge_staff_begin(text)": (STAFF,),
    "unibridge_staff_dev_session(uuid, text)": (STAFF,),
    "unibridge_set_staff_role(uuid, text)": (STAFF,),
    "unibridge_apply_staff_role(uuid, text, uuid)": (),
    "unibridge_seed_staff_role(uuid, text)": (APP, STAFF),
    # Stage C ceremonies: the staff service only; each needs the service's attestation.
    "unibridge_staff_challenge_open(text, uuid, text)": (STAFF,),
    "unibridge_staff_sign_in(uuid, bytea, bigint, text, text, text, text)": (STAFF,),
    "unibridge_staff_step_up(uuid, bytea, bigint, text, text, text)": (STAFF,),
    "unibridge_staff_credential_add(text, uuid, bytea, bytea, bigint, text, text, text, text)": (
        STAFF,
    ),
    "unibridge_staff_credential_revoke(uuid)": (STAFF,),
    "unibridge_staff_session_close(text)": (STAFF,),
    "unibridge_staff_mac_ok(text, text, text)": (),
    # Stage D1: member verification. Issue and redeem are the public API's; only the mailer
    # receives a code; the derivations and the counter name are owner-only.
    "unibridge_verification_token(bytea)": (),
    "unibridge_verification_code(bytea)": (),
    "unibridge_verification_counter(uuid)": (),
    "unibridge_verification_issue(uuid, uuid, text, text, uuid, integer, integer)": (APP,),
    "unibridge_verification_release(uuid, text, text)": (MAILER,),
    "unibridge_verification_redeem_code(uuid, uuid, text)": (APP,),
    "unibridge_verification_redeem_token(uuid, text)": (APP,),
    "unibridge_verification_sweep()": (APP,),
    # Called by the membership_verifications_redeemed trigger as the inserting role.
    "unibridge_verification_consume(uuid, uuid, text, text, uuid, text, uuid)": (APP, STAFF),
    # Shared row locks for confirmation (the public role can't lock rows it can't update).
    "unibridge_hold_domain(uuid)": (APP, STAFF),
    "unibridge_hold_link(uuid, uuid)": (APP, STAFF),
}


REVOKE_ALL_FUNCTIONS = (
    "DO $$ DECLARE f regprocedure; BEGIN "
    "FOR f IN SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n "
    "ON n.oid = p.pronamespace WHERE n.nspname = 'public' AND p.proname LIKE 'unibridge%' "
    "LOOP EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, unibridge_app, "
    "unibridge_staff, unibridge_mailer, unibridge_maintenance', f); END LOOP; END $$"
)


def statements(tables: list[str]) -> list[str]:
    """GRANT/REVOKE statements for the given existing tables (run as the owner)."""
    roles = ", ".join(RUNTIME_ROLES)
    out: list[str] = []
    for table in sorted(tables):
        if table == "alembic_version":
            out.append(f"REVOKE ALL ON TABLE {table} FROM PUBLIC, {roles}")
            out.append(f"GRANT SELECT ON TABLE {table} TO {APP}, {STAFF}")
            continue
        if table not in TABLES:
            raise KeyError(f"table {table} has no privilege classification (app.db.privileges)")
        out.append(f"REVOKE ALL ON TABLE {table} FROM PUBLIC, {roles}")
        for role, privileges in TABLES[table].items():
            out.append(f"GRANT {privileges} ON TABLE {table} TO {role}")
    if "users" in tables:
        out.append(f"GRANT UPDATE ({', '.join(USER_COLUMNS_APP)}) ON TABLE users TO {APP}")
        out.append(f"GRANT UPDATE ({', '.join(USER_COLUMNS_STAFF)}) ON TABLE users TO {STAFF}")
    # Every UniBridge function: owner only, then the named grants (trigger functions need no
    # EXECUTE to fire).
    out.append(REVOKE_ALL_FUNCTIONS)
    for function, granted in FUNCTIONS.items():
        if granted:
            out.append(f"GRANT EXECUTE ON FUNCTION {function} TO {', '.join(granted)}")
    out.append(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {APP}, {STAFF}")
    return out
