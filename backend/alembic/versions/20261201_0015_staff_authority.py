"""staff authority in the database: roles, grants, staff grants and sessions, trust contexts

Security plan, stages A and B (docs/UNIBRIDGE_PRODUCTION_SECURITY_CI_PLAN.md):

* Ownership: every object belongs to ``unibridge_owner`` (objects created earlier by a login are
  handed over). Runtime roles (``unibridge_app``, ``unibridge_staff``, ``unibridge_maintenance``)
  get exactly the grants listed in ``app.db.privileges`` (frozen here), and nothing else: no
  CREATE, no ownership, no EXECUTE on functions beyond the named ones.
* ``staff_grants``, ``staff_grant_events``, ``staff_sessions``, ``staff_action_contexts`` and the
  ``unibridge_deployment`` marker (inserted as *deployed*: fail closed).
* Trust decisions no longer trust the ``unibridge.actor_role`` setting:
  ``unibridge_actor_may_decide_trust()`` needs the staff database role plus an administrator
  context with a fresh step-up, created only by ``unibridge_staff_begin`` from a valid staff
  session. Seeding needs a non-deployed marker.
* New guards: account roles and statuses (``users_guard``), the membership trust cache
  (deferred), code-flow verifications (approved domain and link, not paused), and audit actors
  (``unibridge_bind_actor``). Append-only history is deletable only by the maintenance role.

Requires the roles from ``db/roles.sql`` and ``db/database.sql`` (stops with instructions if
they're missing). The downgrade refuses on a database marked deployed or holding staff grants or
sessions.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-01 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = ("unibridge_owner", "unibridge_app", "unibridge_staff", "unibridge_maintenance")
RUNTIME = "unibridge_app, unibridge_staff, unibridge_maintenance"

# --- Frozen copies (app.models.staff, app.models.safety, app.db.privileges at 0015) ----------
FUNCTION_0 = '\nCREATE OR REPLACE FUNCTION public.unibridge_is_deployed() RETURNS boolean\nLANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$\n    -- Fails closed: no row means deployed.\n    SELECT coalesce((SELECT d.deployed FROM public.unibridge_deployment d WHERE d.id = 1), true);\n$$\n'
FUNCTION_1 = '\nCREATE OR REPLACE FUNCTION public.unibridge_staff_actor()\nRETURNS TABLE (user_id uuid, role text, step_up boolean)\nLANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\n    SELECT c.user_id, c.role::text, c.step_up\n    FROM public.staff_action_contexts c\n    WHERE c.backend_pid = pg_catalog.pg_backend_pid()\n      AND c.xact_id = pg_catalog.pg_current_xact_id_if_assigned()::text::bigint;\n$$\n'
FUNCTION_2 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_begin(p_token_hash text)\nRETURNS TABLE (user_id uuid, role text, step_up boolean)\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;\n    v_user uuid;\n    v_role text;\n    v_step_up boolean;\n    v_session uuid;\nBEGIN\n    SELECT s.id, s.user_id, g.role,\n           coalesce(s.step_up_at > pg_catalog.now() - interval '5 minutes', false)\n      INTO v_session, v_user, v_role, v_step_up\n      FROM public.staff_sessions s\n      JOIN public.staff_grants g ON g.user_id = s.user_id AND g.revoked_at IS NULL\n      JOIN public.users u ON u.id = s.user_id AND u.status = 'active'\n     WHERE s.token_hash = p_token_hash\n       AND s.revoked_at IS NULL\n       AND s.expires_at > pg_catalog.now();\n    IF v_session IS NULL THEN\n        RAISE EXCEPTION USING MESSAGE = 'no valid staff session',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n\n    DELETE FROM public.staff_action_contexts c\n    WHERE (c.backend_pid = pg_catalog.pg_backend_pid() AND c.xact_id <> v_xact)\n       OR c.created_at < pg_catalog.now() - interval '1 day';\n    INSERT INTO public.staff_action_contexts\n        (backend_pid, xact_id, user_id, role, step_up, session_id)\n    VALUES (pg_catalog.pg_backend_pid(), v_xact, v_user, v_role, v_step_up, v_session)\n    ON CONFLICT (backend_pid, xact_id) DO UPDATE SET\n        user_id = EXCLUDED.user_id, role = EXCLUDED.role, step_up = EXCLUDED.step_up,\n        session_id = EXCLUDED.session_id, created_at = pg_catalog.now();\n\n    UPDATE public.staff_sessions s SET last_seen_at = pg_catalog.now() WHERE s.id = v_session;\n    RETURN QUERY SELECT v_user, v_role, v_step_up;\nEND;\n$$\n"
FUNCTION_3 = "\nCREATE OR REPLACE FUNCTION public.unibridge_seed_begin() RETURNS void\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;\n    v_user uuid := NULL;\n    v_role text := 'seed';\n    v_step_up boolean := true;\n    v_session uuid := NULL;\nBEGIN\n    IF public.unibridge_is_deployed() THEN\n        RAISE EXCEPTION USING MESSAGE = 'demo seeding is not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n\n    DELETE FROM public.staff_action_contexts c\n    WHERE (c.backend_pid = pg_catalog.pg_backend_pid() AND c.xact_id <> v_xact)\n       OR c.created_at < pg_catalog.now() - interval '1 day';\n    INSERT INTO public.staff_action_contexts\n        (backend_pid, xact_id, user_id, role, step_up, session_id)\n    VALUES (pg_catalog.pg_backend_pid(), v_xact, v_user, v_role, v_step_up, v_session)\n    ON CONFLICT (backend_pid, xact_id) DO UPDATE SET\n        user_id = EXCLUDED.user_id, role = EXCLUDED.role, step_up = EXCLUDED.step_up,\n        session_id = EXCLUDED.session_id, created_at = pg_catalog.now();\n\nEND;\n$$\n"
FUNCTION_4 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_dev_session(p_user uuid, p_token_hash text)\nRETURNS void\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF public.unibridge_is_deployed() THEN\n        RAISE EXCEPTION USING MESSAGE = 'development staff sessions are refused when deployed',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NOT EXISTS (SELECT 1 FROM public.staff_grants g\n                   WHERE g.user_id = p_user AND g.revoked_at IS NULL) THEN\n        RAISE EXCEPTION USING MESSAGE = 'not a staff member', ERRCODE = 'insufficient_privilege';\n    END IF;\n    INSERT INTO public.staff_sessions (id, user_id, token_hash, expires_at, step_up_at)\n    VALUES (pg_catalog.gen_random_uuid(), p_user, p_token_hash,\n            pg_catalog.now() + interval '1 hour', pg_catalog.now());\nEND;\n$$\n"
FUNCTION_5 = "\nCREATE OR REPLACE FUNCTION public.unibridge_apply_staff_role(\n    p_user uuid, p_role text, p_actor uuid\n) RETURNS void\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_previous text;\nBEGIN\n    SELECT g.role INTO v_previous FROM public.staff_grants g\n    WHERE g.user_id = p_user AND g.revoked_at IS NULL FOR UPDATE;\n    IF p_role = 'user' THEN\n        UPDATE public.staff_grants g SET revoked_at = pg_catalog.now()\n        WHERE g.user_id = p_user AND g.revoked_at IS NULL;\n        UPDATE public.staff_sessions s SET revoked_at = pg_catalog.now()\n        WHERE s.user_id = p_user AND s.revoked_at IS NULL;\n    ELSE\n        INSERT INTO public.staff_grants (user_id, role, granted_by_id)\n        VALUES (p_user, p_role, p_actor)\n        ON CONFLICT (user_id) DO UPDATE SET role = EXCLUDED.role, revoked_at = NULL,\n            granted_at = pg_catalog.now(), granted_by_id = EXCLUDED.granted_by_id;\n    END IF;\n    UPDATE public.users u SET role = p_role WHERE u.id = p_user;\n    IF v_previous IS DISTINCT FROM NULLIF(p_role, 'user') THEN\n        INSERT INTO public.staff_grant_events (id, user_id, event, role, actor_id)\n        VALUES (pg_catalog.gen_random_uuid(), p_user,\n                CASE WHEN p_role = 'user' THEN 'revoked'\n                     WHEN v_previous IS NULL THEN 'granted' ELSE 'changed' END,\n                NULLIF(p_role, 'user'), p_actor);\n    END IF;\nEND;\n$$\n"
FUNCTION_6 = "\nCREATE OR REPLACE FUNCTION public.unibridge_set_staff_role(p_user uuid, p_role text)\nRETURNS void\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_actor uuid;\nBEGIN\n    SELECT a.user_id INTO v_actor FROM public.unibridge_staff_actor() a\n    WHERE a.role = 'admin' AND a.step_up;\n    IF v_actor IS NULL THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator with a fresh step-up can change staff roles',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF p_role NOT IN ('user', 'moderator', 'admin') THEN\n        RAISE EXCEPTION USING MESSAGE = 'unknown role', ERRCODE = 'check_violation';\n    END IF;\n    PERFORM public.unibridge_apply_staff_role(p_user, p_role, v_actor);\nEND;\n$$\n"
FUNCTION_7 = "\nCREATE OR REPLACE FUNCTION public.unibridge_seed_staff_role(p_user uuid, p_role text)\nRETURNS void\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF public.unibridge_is_deployed() THEN\n        RAISE EXCEPTION USING MESSAGE = 'demo staff accounts are refused when deployed',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    PERFORM public.unibridge_apply_staff_role(p_user, p_role, NULL);\nEND;\n$$\n"
FUNCTION_8 = "\nCREATE OR REPLACE FUNCTION public.unibridge_bind_actor() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_row jsonb := pg_catalog.to_jsonb(NEW);\n    v_actor text := v_row ->> TG_ARGV[0];\n    v_role text := CASE WHEN TG_ARGV[1] <> '' THEN v_row ->> TG_ARGV[1] END;\n    v_mode text := TG_ARGV[2];\n    v_ctx_user uuid;\n    v_ctx_role text;\nBEGIN\n    IF TG_OP = 'UPDATE' AND v_actor IS NOT DISTINCT FROM (pg_catalog.to_jsonb(OLD) ->> TG_ARGV[0])\n            THEN\n        RETURN NEW;\n    END IF;\n    IF current_user = 'unibridge_staff' THEN\n        SELECT a.user_id, a.role INTO v_ctx_user, v_ctx_role\n        FROM public.unibridge_staff_actor() a WHERE a.role IN ('moderator', 'admin');\n        IF v_ctx_role IS NULL THEN\n            RAISE EXCEPTION USING\n                MESSAGE = TG_TABLE_NAME || ': a staff write needs an authenticated staff actor',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF v_mode = 'admin' AND v_ctx_role <> 'admin' THEN\n            RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ': administrators only',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF v_actor IS NOT NULL AND v_actor <> v_ctx_user::text THEN\n            RAISE EXCEPTION USING\n                MESSAGE = TG_TABLE_NAME || ': the recorded actor must be the authenticated '\n                    || 'staff member',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF v_role IN ('moderator', 'admin') AND v_role <> v_ctx_role THEN\n            RAISE EXCEPTION USING\n                MESSAGE = TG_TABLE_NAME || ': the recorded role must be the actor''s staff role',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    ELSIF current_user IN ('unibridge_app', 'unibridge_maintenance') THEN\n        IF v_mode IN ('moderator', 'admin') THEN\n            RAISE EXCEPTION USING MESSAGE = 'only staff write ' || TG_TABLE_NAME,\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF v_mode = 'staff_actor' AND v_actor IS NOT NULL THEN\n            RAISE EXCEPTION USING\n                MESSAGE = TG_TABLE_NAME || ': only staff record a deciding actor',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF v_role IN ('moderator', 'admin') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = TG_TABLE_NAME || ': the public service can''t record a staff actor',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$\n"
FUNCTION_9 = "\nCREATE OR REPLACE FUNCTION public.unibridge_user_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN NEW;\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        IF NEW.role <> 'user' THEN\n            RAISE EXCEPTION USING MESSAGE = 'new accounts are never staff',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.role IS DISTINCT FROM OLD.role THEN\n        RAISE EXCEPTION USING MESSAGE = 'roles change only through unibridge_set_staff_role',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status OR NEW.status_until IS DISTINCT FROM OLD.status_until\n            THEN\n        IF current_user = 'unibridge_staff' THEN\n            IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                           WHERE a.role IN ('moderator', 'admin')) THEN\n                RAISE EXCEPTION USING\n                    MESSAGE = 'account status changes need an authenticated staff actor',\n                    ERRCODE = 'insufficient_privilege';\n            END IF;\n        ELSIF NOT (NEW.status = 'active' AND OLD.status <> 'active'\n                   AND OLD.status_until IS NOT NULL AND OLD.status_until <= pg_catalog.now()\n                   AND (NEW.status_until IS NULL\n                        OR NEW.status_until IS NOT DISTINCT FROM OLD.status_until)) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'the public service only lifts a restriction that has ended',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$\n"
FUNCTION_10 = "\nCREATE OR REPLACE FUNCTION public.unibridge_membership_trust_check() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_state text;\n    v_current uuid;\nBEGIN\n    -- Constrains the runtime roles; the owner (migrations, reviewed maintenance) is trusted.\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN NULL;\n    END IF;\n    -- The row as it is at commit, not as this (possibly earlier) statement left it.\n    SELECT m.verification_state::text, m.current_verification_id INTO v_state, v_current\n    FROM public.university_memberships m WHERE m.id = NEW.id;\n    IF v_state IS NULL THEN\n        RETURN NULL;\n    END IF;\n    IF NOT EXISTS (\n        SELECT 1 FROM public.membership_verifications v\n        WHERE v.id = v_current AND v.membership_id = NEW.id AND v.state::text = v_state\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a membership''s verification state must match its current verification '\n                || 'record',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NULL;\nEND;\n$$\n"
FUNCTION_11 = "\nCREATE OR REPLACE FUNCTION public.unibridge_code_flow_check() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF NEW.state <> 'trusted' OR NEW.source <> 'code_flow' THEN\n        RETURN NEW;\n    END IF;\n    IF NOT EXISTS (\n        SELECT 1 FROM public.email_domains d\n        JOIN public.email_domain_institutions a ON a.domain_id = d.id\n        WHERE d.id = NEW.email_domain_id AND a.university_id = NEW.university_id\n          AND d.status = 'approved' AND a.status = 'approved'\n          AND NOT (d.source = 'demo_seed' AND public.unibridge_is_deployed())\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a code-flow verification needs an approved domain and link',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF coalesce((SELECT e.paused FROM public.verification_control_events e\n                 ORDER BY e.created_at DESC, e.id DESC LIMIT 1), false) THEN\n        RAISE EXCEPTION USING MESSAGE = 'verification is paused',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NEW;\nEND;\n$$\n"
ACTOR_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_actor_may_decide_trust() RETURNS boolean\nLANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$\n    SELECT EXISTS (\n        SELECT 1 FROM public.unibridge_staff_actor() a\n        WHERE (a.role = 'admin' AND a.step_up\n               AND pg_catalog.pg_has_role(current_user, 'unibridge_staff', 'USAGE'))\n           OR (a.role = 'seed' AND NOT public.unibridge_is_deployed())\n    );\n$$\n"
APPEND_ONLY_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_reject_change() RETURNS trigger AS $$\nBEGIN\n    IF TG_OP = 'DELETE' AND current_user = 'unibridge_maintenance' THEN\n        RETURN OLD;\n    END IF;\n    RAISE EXCEPTION USING\n        MESSAGE = TG_TABLE_NAME || ' is append-only (' || TG_OP || ' rejected)',\n        ERRCODE = 'insufficient_privilege';\nEND;\n$$ LANGUAGE plpgsql\n"
FUNCTIONS = (FUNCTION_0, FUNCTION_1, FUNCTION_2, FUNCTION_3, FUNCTION_4, FUNCTION_5, FUNCTION_6, FUNCTION_7, FUNCTION_8, FUNCTION_9, FUNCTION_10, FUNCTION_11)
TRIGGERS = ('CREATE TRIGGER users_guard BEFORE INSERT OR UPDATE ON users FOR EACH ROW EXECUTE FUNCTION '
 'unibridge_user_guard()',
 'CREATE CONSTRAINT TRIGGER university_memberships_trust_check AFTER INSERT OR UPDATE OF '
 'verification_state, current_verification_id ON university_memberships DEFERRABLE INITIALLY '
 'DEFERRED FOR EACH ROW EXECUTE FUNCTION unibridge_membership_trust_check()',
 'CREATE TRIGGER membership_verifications_code_flow BEFORE INSERT ON membership_verifications '
 'FOR EACH ROW EXECUTE FUNCTION unibridge_code_flow_check()',
 'CREATE TRIGGER audit_logs_bind_actor BEFORE INSERT OR UPDATE OF actor_id ON audit_logs FOR '
 "EACH ROW EXECUTE FUNCTION unibridge_bind_actor('actor_id', 'actor_role', 'any')",
 'CREATE TRIGGER email_domain_events_bind_actor BEFORE INSERT OR UPDATE OF actor_id ON '
 "email_domain_events FOR EACH ROW EXECUTE FUNCTION unibridge_bind_actor('actor_id', "
 "'actor_role', 'any')",
 'CREATE TRIGGER verification_control_events_bind_actor BEFORE INSERT OR UPDATE OF actor_id ON '
 "verification_control_events FOR EACH ROW EXECUTE FUNCTION unibridge_bind_actor('actor_id', "
 "'actor_role', 'admin')",
 'CREATE TRIGGER moderation_actions_bind_actor BEFORE INSERT OR UPDATE OF moderator_id ON '
 "moderation_actions FOR EACH ROW EXECUTE FUNCTION unibridge_bind_actor('moderator_id', "
 "'moderator_role', 'moderator')",
 'CREATE TRIGGER report_notes_bind_actor BEFORE INSERT OR UPDATE OF author_id ON report_notes '
 "FOR EACH ROW EXECUTE FUNCTION unibridge_bind_actor('author_id', 'author_role', 'moderator')",
 'CREATE TRIGGER domain_requests_bind_actor BEFORE INSERT OR UPDATE OF decided_by_id ON '
 "domain_requests FOR EACH ROW EXECUTE FUNCTION unibridge_bind_actor('decided_by_id', '', "
 "'staff_actor')",
 'CREATE TRIGGER membership_verifications_bind_actor BEFORE INSERT OR UPDATE OF '
 'state_changed_by_id ON membership_verifications FOR EACH ROW EXECUTE FUNCTION '
 "unibridge_bind_actor('state_changed_by_id', '', 'staff_actor')",
 'CREATE TRIGGER email_domain_institutions_bind_actor BEFORE INSERT OR UPDATE OF '
 'approved_by_id ON email_domain_institutions FOR EACH ROW EXECUTE FUNCTION '
 "unibridge_bind_actor('approved_by_id', '', 'staff_actor')",
 'CREATE TRIGGER staff_grant_events_append_only BEFORE UPDATE OR DELETE ON staff_grant_events '
 'FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()')
TABLE_GRANTS = {'answer_votes': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                  'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'answers': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
             'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'audit_logs': {'unibridge_app': 'SELECT, INSERT',
                'unibridge_maintenance': 'SELECT, DELETE',
                'unibridge_staff': 'SELECT, INSERT'},
 'auth_tokens': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                 'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'connection_requests': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                         'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'connections': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                 'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'conversation_feedback': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                           'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'conversation_participants': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                               'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'conversations': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                   'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'courses': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
             'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'directory_import_changes': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                              'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'directory_import_runs': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                           'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'domain_requests': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                     'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'email_domain_events': {'unibridge_app': 'SELECT, INSERT',
                         'unibridge_maintenance': 'SELECT, DELETE',
                         'unibridge_staff': 'SELECT, INSERT'},
 'email_domain_evidence': {'unibridge_app': 'SELECT',
                           'unibridge_maintenance': 'SELECT, DELETE',
                           'unibridge_staff': 'SELECT, INSERT'},
 'email_domain_institutions': {'unibridge_app': 'SELECT, INSERT, UPDATE',
                               'unibridge_staff': 'SELECT, INSERT, UPDATE'},
 'email_domains': {'unibridge_app': 'SELECT, INSERT, UPDATE',
                   'unibridge_staff': 'SELECT, INSERT, UPDATE'},
 'email_outbox': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                  'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'email_provider_events': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                           'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'email_suppressions': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                        'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'institution_groups': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                        'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'interests': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
               'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'legacy_university_email_domains': {'unibridge_app': 'SELECT', 'unibridge_staff': 'SELECT'},
 'majors': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
            'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'membership_verifications': {'unibridge_app': 'SELECT, INSERT, UPDATE',
                              'unibridge_staff': 'SELECT, INSERT, UPDATE'},
 'messages': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
              'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'metrics_daily': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                   'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'moderation_actions': {'unibridge_app': 'SELECT', 'unibridge_staff': 'SELECT, INSERT'},
 'notifications': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                   'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'questions': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
               'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'rate_limit_buckets': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                        'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'report_notes': {'unibridge_maintenance': 'SELECT, DELETE',
                  'unibridge_staff': 'SELECT, INSERT'},
 'reports': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
             'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'sanctioned_identifiers': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                            'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'saved_answers': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                   'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'saved_profiles': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                    'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'saved_questions': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                     'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'saved_universities': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                        'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'skills': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
            'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'staff_action_contexts': {},
 'staff_grant_events': {'unibridge_maintenance': 'SELECT, DELETE', 'unibridge_staff': 'SELECT'},
 'staff_grants': {'unibridge_staff': 'SELECT'},
 'staff_sessions': {},
 'student_profiles': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                      'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'unibridge_deployment': {'unibridge_app': 'SELECT',
                          'unibridge_maintenance': 'SELECT',
                          'unibridge_staff': 'SELECT'},
 'universities': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                  'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'university_majors': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                       'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'university_memberships': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                            'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'user_activity_days': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                        'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'user_blocks': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                 'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'user_courses': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                  'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'user_intended_majors': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                          'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'user_interests': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                    'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'user_preferences': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                      'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'user_sessions': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                   'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'user_skills': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                 'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'users': {'unibridge_app': 'SELECT, INSERT, DELETE', 'unibridge_staff': 'SELECT'},
 'verification_control_events': {'unibridge_app': 'SELECT',
                                 'unibridge_maintenance': 'SELECT, DELETE',
                                 'unibridge_staff': 'SELECT, INSERT'},
 'verification_requests': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                           'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'}}
USER_COLUMNS_APP = ('email', 'email_canonical', 'password_hash', 'status', 'status_until', 'email_verified_at', 'onboarding_completed_at', 'onboarding_goals', 'age_confirmed_at', 'terms_accepted_at', 'is_demo', 'last_active_date', 'updated_at')
USER_COLUMNS_STAFF = ('status', 'status_until', 'updated_at')
FUNCTION_GRANTS = {'unibridge_actor_may_decide_trust()': ('unibridge_app',
                                        'unibridge_staff',
                                        'unibridge_maintenance'),
 'unibridge_apply_staff_role(uuid, text, uuid)': (),
 'unibridge_is_deployed()': ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance'),
 'unibridge_seed_begin()': ('unibridge_app', 'unibridge_staff'),
 'unibridge_seed_staff_role(uuid, text)': ('unibridge_app', 'unibridge_staff'),
 'unibridge_set_staff_role(uuid, text)': ('unibridge_staff',),
 'unibridge_staff_actor()': ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance'),
 'unibridge_staff_begin(text)': ('unibridge_staff',),
 'unibridge_staff_dev_session(uuid, text)': ('unibridge_staff',),
 'unibridge_test_clock_allowed()': ('unibridge_app',
                                    'unibridge_staff',
                                    'unibridge_maintenance')}
REVOKE_ALL_FUNCTIONS = "DO $$ DECLARE f regprocedure; BEGIN FOR f IN SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'public' AND p.proname LIKE 'unibridge%' LOOP EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, unibridge_app, unibridge_staff, unibridge_maintenance', f); END LOOP; END $$"
OLD_ACTOR_FUNCTION = '\nCREATE OR REPLACE FUNCTION unibridge_actor_may_decide_trust() RETURNS boolean AS $$\n    -- The acting role is set per transaction by the service layer (app.services.domains),\n    -- never from request input. \'seed\' (demo fixtures) only counts on a non-deployed connection.\n    -- coalesce: on a connection that never set the role, current_setting() is NULL, and a NULL\n    -- here would make "IF NOT ..." skip the refusal. Unset means "not an administrator".\n    SELECT coalesce(current_setting(\'unibridge.actor_role\', true), \'\') = \'admin\'\n        OR (coalesce(current_setting(\'unibridge.actor_role\', true), \'\') = \'seed\'\n            AND coalesce(current_setting(\'unibridge.deployed\', true), \'\') <> \'on\');\n$$ LANGUAGE sql STABLE\n'
OLD_APPEND_ONLY_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_reject_change() RETURNS trigger AS $$\nBEGIN\n    IF TG_OP = 'DELETE' AND current_setting('unibridge.audit_maintenance', true) = 'on' THEN\n        RETURN OLD;\n    END IF;\n    RAISE EXCEPTION USING\n        MESSAGE = TG_TABLE_NAME || ' is append-only (' || TG_OP || ' rejected)',\n        ERRCODE = 'insufficient_privilege';\nEND;\n$$ LANGUAGE plpgsql\n"
NEW_TABLES = (
    "staff_action_contexts",
    "staff_sessions",
    "staff_grant_events",
    "staff_grants",
    "unibridge_deployment",
)


def _require_roles(conn: sa.Connection) -> None:
    found = conn.scalar(
        sa.text("SELECT count(*) FROM pg_roles WHERE rolname = ANY(CAST(:r AS text[]))"),
        {"r": list(ROLES)},
    )
    if found != len(ROLES):
        raise RuntimeError(
            "Migration 0015 needs the UniBridge database roles. As the cluster administrator run "
            "backend/db/roles.sql, then backend/db/database.sql on this database, then migrate "
            "again as unibridge_migrator (see docs/UNIBRIDGE_PRODUCTION_SECURITY_CI_PLAN.md)."
        )


def _hand_over_ownership(conn: sa.Connection) -> None:
    """Objects created before the role split belong to a login; give them to the owner. Runs as
    the session's login (the previous owner, a member of unibridge_owner)."""
    stray = conn.scalar(
        sa.text(
            "SELECT count(*) FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace "
            "AND c.relkind IN ('r', 'S', 'v', 'm', 'p') "
            "AND pg_get_userbyid(c.relowner) <> 'unibridge_owner'"
        )
    ) + conn.scalar(
        sa.text(
            "SELECT count(*) FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace "
            "AND p.proname LIKE 'unibridge%' AND pg_get_userbyid(p.proowner) <> 'unibridge_owner'"
        )
    )
    if not stray:
        return
    op.execute("RESET ROLE")
    op.execute(
        "DO $$ DECLARE r record; BEGIN "
        "FOR r IN SELECT c.relname, c.relkind FROM pg_class c "
        "WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm') "
        "AND pg_get_userbyid(c.relowner) <> 'unibridge_owner' LOOP "
        "EXECUTE format('ALTER %s public.%I OWNER TO unibridge_owner', "
        "CASE r.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' "
        "ELSE 'TABLE' END, r.relname); END LOOP; "
        "FOR r IN SELECT p.oid::regprocedure AS f FROM pg_proc p "
        "WHERE p.pronamespace = 'public'::regnamespace AND p.proname LIKE 'unibridge%' "
        "AND pg_get_userbyid(p.proowner) <> 'unibridge_owner' LOOP "
        "EXECUTE format('ALTER FUNCTION %s OWNER TO unibridge_owner', r.f); END LOOP; END $$"
    )
    op.execute("SET LOCAL ROLE unibridge_owner")


def _grant(conn: sa.Connection) -> None:
    tables = list(
        conn.execute(
            sa.text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars()
    )
    for table in sorted(tables):
        op.execute(f"REVOKE ALL ON TABLE {table} FROM PUBLIC, {RUNTIME}")
        if table == "alembic_version":
            op.execute(f"GRANT SELECT ON TABLE {table} TO unibridge_app, unibridge_staff")
            continue
        if table not in TABLE_GRANTS:
            raise RuntimeError(f"table {table} has no privilege classification")
        for role, privileges in TABLE_GRANTS[table].items():
            op.execute(f"GRANT {privileges} ON TABLE {table} TO {role}")
    op.execute(f"GRANT UPDATE ({', '.join(USER_COLUMNS_APP)}) ON TABLE users TO unibridge_app")
    op.execute(
        f"GRANT UPDATE ({', '.join(USER_COLUMNS_STAFF)}) ON TABLE users TO unibridge_staff"
    )
    op.execute(REVOKE_ALL_FUNCTIONS)
    for function, granted in FUNCTION_GRANTS.items():
        if granted:
            op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO {', '.join(granted)}")
    op.execute("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO unibridge_app, unibridge_staff")


def upgrade() -> None:
    conn = op.get_bind()
    _require_roles(conn)
    _hand_over_ownership(conn)
    op.create_table(
        "staff_grants",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column(
            "granted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("granted_by_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role IN ('moderator', 'admin')", name=op.f("ck_staff_grants_staff_role")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_staff_grants_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_staff_grants")),
    )
    op.create_table(
        "staff_grant_events",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("event", sa.String(length=20), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_staff_grant_events")),
    )
    op.create_table(
        "staff_sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("step_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(token_hash) = 64", name=op.f("ck_staff_sessions_token_hash_length")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_staff_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_staff_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_staff_sessions_token_hash")),
    )
    op.create_index(op.f("ix_staff_sessions_user_id"), "staff_sessions", ["user_id"])
    op.create_table(
        "staff_action_contexts",
        sa.Column("backend_pid", sa.Integer(), nullable=False),
        sa.Column("xact_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("step_up", sa.Boolean(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("backend_pid", "xact_id", name=op.f("pk_staff_action_contexts")),
    )
    op.create_table(
        "unibridge_deployment",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("deployed", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_unibridge_deployment_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_unibridge_deployment")),
    )
    # Fail closed: a database is deployed until its operator says otherwise.
    op.execute("INSERT INTO unibridge_deployment (id, deployed) VALUES (1, true)")
    for statement in (*FUNCTIONS, ACTOR_FUNCTION, APPEND_ONLY_FUNCTION, *TRIGGERS):
        op.execute(statement)
    _grant(conn)


def downgrade() -> None:
    conn = op.get_bind()
    held = {
        "the database is marked deployed": "SELECT count(*) FROM unibridge_deployment "
        "WHERE deployed",
        "staff grants": "SELECT count(*) FROM staff_grants",
        "staff sessions": "SELECT count(*) FROM staff_sessions",
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in held.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0015 (it would remove the database's staff authority): "
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "."
        )
    for trigger in TRIGGERS:
        name = trigger.split("TRIGGER ", 1)[1].split()[0]
        table = trigger.split(" ON ", 1)[1].split()[0]
        op.execute(f"DROP TRIGGER IF EXISTS {name} ON {table}")
    op.execute(OLD_ACTOR_FUNCTION)
    op.execute(OLD_APPEND_ONLY_FUNCTION)
    for signature in (
        "unibridge_set_staff_role(uuid, text)",
        "unibridge_seed_staff_role(uuid, text)",
        "unibridge_apply_staff_role(uuid, text, uuid)",
        "unibridge_staff_dev_session(uuid, text)",
        "unibridge_seed_begin()",
        "unibridge_staff_begin(text)",
        "unibridge_staff_actor()",
        "unibridge_bind_actor()",
        "unibridge_user_guard()",
        "unibridge_membership_trust_check()",
        "unibridge_code_flow_check()",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {signature}")
    for table in NEW_TABLES:
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS unibridge_is_deployed()")
    # Grants are left in place: they only narrow what the runtime roles may do.
