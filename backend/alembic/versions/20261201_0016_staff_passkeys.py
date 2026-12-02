"""staff passkeys: credentials, challenges, enrollments, attested sessions; narrower directory

Security plan, stage C (docs/UNIBRIDGE_PRODUCTION_SECURITY_CI_PLAN.md):

* ``staff_credentials`` (passkey public keys), ``staff_challenges`` (database-generated, single
  use, five minutes), ``staff_enrollments`` (one-time, CLI-issued), ``staff_auth_events``
  (append-only) and ``staff_attestation_keys`` (owner-only); staff sessions record their CSRF
  hash and passkey.
* Sessions, step-ups and passkeys are created only by definer functions that check an HMAC
  attestation from the staff service (keys no runtime role can read), consume the challenge and
  move the signature counter forward. ``unibridge_staff_begin`` also returns the CSRF hash and
  refuses sessions whose passkey was revoked.
* ``users_guard``: a staff account's status changes only by an administrator with a fresh
  step-up. ``universities_guard``: members only suggest unpublished institutions; publication,
  activation and deletion need an administrator with a fresh step-up.
* Directory grants narrowed: the public role reads the directory and may only insert
  suggestions; groups, majors, imports and their changes are staff-written.

Needs pgcrypto (HMAC, random challenges), a trusted extension the owner creates. The downgrade
refuses on a database marked deployed or holding passkeys, enrollments or authentication history.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-01 23:48:00.447712

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUNTIME = "unibridge_app, unibridge_staff, unibridge_maintenance"

# --- Frozen copies (app.models.staff, app.db.privileges at 0016) ----------------------------
BEGIN_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_begin(p_token_hash text)\nRETURNS TABLE (user_id uuid, role text, step_up boolean, csrf_hash text)\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;\n    v_user uuid;\n    v_role text;\n    v_step_up boolean;\n    v_session uuid;\n    v_csrf text;\nBEGIN\n    SELECT s.id, s.user_id, g.role,\n           coalesce(s.step_up_at > pg_catalog.now() - interval '5 minutes', false), s.csrf_hash\n      INTO v_session, v_user, v_role, v_step_up, v_csrf\n      FROM public.staff_sessions s\n      JOIN public.staff_grants g ON g.user_id = s.user_id AND g.revoked_at IS NULL\n      JOIN public.users u ON u.id = s.user_id AND u.status = 'active'\n     WHERE s.token_hash = p_token_hash\n       AND s.revoked_at IS NULL\n       AND s.expires_at > pg_catalog.now()\n       AND (s.credential_id IS NULL OR EXISTS (\n            SELECT 1 FROM public.staff_credentials c\n            WHERE c.id = s.credential_id AND c.revoked_at IS NULL));\n    IF v_session IS NULL THEN\n        RAISE EXCEPTION USING MESSAGE = 'no valid staff session',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n\n    DELETE FROM public.staff_action_contexts c\n    WHERE (c.backend_pid = pg_catalog.pg_backend_pid() AND c.xact_id <> v_xact)\n       OR c.created_at < pg_catalog.now() - interval '1 day';\n    INSERT INTO public.staff_action_contexts\n        (backend_pid, xact_id, user_id, role, step_up, session_id)\n    VALUES (pg_catalog.pg_backend_pid(), v_xact, v_user, v_role, v_step_up, v_session)\n    ON CONFLICT (backend_pid, xact_id) DO UPDATE SET\n        user_id = EXCLUDED.user_id, role = EXCLUDED.role, step_up = EXCLUDED.step_up,\n        session_id = EXCLUDED.session_id, created_at = pg_catalog.now();\n\n    UPDATE public.staff_sessions s SET last_seen_at = pg_catalog.now() WHERE s.id = v_session;\n    RETURN QUERY SELECT v_user, v_role, v_step_up, v_csrf;\nEND;\n$$\n"
USER_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_user_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN NEW;\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        IF NEW.role <> 'user' THEN\n            RAISE EXCEPTION USING MESSAGE = 'new accounts are never staff',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.role IS DISTINCT FROM OLD.role THEN\n        RAISE EXCEPTION USING MESSAGE = 'roles change only through unibridge_set_staff_role',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status OR NEW.status_until IS DISTINCT FROM OLD.status_until\n            THEN\n        IF current_user = 'unibridge_staff' THEN\n            IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                           WHERE a.role IN ('moderator', 'admin')) THEN\n                RAISE EXCEPTION USING\n                    MESSAGE = 'account status changes need an authenticated staff actor',\n                    ERRCODE = 'insufficient_privilege';\n            END IF;\n            IF EXISTS (SELECT 1 FROM public.staff_grants g\n                       WHERE g.user_id = NEW.id AND g.revoked_at IS NULL)\n                    AND NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                                    WHERE a.role = 'admin' AND a.step_up) THEN\n                RAISE EXCEPTION USING\n                    MESSAGE = 'only an administrator with a fresh step-up can restrict a staff '\n                        || 'account',\n                    ERRCODE = 'insufficient_privilege';\n            END IF;\n        ELSIF NOT (NEW.status = 'active' AND OLD.status <> 'active'\n                   AND OLD.status_until IS NOT NULL AND OLD.status_until <= pg_catalog.now()\n                   AND (NEW.status_until IS NULL\n                        OR NEW.status_until IS NOT DISTINCT FROM OLD.status_until)) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'the public service only lifts a restriction that has ended',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$\n"
FUNCTION_0 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_mac_ok(\n    p_version text, p_message text, p_mac text\n) RETURNS boolean\nLANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\n    SELECT EXISTS (\n        SELECT 1 FROM public.staff_attestation_keys k\n        WHERE k.version = p_version AND k.retired_at IS NULL\n          AND pg_catalog.encode(\n                public.hmac(pg_catalog.convert_to(p_message, 'UTF8'), k.key, 'sha256'), 'hex'\n              ) = p_mac\n    );\n$$\n"
FUNCTION_1 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_challenge_open(\n    p_purpose text, p_user uuid, p_secret_hash text\n) RETURNS TABLE (challenge_id uuid, challenge bytea, for_user uuid)\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_user uuid;\n    v_session uuid;\n    v_enrollment uuid;\n    v_id uuid := pg_catalog.gen_random_uuid();\n    v_challenge bytea := public.gen_random_bytes(32);\nBEGIN\n    DELETE FROM public.staff_challenges c WHERE c.expires_at < pg_catalog.now() - interval '1 day';\n    IF p_purpose = 'sign_in' THEN\n        SELECT u.id INTO v_user FROM public.users u\n        JOIN public.staff_grants g ON g.user_id = u.id AND g.revoked_at IS NULL\n        WHERE u.id = p_user AND u.status = 'active';\n    ELSIF p_purpose = 'step_up' THEN\n        SELECT s.user_id, s.id INTO v_user, v_session FROM public.staff_sessions s\n        JOIN public.staff_grants g ON g.user_id = s.user_id AND g.revoked_at IS NULL\n        WHERE s.token_hash = p_secret_hash AND s.revoked_at IS NULL\n          AND s.expires_at > pg_catalog.now();\n    ELSIF p_purpose = 'enroll' THEN\n        SELECT e.user_id, e.id INTO v_user, v_enrollment FROM public.staff_enrollments e\n        JOIN public.staff_grants g ON g.user_id = e.user_id AND g.revoked_at IS NULL\n        WHERE e.token_hash = p_secret_hash AND e.used_at IS NULL\n          AND e.expires_at > pg_catalog.now();\n    ELSE\n        RAISE EXCEPTION USING MESSAGE = 'unknown challenge purpose', ERRCODE = 'check_violation';\n    END IF;\n    IF v_user IS NULL THEN\n        RAISE EXCEPTION USING MESSAGE = 'no staff challenge for this request',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF (SELECT count(*) FROM public.staff_challenges c\n        WHERE c.user_id = v_user AND c.used_at IS NULL AND c.expires_at > pg_catalog.now()) >= 20\n            THEN\n        RAISE EXCEPTION USING MESSAGE = 'too many open staff challenges',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    INSERT INTO public.staff_challenges\n        (id, purpose, user_id, session_id, enrollment_id, challenge, expires_at)\n    VALUES (v_id, p_purpose, v_user, v_session, v_enrollment, v_challenge,\n            pg_catalog.now() + interval '5 minutes');\n    RETURN QUERY SELECT v_id, v_challenge, v_user;\nEND;\n$$\n"
FUNCTION_2 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_sign_in(\n    p_challenge uuid, p_credential bytea, p_sign_count bigint, p_token_hash text,\n    p_csrf_hash text, p_key_version text, p_mac text\n) RETURNS uuid\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_user uuid;\n    v_challenge_session uuid;\n    v_challenge_enrollment uuid;\n    v_used timestamptz;\n    v_expires timestamptz;\n    v_credential uuid;\n    v_owner uuid;\n    v_stored_count bigint;\n    v_session uuid;\nBEGIN\n    IF NOT public.unibridge_staff_mac_ok(p_key_version, pg_catalog.concat_ws('|', 'sign_in', p_challenge::text, pg_catalog.encode(p_credential, 'hex'), p_sign_count::text, p_token_hash, p_csrf_hash), p_mac) THEN\n        RAISE EXCEPTION USING MESSAGE = 'staff authentication is not attested',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n\n    SELECT c.user_id, c.session_id, c.enrollment_id, c.used_at, c.expires_at\n      INTO v_user, v_challenge_session, v_challenge_enrollment, v_used, v_expires\n      FROM public.staff_challenges c\n     WHERE c.id = p_challenge AND c.purpose = 'sign_in'\n       FOR UPDATE;\n    IF v_user IS NULL OR v_used IS NOT NULL OR v_expires <= pg_catalog.now() THEN\n        RAISE EXCEPTION USING MESSAGE = 'staff challenge expired, used or unknown',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    UPDATE public.staff_challenges c SET used_at = pg_catalog.now() WHERE c.id = p_challenge;\n\n    SELECT c.id, c.user_id, c.sign_count INTO v_credential, v_owner, v_stored_count\n      FROM public.staff_credentials c\n     WHERE c.credential_id = p_credential AND c.revoked_at IS NULL\n       FOR UPDATE;\n    IF v_credential IS NULL OR v_owner <> v_user THEN\n        RAISE EXCEPTION USING MESSAGE = 'unknown or revoked passkey',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF (v_stored_count > 0 OR p_sign_count > 0) AND p_sign_count <= v_stored_count THEN\n        RAISE EXCEPTION USING MESSAGE = 'passkey signature counter went backwards',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NOT EXISTS (SELECT 1 FROM public.users u\n                   JOIN public.staff_grants g ON g.user_id = u.id AND g.revoked_at IS NULL\n                   WHERE u.id = v_user AND u.status = 'active') THEN\n        RAISE EXCEPTION USING MESSAGE = 'not an active staff member',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    UPDATE public.staff_credentials c\n       SET sign_count = p_sign_count, last_used_at = pg_catalog.now()\n     WHERE c.id = v_credential;\n    v_session := pg_catalog.gen_random_uuid();\n    INSERT INTO public.staff_sessions\n        (id, user_id, token_hash, csrf_hash, credential_id, expires_at, step_up_at)\n    VALUES (v_session, v_user, p_token_hash, p_csrf_hash, v_credential,\n            pg_catalog.now() + interval '8 hours', pg_catalog.now());\n    INSERT INTO public.staff_auth_events (id, user_id, event, credential_id, session_id)\n    VALUES (pg_catalog.gen_random_uuid(), v_user, 'signed_in', v_credential, v_session);\n    RETURN v_session;\nEND;\n$$\n"
FUNCTION_3 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_step_up(\n    p_challenge uuid, p_credential bytea, p_sign_count bigint, p_token_hash text,\n    p_key_version text, p_mac text\n) RETURNS void\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_user uuid;\n    v_challenge_session uuid;\n    v_challenge_enrollment uuid;\n    v_used timestamptz;\n    v_expires timestamptz;\n    v_credential uuid;\n    v_owner uuid;\n    v_stored_count bigint;\n    v_session uuid;\nBEGIN\n    IF NOT public.unibridge_staff_mac_ok(p_key_version, pg_catalog.concat_ws('|', 'step_up', p_challenge::text, pg_catalog.encode(p_credential, 'hex'), p_sign_count::text, p_token_hash), p_mac) THEN\n        RAISE EXCEPTION USING MESSAGE = 'staff authentication is not attested',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n\n    SELECT c.user_id, c.session_id, c.enrollment_id, c.used_at, c.expires_at\n      INTO v_user, v_challenge_session, v_challenge_enrollment, v_used, v_expires\n      FROM public.staff_challenges c\n     WHERE c.id = p_challenge AND c.purpose = 'step_up'\n       FOR UPDATE;\n    IF v_user IS NULL OR v_used IS NOT NULL OR v_expires <= pg_catalog.now() THEN\n        RAISE EXCEPTION USING MESSAGE = 'staff challenge expired, used or unknown',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    UPDATE public.staff_challenges c SET used_at = pg_catalog.now() WHERE c.id = p_challenge;\n    SELECT s.id INTO v_session FROM public.staff_sessions s\n     WHERE s.token_hash = p_token_hash AND s.revoked_at IS NULL\n       AND s.expires_at > pg_catalog.now() AND s.user_id = v_user\n       FOR UPDATE;\n    IF v_session IS NULL OR v_session IS DISTINCT FROM v_challenge_session THEN\n        RAISE EXCEPTION USING MESSAGE = 'the step-up challenge belongs to another session',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n\n    SELECT c.id, c.user_id, c.sign_count INTO v_credential, v_owner, v_stored_count\n      FROM public.staff_credentials c\n     WHERE c.credential_id = p_credential AND c.revoked_at IS NULL\n       FOR UPDATE;\n    IF v_credential IS NULL OR v_owner <> v_user THEN\n        RAISE EXCEPTION USING MESSAGE = 'unknown or revoked passkey',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF (v_stored_count > 0 OR p_sign_count > 0) AND p_sign_count <= v_stored_count THEN\n        RAISE EXCEPTION USING MESSAGE = 'passkey signature counter went backwards',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NOT EXISTS (SELECT 1 FROM public.users u\n                   JOIN public.staff_grants g ON g.user_id = u.id AND g.revoked_at IS NULL\n                   WHERE u.id = v_user AND u.status = 'active') THEN\n        RAISE EXCEPTION USING MESSAGE = 'not an active staff member',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    UPDATE public.staff_credentials c\n       SET sign_count = p_sign_count, last_used_at = pg_catalog.now()\n     WHERE c.id = v_credential;\n    UPDATE public.staff_sessions s SET step_up_at = pg_catalog.now() WHERE s.id = v_session;\n    INSERT INTO public.staff_auth_events (id, user_id, event, credential_id, session_id)\n    VALUES (pg_catalog.gen_random_uuid(), v_user, 'stepped_up', v_credential, v_session);\nEND;\n$$\n"
FUNCTION_4 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_credential_add(\n    p_enrollment_hash text, p_challenge uuid, p_credential bytea, p_public_key bytea,\n    p_sign_count bigint, p_transports text, p_label text, p_key_version text, p_mac text\n) RETURNS uuid\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_user uuid;\n    v_challenge_session uuid;\n    v_challenge_enrollment uuid;\n    v_used timestamptz;\n    v_expires timestamptz;\n    v_credential uuid;\n    v_owner uuid;\n    v_stored_count bigint;\n    v_session uuid;\n    v_enrollment uuid;\nBEGIN\n    IF NOT public.unibridge_staff_mac_ok(p_key_version, pg_catalog.concat_ws('|', 'enroll', p_challenge::text, pg_catalog.encode(p_credential, 'hex'), p_sign_count::text, p_enrollment_hash, pg_catalog.encode(pg_catalog.sha256(p_public_key), 'hex')), p_mac) THEN\n        RAISE EXCEPTION USING MESSAGE = 'staff authentication is not attested',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n\n    SELECT c.user_id, c.session_id, c.enrollment_id, c.used_at, c.expires_at\n      INTO v_user, v_challenge_session, v_challenge_enrollment, v_used, v_expires\n      FROM public.staff_challenges c\n     WHERE c.id = p_challenge AND c.purpose = 'enroll'\n       FOR UPDATE;\n    IF v_user IS NULL OR v_used IS NOT NULL OR v_expires <= pg_catalog.now() THEN\n        RAISE EXCEPTION USING MESSAGE = 'staff challenge expired, used or unknown',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    UPDATE public.staff_challenges c SET used_at = pg_catalog.now() WHERE c.id = p_challenge;\n    SELECT e.id INTO v_enrollment FROM public.staff_enrollments e\n     WHERE e.token_hash = p_enrollment_hash AND e.used_at IS NULL\n       AND e.expires_at > pg_catalog.now() AND e.user_id = v_user\n       FOR UPDATE;\n    IF v_enrollment IS NULL OR v_enrollment IS DISTINCT FROM v_challenge_enrollment THEN\n        RAISE EXCEPTION USING MESSAGE = 'the enrollment is expired, used or unknown',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NOT EXISTS (SELECT 1 FROM public.staff_grants g\n                   WHERE g.user_id = v_user AND g.revoked_at IS NULL) THEN\n        RAISE EXCEPTION USING MESSAGE = 'not an active staff member',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    UPDATE public.staff_enrollments e SET used_at = pg_catalog.now() WHERE e.id = v_enrollment;\n    v_credential := pg_catalog.gen_random_uuid();\n    INSERT INTO public.staff_credentials\n        (id, user_id, credential_id, public_key, sign_count, transports, label)\n    VALUES (v_credential, v_user, p_credential, p_public_key, p_sign_count,\n            left(p_transports, 200), left(p_label, 80));\n    INSERT INTO public.staff_auth_events (id, user_id, event, credential_id)\n    VALUES (pg_catalog.gen_random_uuid(), v_user, 'enrolled', v_credential);\n    RETURN v_credential;\nEND;\n$$\n"
FUNCTION_5 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_credential_revoke(p_credential uuid)\nRETURNS void\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_actor uuid;\n    v_actor_role text;\n    v_owner uuid;\nBEGIN\n    SELECT a.user_id, a.role INTO v_actor, v_actor_role FROM public.unibridge_staff_actor() a\n    WHERE a.step_up AND a.role IN ('moderator', 'admin');\n    SELECT c.user_id INTO v_owner FROM public.staff_credentials c WHERE c.id = p_credential;\n    IF v_owner IS NULL OR v_actor IS NULL\n            OR NOT (v_actor_role = 'admin' OR v_actor = v_owner) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only the owner or an administrator, with a fresh step-up, revokes a passkey',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    UPDATE public.staff_credentials c SET revoked_at = pg_catalog.now()\n     WHERE c.id = p_credential AND c.revoked_at IS NULL;\n    UPDATE public.staff_sessions s SET revoked_at = pg_catalog.now()\n     WHERE s.credential_id = p_credential AND s.revoked_at IS NULL;\n    INSERT INTO public.staff_auth_events (id, user_id, event, credential_id, actor_id)\n    VALUES (pg_catalog.gen_random_uuid(), v_owner, 'passkey_revoked', p_credential, v_actor);\nEND;\n$$\n"
FUNCTION_6 = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_session_close(p_token_hash text)\nRETURNS void\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_user uuid;\n    v_session uuid;\nBEGIN\n    UPDATE public.staff_sessions s SET revoked_at = pg_catalog.now()\n     WHERE s.token_hash = p_token_hash AND s.revoked_at IS NULL\n    RETURNING s.user_id, s.id INTO v_user, v_session;\n    IF v_session IS NOT NULL THEN\n        INSERT INTO public.staff_auth_events (id, user_id, event, session_id)\n        VALUES (pg_catalog.gen_random_uuid(), v_user, 'signed_out', v_session);\n    END IF;\nEND;\n$$\n"
FUNCTION_7 = "\nCREATE OR REPLACE FUNCTION public.unibridge_university_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff' THEN\n        IF TG_OP <> 'INSERT' THEN\n            RAISE EXCEPTION USING MESSAGE = 'only staff change institution records',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF NEW.data_source <> 'user_submitted' OR NEW.is_active\n                OR NEW.publication_status = 'published' THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'members only suggest unpublished institutions',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF (TG_OP = 'DELETE')\n            OR (TG_OP = 'INSERT' AND (NEW.is_active OR NEW.publication_status = 'published'))\n            OR (TG_OP = 'UPDATE' AND (NEW.is_active IS DISTINCT FROM OLD.is_active\n                OR NEW.publication_status IS DISTINCT FROM OLD.publication_status)) THEN\n        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                       WHERE a.role = 'admin' AND a.step_up) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator with a fresh step-up publishes, withdraws or '\n                    || 'removes an institution',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\nEND;\n$$\n"
FUNCTIONS = (FUNCTION_0, FUNCTION_1, FUNCTION_2, FUNCTION_3, FUNCTION_4, FUNCTION_5, FUNCTION_6, FUNCTION_7)
TRIGGERS = ('CREATE TRIGGER staff_auth_events_append_only BEFORE UPDATE OR DELETE ON staff_auth_events '
 'FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()',
 'CREATE TRIGGER universities_guard BEFORE INSERT OR UPDATE OR DELETE ON universities FOR EACH '
 'ROW EXECUTE FUNCTION unibridge_university_guard()')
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
 'directory_import_changes': {'unibridge_app': 'SELECT',
                              'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'directory_import_runs': {'unibridge_app': 'SELECT',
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
 'institution_groups': {'unibridge_app': 'SELECT',
                        'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'interests': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
               'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'legacy_university_email_domains': {'unibridge_app': 'SELECT', 'unibridge_staff': 'SELECT'},
 'majors': {'unibridge_app': 'SELECT', 'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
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
 'staff_attestation_keys': {},
 'staff_auth_events': {'unibridge_maintenance': 'SELECT, DELETE', 'unibridge_staff': 'SELECT'},
 'staff_challenges': {'unibridge_staff': 'SELECT'},
 'staff_credentials': {'unibridge_staff': 'SELECT'},
 'staff_enrollments': {},
 'staff_grant_events': {'unibridge_maintenance': 'SELECT, DELETE', 'unibridge_staff': 'SELECT'},
 'staff_grants': {'unibridge_staff': 'SELECT'},
 'staff_sessions': {},
 'student_profiles': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
                      'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'unibridge_deployment': {'unibridge_app': 'SELECT',
                          'unibridge_maintenance': 'SELECT',
                          'unibridge_staff': 'SELECT'},
 'universities': {'unibridge_app': 'SELECT, INSERT',
                  'unibridge_staff': 'SELECT, INSERT, UPDATE, DELETE'},
 'university_majors': {'unibridge_app': 'SELECT',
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
OLD_TABLE_GRANTS = {'answer_votes': {'unibridge_app': 'SELECT, INSERT, UPDATE, DELETE',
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
 'unibridge_staff_challenge_open(text, uuid, text)': ('unibridge_staff',),
 'unibridge_staff_credential_add(text, uuid, bytea, bytea, bigint, text, text, text, text)': ('unibridge_staff',),
 'unibridge_staff_credential_revoke(uuid)': ('unibridge_staff',),
 'unibridge_staff_dev_session(uuid, text)': ('unibridge_staff',),
 'unibridge_staff_mac_ok(text, text, text)': (),
 'unibridge_staff_session_close(text)': ('unibridge_staff',),
 'unibridge_staff_sign_in(uuid, bytea, bigint, text, text, text, text)': ('unibridge_staff',),
 'unibridge_staff_step_up(uuid, bytea, bigint, text, text, text)': ('unibridge_staff',),
 'unibridge_test_clock_allowed()': ('unibridge_app',
                                    'unibridge_staff',
                                    'unibridge_maintenance')}
OLD_FUNCTION_GRANTS = {'unibridge_actor_may_decide_trust()': ('unibridge_app',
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
OLD_BEGIN_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_staff_begin(p_token_hash text)\nRETURNS TABLE (user_id uuid, role text, step_up boolean)\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;\n    v_user uuid;\n    v_role text;\n    v_step_up boolean;\n    v_session uuid;\nBEGIN\n    SELECT s.id, s.user_id, g.role,\n           coalesce(s.step_up_at > pg_catalog.now() - interval '5 minutes', false)\n      INTO v_session, v_user, v_role, v_step_up\n      FROM public.staff_sessions s\n      JOIN public.staff_grants g ON g.user_id = s.user_id AND g.revoked_at IS NULL\n      JOIN public.users u ON u.id = s.user_id AND u.status = 'active'\n     WHERE s.token_hash = p_token_hash\n       AND s.revoked_at IS NULL\n       AND s.expires_at > pg_catalog.now();\n    IF v_session IS NULL THEN\n        RAISE EXCEPTION USING MESSAGE = 'no valid staff session',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n\n    DELETE FROM public.staff_action_contexts c\n    WHERE (c.backend_pid = pg_catalog.pg_backend_pid() AND c.xact_id <> v_xact)\n       OR c.created_at < pg_catalog.now() - interval '1 day';\n    INSERT INTO public.staff_action_contexts\n        (backend_pid, xact_id, user_id, role, step_up, session_id)\n    VALUES (pg_catalog.pg_backend_pid(), v_xact, v_user, v_role, v_step_up, v_session)\n    ON CONFLICT (backend_pid, xact_id) DO UPDATE SET\n        user_id = EXCLUDED.user_id, role = EXCLUDED.role, step_up = EXCLUDED.step_up,\n        session_id = EXCLUDED.session_id, created_at = pg_catalog.now();\n\n    UPDATE public.staff_sessions s SET last_seen_at = pg_catalog.now() WHERE s.id = v_session;\n    RETURN QUERY SELECT v_user, v_role, v_step_up;\nEND;\n$$\n"
OLD_USER_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_user_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN NEW;\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        IF NEW.role <> 'user' THEN\n            RAISE EXCEPTION USING MESSAGE = 'new accounts are never staff',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.role IS DISTINCT FROM OLD.role THEN\n        RAISE EXCEPTION USING MESSAGE = 'roles change only through unibridge_set_staff_role',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status OR NEW.status_until IS DISTINCT FROM OLD.status_until\n            THEN\n        IF current_user = 'unibridge_staff' THEN\n            IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                           WHERE a.role IN ('moderator', 'admin')) THEN\n                RAISE EXCEPTION USING\n                    MESSAGE = 'account status changes need an authenticated staff actor',\n                    ERRCODE = 'insufficient_privilege';\n            END IF;\n        ELSIF NOT (NEW.status = 'active' AND OLD.status <> 'active'\n                   AND OLD.status_until IS NOT NULL AND OLD.status_until <= pg_catalog.now()\n                   AND (NEW.status_until IS NULL\n                        OR NEW.status_until IS NOT DISTINCT FROM OLD.status_until)) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'the public service only lifts a restriction that has ended',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$\n"
NEW_FUNCTIONS = (
    "unibridge_staff_mac_ok(text, text, text)",
    "unibridge_staff_challenge_open(text, uuid, text)",
    "unibridge_staff_sign_in(uuid, bytea, bigint, text, text, text, text)",
    "unibridge_staff_step_up(uuid, bytea, bigint, text, text, text)",
    "unibridge_staff_credential_add(text, uuid, bytea, bytea, bigint, text, text, text, text)",
    "unibridge_staff_credential_revoke(uuid)",
    "unibridge_staff_session_close(text)",
    "unibridge_university_guard()",
)


def _grant(conn: sa.Connection, tables_grants: dict, function_grants: dict) -> None:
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
        if table not in tables_grants:
            raise RuntimeError(f"table {table} has no privilege classification")
        for role, privileges in tables_grants[table].items():
            op.execute(f"GRANT {privileges} ON TABLE {table} TO {role}")
    op.execute(f"GRANT UPDATE ({', '.join(USER_COLUMNS_APP)}) ON TABLE users TO unibridge_app")
    op.execute(
        f"GRANT UPDATE ({', '.join(USER_COLUMNS_STAFF)}) ON TABLE users TO unibridge_staff"
    )
    op.execute(REVOKE_ALL_FUNCTIONS)
    for function, granted in function_grants.items():
        if granted:
            op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO {', '.join(granted)}")
    op.execute("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO unibridge_app, unibridge_staff")


def upgrade() -> None:
    conn = op.get_bind()
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('staff_attestation_keys',
    sa.Column('version', sa.String(length=10), nullable=False),
    sa.Column('key', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('retired_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('version', name=op.f('pk_staff_attestation_keys'))
    )
    op.create_table('staff_auth_events',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('event', sa.String(length=30), nullable=False),
    sa.Column('credential_id', sa.Uuid(), nullable=True),
    sa.Column('session_id', sa.Uuid(), nullable=True),
    sa.Column('actor_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_auth_events'))
    )
    op.create_table('staff_credentials',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('credential_id', sa.LargeBinary(), nullable=False),
    sa.Column('public_key', sa.LargeBinary(), nullable=False),
    sa.Column('sign_count', sa.BigInteger(), server_default='0', nullable=False),
    sa.Column('transports', sa.String(length=200), nullable=True),
    sa.Column('label', sa.String(length=80), nullable=True),
    sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_staff_credentials_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_credentials')),
    sa.UniqueConstraint('credential_id', name=op.f('uq_staff_credentials_credential_id'))
    )
    op.create_index(op.f('ix_staff_credentials_user_id'), 'staff_credentials', ['user_id'], unique=False)
    op.create_table('staff_enrollments',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('length(token_hash) = 64', name=op.f('ck_staff_enrollments_token_hash_length')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_staff_enrollments_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_enrollments')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_staff_enrollments_token_hash'))
    )
    op.create_index(op.f('ix_staff_enrollments_user_id'), 'staff_enrollments', ['user_id'], unique=False)
    op.create_table('staff_challenges',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('purpose', sa.String(length=20), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('session_id', sa.Uuid(), nullable=True),
    sa.Column('enrollment_id', sa.Uuid(), nullable=True),
    sa.Column('challenge', sa.LargeBinary(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("purpose IN ('sign_in', 'step_up', 'enroll')", name=op.f('ck_staff_challenges_purpose')),
    sa.ForeignKeyConstraint(['enrollment_id'], ['staff_enrollments.id'], name=op.f('fk_staff_challenges_enrollment_id_staff_enrollments'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['session_id'], ['staff_sessions.id'], name=op.f('fk_staff_challenges_session_id_staff_sessions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_staff_challenges_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_challenges'))
    )
    op.create_index(op.f('ix_staff_challenges_user_id'), 'staff_challenges', ['user_id'], unique=False)
    op.add_column('staff_sessions', sa.Column('csrf_hash', sa.String(length=64), nullable=True))
    op.add_column('staff_sessions', sa.Column('credential_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_staff_sessions_credential_id_staff_credentials'), 'staff_sessions', 'staff_credentials', ['credential_id'], ['id'], ondelete='SET NULL')
    # ### end Alembic commands ###


    # unibridge_staff_begin's result gains the CSRF hash: a new return type.
    op.execute("DROP FUNCTION unibridge_staff_begin(text)")
    for statement in (BEGIN_FUNCTION, USER_GUARD_FUNCTION, *FUNCTIONS, *TRIGGERS):
        op.execute(statement)
    _grant(conn, TABLE_GRANTS, FUNCTION_GRANTS)


def downgrade() -> None:
    conn = op.get_bind()
    held = {
        "the database is marked deployed": "SELECT count(*) FROM unibridge_deployment "
        "WHERE deployed",
        "passkeys": "SELECT count(*) FROM staff_credentials",
        "enrollments": "SELECT count(*) FROM staff_enrollments",
        "authentication history": "SELECT count(*) FROM staff_auth_events",
    }
    found = {label: conn.scalar(sa.text(sql)) for label, sql in held.items()}
    found = {label: count for label, count in found.items() if count}
    if found:
        raise RuntimeError(
            "Refusing to downgrade 0016 (it would remove staff passkeys and their history): "
            + "; ".join(f"{label}: {count}" for label, count in found.items())
            + "."
        )
    op.execute("DROP TRIGGER IF EXISTS universities_guard ON universities")
    op.execute("DROP TRIGGER IF EXISTS staff_auth_events_append_only ON staff_auth_events")
    for signature in NEW_FUNCTIONS:
        op.execute(f"DROP FUNCTION IF EXISTS {signature}")
    op.execute("DROP FUNCTION unibridge_staff_begin(text)")
    op.execute(OLD_BEGIN_FUNCTION)
    op.execute(OLD_USER_GUARD_FUNCTION)
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_constraint(op.f('fk_staff_sessions_credential_id_staff_credentials'), 'staff_sessions', type_='foreignkey')
    op.drop_column('staff_sessions', 'credential_id')
    op.drop_column('staff_sessions', 'csrf_hash')
    op.drop_index(op.f('ix_staff_challenges_user_id'), table_name='staff_challenges')
    op.drop_table('staff_challenges')
    op.drop_index(op.f('ix_staff_enrollments_user_id'), table_name='staff_enrollments')
    op.drop_table('staff_enrollments')
    op.drop_index(op.f('ix_staff_credentials_user_id'), table_name='staff_credentials')
    op.drop_table('staff_credentials')
    op.drop_table('staff_auth_events')
    op.drop_table('staff_attestation_keys')
    # ### end Alembic commands ###
    _grant(conn, OLD_TABLE_GRANTS, OLD_FUNCTION_GRANTS)
