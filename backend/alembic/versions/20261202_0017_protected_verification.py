"""protected member verification, owner-controlled deployment, directory guards

Security plan, stage D (docs/UNIBRIDGE_PRODUCTION_SECURITY_CI_PLAN.md):

* D1. Member email verification is issued, delivered and checked by the database. Each request
  gets an owner-only proof (``verification_proofs``): a random secret the link token and code are
  derived from. ``unibridge_verification_issue`` (public role) binds it to the member, membership,
  approved domain and link, and address; ``unibridge_verification_release`` gives the code only
  to ``unibridge_mailer`` and only for the bound address; ``unibridge_verification_redeem_*``
  (public role) mark the request used and leave a one-transaction redemption, which a new
  trigger requires before a runtime role may insert a trusted code-flow record. Attempts are
  counted by per-request sequences in the owner-only ``unibridge_private`` schema (not rolled
  back). ``verification_requests`` loses its hashes and attempt column and becomes read-only to
  every runtime role; pending requests are superseded (their codes can't be checked any more).
  The membership trust check also binds the cached domain, address and scope to the record.
* D2. The test clock and the demo-domain rules read the owner-written deployment marker, never
  the ``unibridge.deployed`` session setting.
* D3. The public role may only insert (propose) domains and links; staff writes to the directory
  need an administrator's session (``unibridge_directory_guard``, ``universities_guard``).

Needs the ``unibridge_mailer`` role (``db/roles.sql``) with CONNECT (``db/database.sql``). The
downgrade refuses on a database marked deployed.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-02 10:17:19.259230

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUNTIME = "unibridge_app, unibridge_staff, unibridge_mailer, unibridge_maintenance"

# --- Frozen copies (app.models.*, app.db.privileges at 0017) --------------------------------
TEST_CLOCK_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_test_clock_allowed() RETURNS boolean\nLANGUAGE plpgsql STABLE SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    RETURN coalesce(current_setting('unibridge.test_clock', true), '') = 'on'\n        AND NOT public.unibridge_is_deployed()\n        AND current_database() ~ '_(test|e2e)($|_)';\nEND;\n$$\n"
DOMAIN_TRANSITION_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$\nDECLARE\n    dismissal boolean;\nBEGIN\n    -- In a deployed database (the owner-written marker; stage D2, never a session setting) no\n    -- demo fixture can be created, approved or relabelled, so the demo_seed evidence exemption\n    -- can't be used at all.\n    IF NEW.source = 'demo_seed' AND public.unibridge_is_deployed()\n            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'\n                 OR NEW.status IS DISTINCT FROM OLD.status) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        -- New records start unreviewed; only a marked demo fixture may start approved.\n        IF NEW.status NOT IN ('discovered', 'pending_review')\n                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a new email domain starts discovered or pending_review',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF NEW.dismissed_by_import_run_id IS NOT NULL THEN\n            RAISE EXCEPTION USING MESSAGE = 'a new email domain is not dismissed',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4c-2: a name whose most recent record was revoked comes back only through an\n        -- administrator's reconsideration (the acting role set by the service layer).\n        IF (SELECT d.status FROM email_domains d\n            WHERE d.domain = NEW.domain AND d.id <> NEW.id\n            ORDER BY d.created_at DESC, d.id DESC LIMIT 1) = 'revoked'\n                AND NOT unibridge_actor_may_decide_trust() THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a revoked email domain comes back only through an administrator''s '\n                    || 'reconsideration',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.domain IS DISTINCT FROM OLD.domain THEN\n        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.source IS DISTINCT FROM OLD.source\n            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-4: the matching scope changes only while under review.\n    IF NEW.allow_subdomains IS DISTINCT FROM OLD.allow_subdomains\n            AND OLD.status <> 'pending_review' THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'subdomain policy changes only while a domain is pending review',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D3-6/D4-10: the automatic-dismissal marker is set only by a rollback dismissing a\n    -- never-reviewed candidate, and cleared by any other status change.\n    dismissal := OLD.status = 'discovered' AND NEW.status = 'rejected'\n        AND NEW.dismissed_by_import_run_id IS NOT NULL;\n    IF NEW.dismissed_by_import_run_id IS DISTINCT FROM OLD.dismissed_by_import_run_id\n            AND NEW.dismissed_by_import_run_id IS NOT NULL AND NOT dismissal THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a rollback dismissing a candidate marks it as dismissed by an import',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND NOT dismissal THEN\n        NEW.dismissed_by_import_run_id := NULL;\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n        ('discovered', 'pending_review'), ('discovered', 'rejected'),\n        ('pending_review', 'approved'),\n        ('pending_review', 'rejected'), ('rejected', 'pending_review'),\n        ('rejected', 'discovered'),\n        ('approved', 'retired'), ('approved', 'revoked')\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status\n                || ' is not allowed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-10: rediscovery only of an automatic, import-owned dismissal that nobody acted on.\n    IF OLD.status = 'rejected' AND NEW.status = 'discovered' AND (\n            OLD.dismissed_by_import_run_id IS NULL\n            OR EXISTS (SELECT 1 FROM email_domain_evidence e WHERE e.domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM domain_requests r WHERE r.email_domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM membership_verifications v WHERE v.email_domain_id = NEW.id)\n            OR EXISTS (\n                SELECT 1 FROM email_domain_events ev\n                WHERE ev.domain_id = NEW.id\n                  AND ev.event NOT IN ('discovered', 'rediscovered', 'association_proposed',\n                                       'association_removed', 'rejected')\n            )) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a candidate dismissed automatically by an import rollback, with no '\n                || 'review, evidence or request since, can be rediscovered',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-2: decisions about trust are the administrators' (role set by the service layer).\n    IF NEW.status IS DISTINCT FROM OLD.status\n            AND (NEW.status IN ('approved', 'rejected', 'retired', 'revoked')\n                 OR OLD.status = 'rejected')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can make this email domain decision',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- PD-14: approval needs institution-authored evidence (not superseded), except for a\n    -- marked demo fixture (kept out of deployed databases by the launch gate).\n    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'\n            AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.id AND e.qualifies\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n            ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'approving an email domain needs institution-authored evidence',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
ASSOCIATION_CHECK_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_domain_association_check() RETURNS trigger AS $$\nDECLARE\n    rollback_end boolean;\nBEGIN\n    IF TG_OP = 'INSERT' AND NEW.ended_by_import_run_id IS NOT NULL THEN\n        RAISE EXCEPTION USING MESSAGE = 'a new domain association has not ended',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF TG_OP = 'UPDATE' THEN\n        rollback_end := OLD.status = 'proposed' AND NEW.status = 'removed'\n            AND NEW.ended_by_import_run_id IS NOT NULL;\n        IF NEW.ended_by_import_run_id IS DISTINCT FROM OLD.ended_by_import_run_id\n                AND NEW.ended_by_import_run_id IS NOT NULL AND NOT rollback_end THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only a rollback ending a proposed association marks it as '\n                    || 'ended by an import',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF NEW.status IS DISTINCT FROM OLD.status AND NOT rollback_end THEN\n            NEW.ended_by_import_run_id := NULL;\n        END IF;\n        IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n            ('proposed', 'approved'), ('proposed', 'removed'),\n            ('approved', 'removed'), ('approved', 'revoked'),\n            ('removed', 'proposed')\n        ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'domain association status ' || OLD.status || ' -> ' || NEW.status\n                    || ' is not allowed',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4-10: a link comes back only if a rollback ended it and its domain was rediscovered.\n        IF OLD.status = 'removed' AND NEW.status = 'proposed' AND (\n                OLD.ended_by_import_run_id IS NULL\n                OR NOT EXISTS (SELECT 1 FROM email_domains d\n                               WHERE d.id = NEW.domain_id AND d.status = 'discovered')) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an association ended by an import rollback can be proposed again',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF OLD.status <> 'proposed' AND OLD.status <> 'removed'\n                AND (NEW.scope IS DISTINCT FROM OLD.scope\n                     OR NEW.group_id IS DISTINCT FROM OLD.group_id) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a reviewed domain association keeps its scope and group',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4-2: approving, ending and revoking links are the administrators' decisions.\n        IF NEW.status IS DISTINCT FROM OLD.status\n                AND NEW.status IN ('approved', 'removed', 'revoked')\n                AND NOT unibridge_actor_may_decide_trust() THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator can make this domain association decision',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    IF TG_OP = 'INSERT' AND NEW.status <> 'proposed'\n            AND NOT EXISTS (SELECT 1 FROM email_domains d\n                            WHERE d.id = NEW.domain_id AND d.source = 'demo_seed')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can create a reviewed domain association',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NEW.status = 'approved' AND (TG_OP = 'INSERT' OR OLD.status <> 'approved') THEN\n        -- PD-14: evidence about this institution (or, shared, its group), not superseded,\n        -- unless the domain is a marked demo fixture on a non-deployed connection.\n        IF NOT EXISTS (SELECT 1 FROM email_domains d\n                       WHERE d.id = NEW.domain_id AND d.source = 'demo_seed'\n                         AND NOT public.unibridge_is_deployed())\n           AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.domain_id AND e.qualifies\n                  AND ((NEW.scope = 'institution' AND e.university_id = NEW.university_id)\n                       OR (NEW.scope = 'shared' AND e.group_id = NEW.group_id))\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n           ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'approving a domain association needs institution-authored evidence',\n                ERRCODE = 'check_violation';\n        END IF;\n    END IF;\n    IF NEW.status = 'approved' THEN\n        -- Serialize approvals of the same domain so concurrent ones can't mix scopes.\n        PERFORM 1 FROM email_domains WHERE id = NEW.domain_id FOR UPDATE;\n        IF EXISTS (\n            SELECT 1 FROM email_domain_institutions other\n            WHERE other.domain_id = NEW.domain_id\n              AND other.university_id <> NEW.university_id\n              AND other.status = 'approved'\n              AND (NEW.scope = 'institution' OR other.scope = 'institution'\n                   OR other.group_id IS DISTINCT FROM NEW.group_id)\n        ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'an institution domain has one institution; a shared domain has one '\n                    || 'group and no institution-scope association',\n                ERRCODE = 'unique_violation';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
MEMBERSHIP_TRUST_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_membership_trust_check() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_state text;\n    v_current uuid;\nBEGIN\n    -- Constrains the runtime roles; the owner (migrations, reviewed maintenance) is trusted.\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN NULL;\n    END IF;\n    -- The row as it is at commit, not as this (possibly earlier) statement left it.\n    SELECT m.verification_state::text, m.current_verification_id INTO v_state, v_current\n    FROM public.university_memberships m WHERE m.id = NEW.id;\n    IF v_state IS NULL THEN\n        RETURN NULL;\n    END IF;\n    -- Stage D1: what the membership claims (domain, address, scope) is the record's too.\n    IF NOT EXISTS (\n        SELECT 1 FROM public.membership_verifications v\n        JOIN public.university_memberships m ON m.id = NEW.id\n        WHERE v.id = v_current AND v.membership_id = NEW.id AND v.state::text = v_state\n          AND (v_state <> 'trusted'\n               OR (m.verified_email_hash IS NOT DISTINCT FROM v.email_hash\n                   AND m.verified_domain IS NOT DISTINCT FROM v.domain\n                   AND m.verification_scope::text IS NOT DISTINCT FROM v.scope::text))\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a membership''s verification state must match its current verification '\n                || 'record',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NULL;\nEND;\n$$\n"
MEMBERSHIP_TRUST_TRIGGER = "CREATE CONSTRAINT TRIGGER university_memberships_trust_check AFTER INSERT OR UPDATE OF verification_state, current_verification_id, verified_email_hash, verified_domain, verification_scope ON university_memberships DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION unibridge_membership_trust_check()"
UNIVERSITY_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_university_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff' THEN\n        IF TG_OP <> 'INSERT' THEN\n            RAISE EXCEPTION USING MESSAGE = 'only staff change institution records',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF NEW.data_source <> 'user_submitted' OR NEW.is_active\n                OR NEW.publication_status = 'published' THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'members only suggest unpublished institutions',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    -- Stage D3: the staff credential alone changes nothing; an administrator's session does.\n    IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a WHERE a.role = 'admin') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator changes institution records',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF (TG_OP = 'DELETE')\n            OR (TG_OP = 'INSERT' AND (NEW.is_active OR NEW.publication_status = 'published'))\n            OR (TG_OP = 'UPDATE' AND (NEW.is_active IS DISTINCT FROM OLD.is_active\n                OR NEW.publication_status IS DISTINCT FROM OLD.publication_status)) THEN\n        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                       WHERE a.role = 'admin' AND a.step_up) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator with a fresh step-up publishes, withdraws or '\n                    || 'removes an institution',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\nEND;\n$$\n"
PRIVATE_SCHEMA = "CREATE SCHEMA IF NOT EXISTS unibridge_private"
FUNCTION_0 = "\nCREATE OR REPLACE FUNCTION public.unibridge_directory_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',\n                            'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff'\n            OR NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                           WHERE a.role = 'admin') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator changes the institution directory',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\nEND;\n$$\n"
FUNCTION_1 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_token(p_secret bytea) RETURNS text\nLANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$\n    SELECT pg_catalog.encode(public.hmac('link-token'::bytea, p_secret, 'sha256'), 'hex');\n$$\n"
FUNCTION_2 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_code(p_secret bytea) RETURNS text\nLANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$\n    SELECT pg_catalog.lpad((((('x' || pg_catalog.substr(pg_catalog.encode(\n        public.hmac('code'::bytea, p_secret, 'sha256'), 'hex'), 1, 15))::bit(60)::bigint)\n        % 1000000)::text), 6, '0');\n$$\n"
FUNCTION_3 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_counter(p_request uuid) RETURNS text\nLANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$\n    SELECT pg_catalog.format('unibridge_private.%I',\n        'attempts_' || pg_catalog.replace(p_request::text, '-', ''));\n$$\n"
FUNCTION_4 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_issue(\n    p_user uuid, p_membership uuid, p_address text, p_email_hash text, p_email_domain_id uuid,\n    p_ttl_minutes integer, p_max_attempts integer\n) RETURNS TABLE (verification_id uuid, expires_at timestamptz)\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_university uuid;\n    v_address text := pg_catalog.lower(p_address);\n    v_domain text;\n    v_scope text;\n    v_group uuid;\n    v_id uuid := pg_catalog.gen_random_uuid();\n    v_secret bytea := public.gen_random_bytes(32);\n    v_expires timestamptz;\n    v_old uuid;\nBEGIN\n    SELECT m.university_id INTO v_university FROM public.university_memberships m\n     WHERE m.id = p_membership AND m.user_id = p_user FOR UPDATE;\n    IF v_university IS NULL THEN\n        RAISE EXCEPTION USING MESSAGE = 'no such membership', ERRCODE = 'no_data_found';\n    END IF;\n    IF v_address !~ '^[a-z0-9._%+-]+@[a-z0-9.-]+$' OR p_email_hash !~ '^[0-9a-f]{64}$' THEN\n        RAISE EXCEPTION USING MESSAGE = 'malformed address', ERRCODE = 'check_violation';\n    END IF;\n    v_domain := pg_catalog.split_part(v_address, '@', 2);\n    IF coalesce((SELECT e.paused FROM public.verification_control_events e\n                 ORDER BY e.created_at DESC, e.id DESC LIMIT 1), false) THEN\n        RAISE EXCEPTION USING MESSAGE = 'verification is paused',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    SELECT a.scope::text, a.group_id INTO v_scope, v_group\n      FROM public.email_domains d\n      JOIN public.email_domain_institutions a ON a.domain_id = d.id\n     WHERE d.id = p_email_domain_id AND a.university_id = v_university\n       AND d.status = 'approved' AND a.status = 'approved'\n       AND NOT (d.source = 'demo_seed' AND public.unibridge_is_deployed())\n       AND (v_domain = d.domain\n            OR (d.allow_subdomains\n                AND pg_catalog.right(v_domain, pg_catalog.length(d.domain) + 1) = '.' || d.domain));\n    IF NOT FOUND THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'the address isn''t at an approved domain for this institution',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- Abuse limits the caller can't reset (requests are read-only to every runtime role).\n    IF (SELECT pg_catalog.count(*) FROM public.verification_requests r\n         WHERE r.membership_id = p_membership\n           AND r.created_at > pg_catalog.now() - interval '1 hour')\n           >= 10\n       OR (SELECT pg_catalog.count(*) FROM public.verification_requests r\n            WHERE r.email_hash = p_email_hash\n              AND r.created_at > pg_catalog.now() - interval '1 day')\n           >= 10 THEN\n        RAISE EXCEPTION USING MESSAGE = 'too many verification codes requested',\n            ERRCODE = 'program_limit_exceeded';\n    END IF;\n    -- A new request supersedes earlier pending ones for this membership.\n    FOR v_old IN UPDATE public.verification_requests r SET superseded_at = pg_catalog.now()\n                  WHERE r.membership_id = p_membership AND r.user_id = p_user\n                    AND r.verified_at IS NULL AND r.superseded_at IS NULL\n                  RETURNING r.id\n    LOOP\n        EXECUTE 'DROP SEQUENCE IF EXISTS ' || public.unibridge_verification_counter(v_old);\n    END LOOP;\n    v_expires := pg_catalog.now() + pg_catalog.make_interval(\n        mins => LEAST(GREATEST(p_ttl_minutes, 1), 60));\n    INSERT INTO public.verification_requests\n        (id, user_id, membership_id, email_domain, email_hash, expires_at, email_domain_id,\n         scope, group_id, created_at)\n    VALUES (v_id, p_user, p_membership, v_domain, p_email_hash, v_expires, p_email_domain_id,\n            v_scope, v_group, pg_catalog.now());\n    INSERT INTO public.verification_proofs\n        (request_id, secret, token_hash, address_digest, max_attempts)\n    VALUES (v_id, v_secret,\n            pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(\n                public.unibridge_verification_token(v_secret), 'UTF8')), 'hex'),\n            pg_catalog.encode(public.hmac(pg_catalog.convert_to(v_address, 'UTF8'), v_secret,\n                                          'sha256'), 'hex'),\n            LEAST(GREATEST(p_max_attempts, 1), 5));\n    EXECUTE 'CREATE SEQUENCE ' || public.unibridge_verification_counter(v_id)\n        || ' MINVALUE 1 MAXVALUE 1000 NO CYCLE';\n    RETURN QUERY SELECT v_id, v_expires;\nEND;\n$$\n"
FUNCTION_5 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_release(\n    p_request uuid, p_recipient text, p_identity_hash text\n) RETURNS TABLE (code text, token text)\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_request public.verification_requests%ROWTYPE;\n    v_proof public.verification_proofs%ROWTYPE;\n    v_recipient text := pg_catalog.lower(p_recipient);\nBEGIN\n    SELECT * INTO v_request FROM public.verification_requests r WHERE r.id = p_request;\n    SELECT * INTO v_proof FROM public.verification_proofs p WHERE p.request_id = p_request\n       FOR UPDATE;\n    IF v_request.id IS NULL OR v_proof.request_id IS NULL\n            OR v_request.verified_at IS NOT NULL OR v_request.superseded_at IS NOT NULL\n            OR v_request.expires_at <= pg_catalog.now() THEN\n        RAISE EXCEPTION USING MESSAGE = 'this verification is no longer pending',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF coalesce((SELECT e.paused FROM public.verification_control_events e\n                 ORDER BY e.created_at DESC, e.id DESC LIMIT 1), false) THEN\n        RAISE EXCEPTION USING MESSAGE = 'verification is paused',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- Only to the address it was issued for: the bound address, its domain and its identity.\n    IF pg_catalog.encode(public.hmac(pg_catalog.convert_to(v_recipient, 'UTF8'), v_proof.secret,\n                                     'sha256'), 'hex') <> v_proof.address_digest\n            OR pg_catalog.split_part(v_recipient, '@', 2) <> v_request.email_domain\n            OR p_identity_hash IS DISTINCT FROM v_request.email_hash THEN\n        RAISE EXCEPTION USING MESSAGE = 'not the address this verification was issued to',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    UPDATE public.verification_proofs p SET released_at = pg_catalog.now()\n     WHERE p.request_id = p_request;\n    RETURN QUERY SELECT public.unibridge_verification_code(v_proof.secret),\n                        public.unibridge_verification_token(v_proof.secret);\nEND;\n$$\n"
FUNCTION_6 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_redeem_code(\n    p_user uuid, p_request uuid, p_code text\n) RETURNS TABLE (outcome text, attempts_remaining integer, verification_id uuid)\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;\n    v_request public.verification_requests%ROWTYPE;\n    v_proof public.verification_proofs%ROWTYPE;\n    v_attempt bigint;\nBEGIN\n    SELECT * INTO v_request FROM public.verification_requests r WHERE r.id = p_request\n       FOR UPDATE;\n    IF v_request.id IS NULL OR v_request.user_id IS DISTINCT FROM p_user THEN\n        RETURN QUERY SELECT 'not_found'::text, 0, NULL::uuid;\n        RETURN;\n    END IF;\n\n    IF v_request.verified_at IS NOT NULL OR v_request.superseded_at IS NOT NULL\n            OR v_request.expires_at <= pg_catalog.now() THEN\n        RETURN QUERY SELECT 'not_pending'::text, 0, v_request.id;\n        RETURN;\n    END IF;\n    IF coalesce((SELECT e.paused FROM public.verification_control_events e\n                 ORDER BY e.created_at DESC, e.id DESC LIMIT 1), false) THEN\n        RETURN QUERY SELECT 'paused'::text, 0, v_request.id;\n        RETURN;\n    END IF;\n\n    SELECT * INTO v_proof FROM public.verification_proofs p WHERE p.request_id = p_request;\n    IF v_proof.request_id IS NULL\n            OR pg_catalog.to_regclass(public.unibridge_verification_counter(p_request)) IS NULL\n            THEN\n        RETURN QUERY SELECT 'not_pending'::text, 0, v_request.id;\n        RETURN;\n    END IF;\n    -- Not transactional: a rolled-back guess still counts.\n    v_attempt := pg_catalog.nextval(public.unibridge_verification_counter(p_request)::regclass);\n    IF v_attempt > v_proof.max_attempts THEN\n        RETURN QUERY SELECT 'too_many_attempts'::text, 0, v_request.id;\n        RETURN;\n    END IF;\n    IF p_code IS NULL OR public.hmac(pg_catalog.convert_to(p_code, 'UTF8'), v_proof.secret,\n                                     'sha256')\n            <> public.hmac(pg_catalog.convert_to(\n                   public.unibridge_verification_code(v_proof.secret), 'UTF8'),\n                   v_proof.secret, 'sha256') THEN\n        RETURN QUERY SELECT 'invalid_code'::text,\n            (v_proof.max_attempts - v_attempt)::integer, v_request.id;\n        RETURN;\n    END IF;\n\n    UPDATE public.verification_requests r SET verified_at = pg_catalog.now()\n     WHERE r.id = v_request.id;\n    EXECUTE 'DROP SEQUENCE IF EXISTS ' || public.unibridge_verification_counter(v_request.id);\n    DELETE FROM public.verification_redemptions x\n     WHERE (x.backend_pid = pg_catalog.pg_backend_pid() AND x.xact_id <> v_xact)\n        OR x.created_at < pg_catalog.now() - interval '1 day';\n    INSERT INTO public.verification_redemptions\n        (backend_pid, xact_id, request_id, user_id, membership_id, email_hash, email_domain,\n         email_domain_id, scope, group_id)\n    VALUES (pg_catalog.pg_backend_pid(), v_xact, v_request.id, v_request.user_id,\n            v_request.membership_id, v_request.email_hash, v_request.email_domain,\n            v_request.email_domain_id, v_request.scope::text, v_request.group_id)\n    ON CONFLICT (backend_pid, xact_id) DO UPDATE SET\n        request_id = EXCLUDED.request_id, user_id = EXCLUDED.user_id,\n        membership_id = EXCLUDED.membership_id, email_hash = EXCLUDED.email_hash,\n        email_domain = EXCLUDED.email_domain, email_domain_id = EXCLUDED.email_domain_id,\n        scope = EXCLUDED.scope, group_id = EXCLUDED.group_id, created_at = pg_catalog.now();\n\n    RETURN QUERY SELECT 'verified'::text, (v_proof.max_attempts - v_attempt)::integer,\n        v_request.id;\nEND;\n$$\n"
FUNCTION_7 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_redeem_token(\n    p_user uuid, p_token text\n) RETURNS TABLE (outcome text, attempts_remaining integer, verification_id uuid)\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;\n    v_request public.verification_requests%ROWTYPE;\n    v_target uuid;\nBEGIN\n    SELECT p.request_id INTO v_target FROM public.verification_proofs p\n     WHERE p.token_hash = pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(\n               coalesce(p_token, ''), 'UTF8')), 'hex');\n    IF v_target IS NULL THEN\n        RETURN QUERY SELECT 'invalid_token'::text, 0, NULL::uuid;\n        RETURN;\n    END IF;\n    SELECT * INTO v_request FROM public.verification_requests r WHERE r.id = v_target\n       FOR UPDATE;\n    IF v_request.user_id IS DISTINCT FROM p_user THEN\n        RETURN QUERY SELECT 'not_found'::text, 0, NULL::uuid;\n        RETURN;\n    END IF;\n\n    IF v_request.verified_at IS NOT NULL OR v_request.superseded_at IS NOT NULL\n            OR v_request.expires_at <= pg_catalog.now() THEN\n        RETURN QUERY SELECT 'not_pending'::text, 0, v_request.id;\n        RETURN;\n    END IF;\n    IF coalesce((SELECT e.paused FROM public.verification_control_events e\n                 ORDER BY e.created_at DESC, e.id DESC LIMIT 1), false) THEN\n        RETURN QUERY SELECT 'paused'::text, 0, v_request.id;\n        RETURN;\n    END IF;\n\n\n    UPDATE public.verification_requests r SET verified_at = pg_catalog.now()\n     WHERE r.id = v_request.id;\n    EXECUTE 'DROP SEQUENCE IF EXISTS ' || public.unibridge_verification_counter(v_request.id);\n    DELETE FROM public.verification_redemptions x\n     WHERE (x.backend_pid = pg_catalog.pg_backend_pid() AND x.xact_id <> v_xact)\n        OR x.created_at < pg_catalog.now() - interval '1 day';\n    INSERT INTO public.verification_redemptions\n        (backend_pid, xact_id, request_id, user_id, membership_id, email_hash, email_domain,\n         email_domain_id, scope, group_id)\n    VALUES (pg_catalog.pg_backend_pid(), v_xact, v_request.id, v_request.user_id,\n            v_request.membership_id, v_request.email_hash, v_request.email_domain,\n            v_request.email_domain_id, v_request.scope::text, v_request.group_id)\n    ON CONFLICT (backend_pid, xact_id) DO UPDATE SET\n        request_id = EXCLUDED.request_id, user_id = EXCLUDED.user_id,\n        membership_id = EXCLUDED.membership_id, email_hash = EXCLUDED.email_hash,\n        email_domain = EXCLUDED.email_domain, email_domain_id = EXCLUDED.email_domain_id,\n        scope = EXCLUDED.scope, group_id = EXCLUDED.group_id, created_at = pg_catalog.now();\n\n    RETURN QUERY SELECT 'verified'::text, 0, v_request.id;\nEND;\n$$\n"
FUNCTION_8 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_sweep() RETURNS integer\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_name text;\n    v_count integer := 0;\nBEGIN\n    FOR v_name IN\n        SELECT c.relname FROM pg_catalog.pg_class c\n          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace\n         WHERE n.nspname = 'unibridge_private' AND c.relkind = 'S'\n           AND c.relname LIKE 'attempts\\_%'\n           AND NOT EXISTS (\n               SELECT 1 FROM public.verification_requests r\n                WHERE 'attempts_' || pg_catalog.replace(r.id::text, '-', '') = c.relname\n                  AND r.verified_at IS NULL AND r.superseded_at IS NULL\n                  AND r.expires_at > pg_catalog.now() - interval '1 day')\n    LOOP\n        EXECUTE pg_catalog.format('DROP SEQUENCE IF EXISTS unibridge_private.%I', v_name);\n        v_count := v_count + 1;\n    END LOOP;\n    RETURN v_count;\nEND;\n$$\n"
FUNCTION_9 = "\nCREATE OR REPLACE FUNCTION public.unibridge_hold_domain(p_domain uuid) RETURNS void\nLANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\n    SELECT NULL::void FROM (SELECT d.id FROM public.email_domains d WHERE d.id = p_domain\n                            FOR SHARE) held;\n$$\n"
FUNCTION_10 = "\nCREATE OR REPLACE FUNCTION public.unibridge_hold_link(p_domain uuid, p_university uuid)\nRETURNS void\nLANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\n    SELECT NULL::void FROM (SELECT a.domain_id FROM public.email_domain_institutions a\n                            WHERE a.domain_id = p_domain AND a.university_id = p_university\n                            FOR SHARE) held;\n$$\n"
FUNCTION_11 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_consume(\n    p_user uuid, p_membership uuid, p_email_hash text, p_domain text, p_email_domain_id uuid,\n    p_scope text, p_group uuid\n) RETURNS boolean\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    DELETE FROM public.verification_redemptions x\n     WHERE x.backend_pid = pg_catalog.pg_backend_pid()\n       AND x.xact_id = pg_catalog.pg_current_xact_id()::text::bigint\n       AND x.user_id = p_user AND x.membership_id = p_membership\n       AND x.email_hash = p_email_hash AND x.email_domain = p_domain\n       AND x.email_domain_id IS NOT DISTINCT FROM p_email_domain_id\n       AND p_scope = CASE WHEN x.scope = 'shared' THEN 'shared' ELSE 'institution' END\n       AND p_group IS NOT DISTINCT FROM CASE WHEN x.scope = 'shared' THEN x.group_id END;\n    RETURN FOUND;\nEND;\n$$\n"
FUNCTION_12 = "\nCREATE OR REPLACE FUNCTION public.unibridge_verification_redeemed_check() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_member public.university_memberships%ROWTYPE;\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',\n                            'unibridge_maintenance') THEN\n        RETURN NEW;\n    END IF;\n    IF NEW.state <> 'trusted' OR NEW.source <> 'code_flow' THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a redeemed code-flow verification can be recorded at runtime',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    SELECT * INTO v_member FROM public.university_memberships m WHERE m.id = NEW.membership_id;\n    IF v_member.id IS NULL OR v_member.user_id <> NEW.user_id\n            OR v_member.university_id <> NEW.university_id\n            OR NEW.relationship_at_verification::text\n               IS DISTINCT FROM v_member.relationship_type::text\n            OR NEW.expires_at > NEW.verified_at + interval '366 days'\n            OR (NEW.verified_at > pg_catalog.now() + interval '5 minutes'\n                AND NOT public.unibridge_test_clock_allowed()) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a verification record must match its membership and redemption',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NOT public.unibridge_verification_consume(\n            NEW.user_id, NEW.membership_id, NEW.email_hash, NEW.domain, NEW.email_domain_id,\n            NEW.scope::text, NEW.group_id) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a trusted verification needs a code redeemed in this transaction',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NEW;\nEND;\n$$\n"
FUNCTIONS = (
    FUNCTION_0,
    FUNCTION_1,
    FUNCTION_2,
    FUNCTION_3,
    FUNCTION_4,
    FUNCTION_5,
    FUNCTION_6,
    FUNCTION_7,
    FUNCTION_8,
    FUNCTION_9,
    FUNCTION_10,
    FUNCTION_11,
    FUNCTION_12,
)
TRIGGERS = (
    "CREATE TRIGGER institution_groups_guard BEFORE INSERT OR UPDATE OR DELETE ON "
    "institution_groups FOR EACH ROW EXECUTE FUNCTION unibridge_directory_guard()",
    "CREATE TRIGGER majors_guard BEFORE INSERT OR UPDATE OR DELETE ON majors FOR EACH ROW EXECUTE "
    "FUNCTION unibridge_directory_guard()",
    "CREATE TRIGGER university_majors_guard BEFORE INSERT OR UPDATE OR DELETE ON "
    "university_majors FOR EACH ROW EXECUTE FUNCTION unibridge_directory_guard()",
    "CREATE TRIGGER directory_import_runs_guard BEFORE INSERT OR UPDATE OR DELETE ON "
    "directory_import_runs FOR EACH ROW EXECUTE FUNCTION unibridge_directory_guard()",
    "CREATE TRIGGER directory_import_changes_guard BEFORE INSERT OR UPDATE OR DELETE ON "
    "directory_import_changes FOR EACH ROW EXECUTE FUNCTION unibridge_directory_guard()",
    "CREATE TRIGGER membership_verifications_redeemed BEFORE INSERT ON membership_verifications "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_verification_redeemed_check()",
)
TABLE_GRANTS = {
    "answer_votes": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "answers": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "audit_logs": {
        "unibridge_app": "SELECT, INSERT",
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "auth_tokens": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "connection_requests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "connections": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "conversation_feedback": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "conversation_participants": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "conversations": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "courses": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "directory_import_changes": {
        "unibridge_app": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "directory_import_runs": {
        "unibridge_app": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "domain_requests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "email_domain_events": {
        "unibridge_app": "SELECT, INSERT",
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "email_domain_evidence": {
        "unibridge_app": "SELECT",
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "email_domain_institutions": {
        "unibridge_app": "SELECT, INSERT",
        "unibridge_mailer": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE",
    },
    "email_domains": {
        "unibridge_app": "SELECT, INSERT",
        "unibridge_mailer": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE",
    },
    "email_outbox": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_mailer": "SELECT, UPDATE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "email_provider_events": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "email_suppressions": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_mailer": "SELECT, INSERT, UPDATE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "institution_groups": {
        "unibridge_app": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "interests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "legacy_university_email_domains": {"unibridge_app": "SELECT", "unibridge_staff": "SELECT"},
    "majors": {"unibridge_app": "SELECT", "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE"},
    "membership_verifications": {
        "unibridge_app": "SELECT, INSERT, UPDATE",
        "unibridge_staff": "SELECT, INSERT, UPDATE",
    },
    "messages": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "metrics_daily": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "moderation_actions": {"unibridge_app": "SELECT", "unibridge_staff": "SELECT, INSERT"},
    "notifications": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "questions": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "rate_limit_buckets": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "report_notes": {
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "reports": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "sanctioned_identifiers": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "saved_answers": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "saved_profiles": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "saved_questions": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "saved_universities": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "skills": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "staff_action_contexts": {},
    "staff_attestation_keys": {},
    "staff_auth_events": {"unibridge_maintenance": "SELECT, DELETE", "unibridge_staff": "SELECT"},
    "staff_challenges": {"unibridge_staff": "SELECT"},
    "staff_credentials": {"unibridge_staff": "SELECT"},
    "staff_enrollments": {},
    "staff_grant_events": {"unibridge_maintenance": "SELECT, DELETE", "unibridge_staff": "SELECT"},
    "staff_grants": {"unibridge_staff": "SELECT"},
    "staff_sessions": {},
    "student_profiles": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "unibridge_deployment": {
        "unibridge_app": "SELECT",
        "unibridge_mailer": "SELECT",
        "unibridge_maintenance": "SELECT",
        "unibridge_staff": "SELECT",
    },
    "universities": {
        "unibridge_app": "SELECT, INSERT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "university_majors": {
        "unibridge_app": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "university_memberships": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_mailer": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_activity_days": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_blocks": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_courses": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_intended_majors": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_interests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_preferences": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_sessions": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_skills": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "users": {"unibridge_app": "SELECT, INSERT, DELETE", "unibridge_staff": "SELECT"},
    "verification_control_events": {
        "unibridge_app": "SELECT",
        "unibridge_mailer": "SELECT",
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "verification_proofs": {},
    "verification_redemptions": {},
    "verification_requests": {
        "unibridge_app": "SELECT",
        "unibridge_mailer": "SELECT",
        "unibridge_staff": "SELECT",
    },
}
OLD_TABLE_GRANTS = {
    "answer_votes": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "answers": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "audit_logs": {
        "unibridge_app": "SELECT, INSERT",
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "auth_tokens": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "connection_requests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "connections": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "conversation_feedback": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "conversation_participants": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "conversations": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "courses": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "directory_import_changes": {
        "unibridge_app": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "directory_import_runs": {
        "unibridge_app": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "domain_requests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "email_domain_events": {
        "unibridge_app": "SELECT, INSERT",
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "email_domain_evidence": {
        "unibridge_app": "SELECT",
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "email_domain_institutions": {
        "unibridge_app": "SELECT, INSERT, UPDATE",
        "unibridge_staff": "SELECT, INSERT, UPDATE",
    },
    "email_domains": {
        "unibridge_app": "SELECT, INSERT, UPDATE",
        "unibridge_staff": "SELECT, INSERT, UPDATE",
    },
    "email_outbox": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "email_provider_events": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "email_suppressions": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "institution_groups": {
        "unibridge_app": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "interests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "legacy_university_email_domains": {"unibridge_app": "SELECT", "unibridge_staff": "SELECT"},
    "majors": {"unibridge_app": "SELECT", "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE"},
    "membership_verifications": {
        "unibridge_app": "SELECT, INSERT, UPDATE",
        "unibridge_staff": "SELECT, INSERT, UPDATE",
    },
    "messages": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "metrics_daily": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "moderation_actions": {"unibridge_app": "SELECT", "unibridge_staff": "SELECT, INSERT"},
    "notifications": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "questions": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "rate_limit_buckets": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "report_notes": {
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "reports": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "sanctioned_identifiers": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "saved_answers": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "saved_profiles": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "saved_questions": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "saved_universities": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "skills": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "staff_action_contexts": {},
    "staff_attestation_keys": {},
    "staff_auth_events": {"unibridge_maintenance": "SELECT, DELETE", "unibridge_staff": "SELECT"},
    "staff_challenges": {"unibridge_staff": "SELECT"},
    "staff_credentials": {"unibridge_staff": "SELECT"},
    "staff_enrollments": {},
    "staff_grant_events": {"unibridge_maintenance": "SELECT, DELETE", "unibridge_staff": "SELECT"},
    "staff_grants": {"unibridge_staff": "SELECT"},
    "staff_sessions": {},
    "student_profiles": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "unibridge_deployment": {
        "unibridge_app": "SELECT",
        "unibridge_maintenance": "SELECT",
        "unibridge_staff": "SELECT",
    },
    "universities": {
        "unibridge_app": "SELECT, INSERT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "university_majors": {
        "unibridge_app": "SELECT",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "university_memberships": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_activity_days": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_blocks": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_courses": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_intended_majors": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_interests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_preferences": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_sessions": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "user_skills": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
    "users": {"unibridge_app": "SELECT, INSERT, DELETE", "unibridge_staff": "SELECT"},
    "verification_control_events": {
        "unibridge_app": "SELECT",
        "unibridge_maintenance": "SELECT, DELETE",
        "unibridge_staff": "SELECT, INSERT",
    },
    "verification_requests": {
        "unibridge_app": "SELECT, INSERT, UPDATE, DELETE",
        "unibridge_staff": "SELECT, INSERT, UPDATE, DELETE",
    },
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
FUNCTION_GRANTS = {
    "unibridge_actor_may_decide_trust()": (
        "unibridge_app",
        "unibridge_staff",
        "unibridge_maintenance",
    ),
    "unibridge_apply_staff_role(uuid, text, uuid)": (),
    "unibridge_hold_domain(uuid)": ("unibridge_app", "unibridge_staff"),
    "unibridge_hold_link(uuid, uuid)": ("unibridge_app", "unibridge_staff"),
    "unibridge_is_deployed()": (
        "unibridge_app",
        "unibridge_staff",
        "unibridge_mailer",
        "unibridge_maintenance",
    ),
    "unibridge_seed_begin()": ("unibridge_app", "unibridge_staff"),
    "unibridge_seed_staff_role(uuid, text)": ("unibridge_app", "unibridge_staff"),
    "unibridge_set_staff_role(uuid, text)": ("unibridge_staff",),
    "unibridge_staff_actor()": ("unibridge_app", "unibridge_staff", "unibridge_maintenance"),
    "unibridge_staff_begin(text)": ("unibridge_staff",),
    "unibridge_staff_challenge_open(text, uuid, text)": ("unibridge_staff",),
    "unibridge_staff_credential_add(text, uuid, bytea, bytea, bigint, text, text, text, text)": (
        "unibridge_staff",
    ),
    "unibridge_staff_credential_revoke(uuid)": ("unibridge_staff",),
    "unibridge_staff_dev_session(uuid, text)": ("unibridge_staff",),
    "unibridge_staff_mac_ok(text, text, text)": (),
    "unibridge_staff_session_close(text)": ("unibridge_staff",),
    "unibridge_staff_sign_in(uuid, bytea, bigint, text, text, text, text)": ("unibridge_staff",),
    "unibridge_staff_step_up(uuid, bytea, bigint, text, text, text)": ("unibridge_staff",),
    "unibridge_test_clock_allowed()": ("unibridge_app", "unibridge_staff", "unibridge_maintenance"),
    "unibridge_verification_code(bytea)": (),
    "unibridge_verification_consume(uuid, uuid, text, text, uuid, text, uuid)": (
        "unibridge_app",
        "unibridge_staff",
    ),
    "unibridge_verification_counter(uuid)": (),
    "unibridge_verification_issue(uuid, uuid, text, text, uuid, integer, integer)": (
        "unibridge_app",
    ),
    "unibridge_verification_redeem_code(uuid, uuid, text)": ("unibridge_app",),
    "unibridge_verification_redeem_token(uuid, text)": ("unibridge_app",),
    "unibridge_verification_release(uuid, text, text)": ("unibridge_mailer",),
    "unibridge_verification_sweep()": ("unibridge_app",),
    "unibridge_verification_token(bytea)": (),
}
OLD_FUNCTION_GRANTS = {
    "unibridge_actor_may_decide_trust()": (
        "unibridge_app",
        "unibridge_staff",
        "unibridge_maintenance",
    ),
    "unibridge_apply_staff_role(uuid, text, uuid)": (),
    "unibridge_is_deployed()": ("unibridge_app", "unibridge_staff", "unibridge_maintenance"),
    "unibridge_seed_begin()": ("unibridge_app", "unibridge_staff"),
    "unibridge_seed_staff_role(uuid, text)": ("unibridge_app", "unibridge_staff"),
    "unibridge_set_staff_role(uuid, text)": ("unibridge_staff",),
    "unibridge_staff_actor()": ("unibridge_app", "unibridge_staff", "unibridge_maintenance"),
    "unibridge_staff_begin(text)": ("unibridge_staff",),
    "unibridge_staff_challenge_open(text, uuid, text)": ("unibridge_staff",),
    "unibridge_staff_credential_add(text, uuid, bytea, bytea, bigint, text, text, text, text)": (
        "unibridge_staff",
    ),
    "unibridge_staff_credential_revoke(uuid)": ("unibridge_staff",),
    "unibridge_staff_dev_session(uuid, text)": ("unibridge_staff",),
    "unibridge_staff_mac_ok(text, text, text)": (),
    "unibridge_staff_session_close(text)": ("unibridge_staff",),
    "unibridge_staff_sign_in(uuid, bytea, bigint, text, text, text, text)": ("unibridge_staff",),
    "unibridge_staff_step_up(uuid, bytea, bigint, text, text, text)": ("unibridge_staff",),
    "unibridge_test_clock_allowed()": ("unibridge_app", "unibridge_staff", "unibridge_maintenance"),
}
REVOKE_ALL_FUNCTIONS = "DO $$ DECLARE f regprocedure; BEGIN FOR f IN SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'public' AND p.proname LIKE 'unibridge%' LOOP EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, unibridge_app, unibridge_staff, unibridge_mailer, unibridge_maintenance', f); END LOOP; END $$"
OLD_TEST_CLOCK_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_test_clock_allowed() RETURNS boolean AS $$\n    SELECT coalesce(current_setting('unibridge.test_clock', true), '') = 'on'\n        AND coalesce(current_setting('unibridge.deployed', true), '') = 'off'\n        AND current_database() ~ '_(test|e2e)($|_)';\n$$ LANGUAGE sql STABLE\n"
OLD_DOMAIN_TRANSITION_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_email_domain_transition() RETURNS trigger AS $$\nDECLARE\n    dismissal boolean;\nBEGIN\n    -- Deployed connections (staging, production) carry unibridge.deployed = 'on' (set by the\n    -- application for every connection): there, no demo fixture can be created, approved or\n    -- relabelled, so the demo_seed evidence exemption can't be used at all.\n    IF NEW.source = 'demo_seed' AND current_setting('unibridge.deployed', true) = 'on'\n            AND (TG_OP = 'INSERT' OR OLD.source IS DISTINCT FROM 'demo_seed'\n                 OR NEW.status IS DISTINCT FROM OLD.status) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'demo_seed email domains are not allowed in a deployed database',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF TG_OP = 'INSERT' THEN\n        -- New records start unreviewed; only a marked demo fixture may start approved.\n        IF NEW.status NOT IN ('discovered', 'pending_review')\n                AND NOT (NEW.status = 'approved' AND NEW.source = 'demo_seed') THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a new email domain starts discovered or pending_review',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF NEW.dismissed_by_import_run_id IS NOT NULL THEN\n            RAISE EXCEPTION USING MESSAGE = 'a new email domain is not dismissed',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4c-2: a name whose most recent record was revoked comes back only through an\n        -- administrator's reconsideration (the acting role set by the service layer).\n        IF (SELECT d.status FROM email_domains d\n            WHERE d.domain = NEW.domain AND d.id <> NEW.id\n            ORDER BY d.created_at DESC, d.id DESC LIMIT 1) = 'revoked'\n                AND NOT unibridge_actor_may_decide_trust() THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a revoked email domain comes back only through an administrator''s '\n                    || 'reconsideration',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF NEW.domain IS DISTINCT FROM OLD.domain THEN\n        RAISE EXCEPTION USING MESSAGE = 'email domain names are immutable',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.source IS DISTINCT FROM OLD.source\n            AND NOT (OLD.source = 'legacy' AND NEW.source = 'demo_seed') THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'an email domain''s source only changes from legacy to demo_seed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-4: the matching scope changes only while under review.\n    IF NEW.allow_subdomains IS DISTINCT FROM OLD.allow_subdomains\n            AND OLD.status <> 'pending_review' THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'subdomain policy changes only while a domain is pending review',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D3-6/D4-10: the automatic-dismissal marker is set only by a rollback dismissing a\n    -- never-reviewed candidate, and cleared by any other status change.\n    dismissal := OLD.status = 'discovered' AND NEW.status = 'rejected'\n        AND NEW.dismissed_by_import_run_id IS NOT NULL;\n    IF NEW.dismissed_by_import_run_id IS DISTINCT FROM OLD.dismissed_by_import_run_id\n            AND NEW.dismissed_by_import_run_id IS NOT NULL AND NOT dismissal THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a rollback dismissing a candidate marks it as dismissed by an import',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND NOT dismissal THEN\n        NEW.dismissed_by_import_run_id := NULL;\n    END IF;\n    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n        ('discovered', 'pending_review'), ('discovered', 'rejected'),\n        ('pending_review', 'approved'),\n        ('pending_review', 'rejected'), ('rejected', 'pending_review'),\n        ('rejected', 'discovered'),\n        ('approved', 'retired'), ('approved', 'revoked')\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'email domain status ' || OLD.status || ' -> ' || NEW.status\n                || ' is not allowed',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-10: rediscovery only of an automatic, import-owned dismissal that nobody acted on.\n    IF OLD.status = 'rejected' AND NEW.status = 'discovered' AND (\n            OLD.dismissed_by_import_run_id IS NULL\n            OR EXISTS (SELECT 1 FROM email_domain_evidence e WHERE e.domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM domain_requests r WHERE r.email_domain_id = NEW.id)\n            OR EXISTS (SELECT 1 FROM membership_verifications v WHERE v.email_domain_id = NEW.id)\n            OR EXISTS (\n                SELECT 1 FROM email_domain_events ev\n                WHERE ev.domain_id = NEW.id\n                  AND ev.event NOT IN ('discovered', 'rediscovered', 'association_proposed',\n                                       'association_removed', 'rejected')\n            )) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only a candidate dismissed automatically by an import rollback, with no '\n                || 'review, evidence or request since, can be rediscovered',\n            ERRCODE = 'check_violation';\n    END IF;\n    -- D4-2: decisions about trust are the administrators' (role set by the service layer).\n    IF NEW.status IS DISTINCT FROM OLD.status\n            AND (NEW.status IN ('approved', 'rejected', 'retired', 'revoked')\n                 OR OLD.status = 'rejected')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can make this email domain decision',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    -- PD-14: approval needs institution-authored evidence (not superseded), except for a\n    -- marked demo fixture (kept out of deployed databases by the launch gate).\n    IF NEW.status = 'approved' AND OLD.status <> 'approved' AND NEW.source <> 'demo_seed'\n            AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.id AND e.qualifies\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n            ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'approving an email domain needs institution-authored evidence',\n            ERRCODE = 'check_violation';\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
OLD_ASSOCIATION_CHECK_FUNCTION = "\nCREATE OR REPLACE FUNCTION unibridge_domain_association_check() RETURNS trigger AS $$\nDECLARE\n    rollback_end boolean;\nBEGIN\n    IF TG_OP = 'INSERT' AND NEW.ended_by_import_run_id IS NOT NULL THEN\n        RAISE EXCEPTION USING MESSAGE = 'a new domain association has not ended',\n            ERRCODE = 'check_violation';\n    END IF;\n    IF TG_OP = 'UPDATE' THEN\n        rollback_end := OLD.status = 'proposed' AND NEW.status = 'removed'\n            AND NEW.ended_by_import_run_id IS NOT NULL;\n        IF NEW.ended_by_import_run_id IS DISTINCT FROM OLD.ended_by_import_run_id\n                AND NEW.ended_by_import_run_id IS NOT NULL AND NOT rollback_end THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only a rollback ending a proposed association marks it as '\n                    || 'ended by an import',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF NEW.status IS DISTINCT FROM OLD.status AND NOT rollback_end THEN\n            NEW.ended_by_import_run_id := NULL;\n        END IF;\n        IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (\n            ('proposed', 'approved'), ('proposed', 'removed'),\n            ('approved', 'removed'), ('approved', 'revoked'),\n            ('removed', 'proposed')\n        ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'domain association status ' || OLD.status || ' -> ' || NEW.status\n                    || ' is not allowed',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4-10: a link comes back only if a rollback ended it and its domain was rediscovered.\n        IF OLD.status = 'removed' AND NEW.status = 'proposed' AND (\n                OLD.ended_by_import_run_id IS NULL\n                OR NOT EXISTS (SELECT 1 FROM email_domains d\n                               WHERE d.id = NEW.domain_id AND d.status = 'discovered')) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an association ended by an import rollback can be proposed again',\n                ERRCODE = 'check_violation';\n        END IF;\n        IF OLD.status <> 'proposed' AND OLD.status <> 'removed'\n                AND (NEW.scope IS DISTINCT FROM OLD.scope\n                     OR NEW.group_id IS DISTINCT FROM OLD.group_id) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'a reviewed domain association keeps its scope and group',\n                ERRCODE = 'check_violation';\n        END IF;\n        -- D4-2: approving, ending and revoking links are the administrators' decisions.\n        IF NEW.status IS DISTINCT FROM OLD.status\n                AND NEW.status IN ('approved', 'removed', 'revoked')\n                AND NOT unibridge_actor_may_decide_trust() THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator can make this domain association decision',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    IF TG_OP = 'INSERT' AND NEW.status <> 'proposed'\n            AND NOT EXISTS (SELECT 1 FROM email_domains d\n                            WHERE d.id = NEW.domain_id AND d.source = 'demo_seed')\n            AND NOT unibridge_actor_may_decide_trust() THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'only an administrator can create a reviewed domain association',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    IF NEW.status = 'approved' AND (TG_OP = 'INSERT' OR OLD.status <> 'approved') THEN\n        -- PD-14: evidence about this institution (or, shared, its group), not superseded,\n        -- unless the domain is a marked demo fixture on a non-deployed connection.\n        IF NOT EXISTS (SELECT 1 FROM email_domains d\n                       WHERE d.id = NEW.domain_id AND d.source = 'demo_seed'\n                         AND current_setting('unibridge.deployed', true) IS DISTINCT FROM 'on')\n           AND NOT EXISTS (\n                SELECT 1 FROM email_domain_evidence e\n                WHERE e.domain_id = NEW.domain_id AND e.qualifies\n                  AND ((NEW.scope = 'institution' AND e.university_id = NEW.university_id)\n                       OR (NEW.scope = 'shared' AND e.group_id = NEW.group_id))\n                  AND NOT EXISTS (SELECT 1 FROM email_domain_evidence s\n                                  WHERE s.supersedes_id = e.id)\n           ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'approving a domain association needs institution-authored evidence',\n                ERRCODE = 'check_violation';\n        END IF;\n    END IF;\n    IF NEW.status = 'approved' THEN\n        -- Serialize approvals of the same domain so concurrent ones can't mix scopes.\n        PERFORM 1 FROM email_domains WHERE id = NEW.domain_id FOR UPDATE;\n        IF EXISTS (\n            SELECT 1 FROM email_domain_institutions other\n            WHERE other.domain_id = NEW.domain_id\n              AND other.university_id <> NEW.university_id\n              AND other.status = 'approved'\n              AND (NEW.scope = 'institution' OR other.scope = 'institution'\n                   OR other.group_id IS DISTINCT FROM NEW.group_id)\n        ) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'an institution domain has one institution; a shared domain has one '\n                    || 'group and no institution-scope association',\n                ERRCODE = 'unique_violation';\n        END IF;\n    END IF;\n    RETURN NEW;\nEND;\n$$ LANGUAGE plpgsql\n"
OLD_MEMBERSHIP_TRUST_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_membership_trust_check() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nDECLARE\n    v_state text;\n    v_current uuid;\nBEGIN\n    -- Constrains the runtime roles; the owner (migrations, reviewed maintenance) is trusted.\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN NULL;\n    END IF;\n    -- The row as it is at commit, not as this (possibly earlier) statement left it.\n    SELECT m.verification_state::text, m.current_verification_id INTO v_state, v_current\n    FROM public.university_memberships m WHERE m.id = NEW.id;\n    IF v_state IS NULL THEN\n        RETURN NULL;\n    END IF;\n    IF NOT EXISTS (\n        SELECT 1 FROM public.membership_verifications v\n        WHERE v.id = v_current AND v.membership_id = NEW.id AND v.state::text = v_state\n    ) THEN\n        RAISE EXCEPTION USING\n            MESSAGE = 'a membership''s verification state must match its current verification '\n                || 'record',\n            ERRCODE = 'insufficient_privilege';\n    END IF;\n    RETURN NULL;\nEND;\n$$\n"
OLD_MEMBERSHIP_TRUST_TRIGGER = "CREATE CONSTRAINT TRIGGER university_memberships_trust_check AFTER INSERT OR UPDATE OF verification_state, current_verification_id ON university_memberships DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION unibridge_membership_trust_check()"
OLD_UNIVERSITY_GUARD_FUNCTION = "\nCREATE OR REPLACE FUNCTION public.unibridge_university_guard() RETURNS trigger\nLANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$\nBEGIN\n    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN\n        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\n    END IF;\n    IF current_user <> 'unibridge_staff' THEN\n        IF TG_OP <> 'INSERT' THEN\n            RAISE EXCEPTION USING MESSAGE = 'only staff change institution records',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        IF NEW.data_source <> 'user_submitted' OR NEW.is_active\n                OR NEW.publication_status = 'published' THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'members only suggest unpublished institutions',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n        RETURN NEW;\n    END IF;\n    IF (TG_OP = 'DELETE')\n            OR (TG_OP = 'INSERT' AND (NEW.is_active OR NEW.publication_status = 'published'))\n            OR (TG_OP = 'UPDATE' AND (NEW.is_active IS DISTINCT FROM OLD.is_active\n                OR NEW.publication_status IS DISTINCT FROM OLD.publication_status)) THEN\n        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a\n                       WHERE a.role = 'admin' AND a.step_up) THEN\n            RAISE EXCEPTION USING\n                MESSAGE = 'only an administrator with a fresh step-up publishes, withdraws or '\n                    || 'removes an institution',\n                ERRCODE = 'insufficient_privilege';\n        END IF;\n    END IF;\n    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;\nEND;\n$$\n"
NEW_FUNCTIONS = (
    "unibridge_verification_issue(uuid, uuid, text, text, uuid, integer, integer)",
    "unibridge_verification_release(uuid, text, text)",
    "unibridge_verification_redeem_code(uuid, uuid, text)",
    "unibridge_verification_redeem_token(uuid, text)",
    "unibridge_verification_sweep()",
    "unibridge_verification_consume(uuid, uuid, text, text, uuid, text, uuid)",
    "unibridge_hold_domain(uuid)",
    "unibridge_hold_link(uuid, uuid)",
    "unibridge_verification_token(bytea)",
    "unibridge_verification_code(bytea)",
    "unibridge_verification_counter(uuid)",
    "unibridge_verification_redeemed_check()",
    "unibridge_directory_guard()",
)
NEW_TRIGGERS = (
    ("institution_groups_guard", "institution_groups"),
    ("majors_guard", "majors"),
    ("university_majors_guard", "university_majors"),
    ("directory_import_runs_guard", "directory_import_runs"),
    ("directory_import_changes_guard", "directory_import_changes"),
    ("membership_verifications_redeemed", "membership_verifications"),
)


def _grant(conn: sa.Connection, tables_grants: dict, function_grants: dict, runtime: str) -> None:
    tables = list(
        conn.execute(
            sa.text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars()
    )
    for table in sorted(tables):
        op.execute(f"REVOKE ALL ON TABLE {table} FROM PUBLIC, {runtime}")
        if table == "alembic_version":
            op.execute(f"GRANT SELECT ON TABLE {table} TO unibridge_app, unibridge_staff")
            continue
        if table not in tables_grants:
            raise RuntimeError(f"table {table} has no privilege classification")
        for role, privileges in tables_grants[table].items():
            op.execute(f"GRANT {privileges} ON TABLE {table} TO {role}")
    op.execute(f"GRANT UPDATE ({', '.join(USER_COLUMNS_APP)}) ON TABLE users TO unibridge_app")
    op.execute(f"GRANT UPDATE ({', '.join(USER_COLUMNS_STAFF)}) ON TABLE users TO unibridge_staff")
    op.execute(REVOKE_ALL_FUNCTIONS)
    for function, granted in function_grants.items():
        if granted:
            op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO {', '.join(granted)}")
    op.execute("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO unibridge_app, unibridge_staff")


def upgrade() -> None:
    conn = op.get_bind()
    ready = conn.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'unibridge_mailer') "
            "AND has_database_privilege('unibridge_mailer', current_database(), 'CONNECT')"
        )
    )
    if not ready:
        raise RuntimeError(
            "Migration 0017 needs the unibridge_mailer role: run backend/db/roles.sql on the "
            "cluster, then backend/db/database.sql on this database, then migrate again."
        )
    op.execute("GRANT USAGE ON SCHEMA public TO unibridge_mailer")
    op.execute(PRIVATE_SCHEMA)
    op.execute("REVOKE ALL ON SCHEMA unibridge_private FROM PUBLIC")
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "verification_proofs",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("secret", sa.LargeBinary(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("address_digest", sa.String(length=64), nullable=False),
        sa.Column("max_attempts", sa.SmallInteger(), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["verification_requests.id"],
            name=op.f("fk_verification_proofs_request_id_verification_requests"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("request_id", name=op.f("pk_verification_proofs")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_verification_proofs_token_hash")),
    )
    op.create_table(
        "verification_redemptions",
        sa.Column("backend_pid", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("xact_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("email_hash", sa.String(length=64), nullable=False),
        sa.Column("email_domain", sa.String(length=253), nullable=False),
        sa.Column("email_domain_id", sa.Uuid(), nullable=True),
        sa.Column("scope", sa.String(length=20), nullable=True),
        sa.Column("group_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["verification_requests.id"],
            name=op.f("fk_verification_redemptions_request_id_verification_requests"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("backend_pid", "xact_id", name=op.f("pk_verification_redemptions")),
    )
    # Codes issued before this migration can't be checked any more: supersede them.
    op.execute(
        "UPDATE verification_requests SET superseded_at = now() "
        "WHERE verified_at IS NULL AND superseded_at IS NULL"
    )
    op.drop_constraint(
        op.f("uq_verification_requests_token_hash"), "verification_requests", type_="unique"
    )
    op.drop_column("verification_requests", "token_hash")
    op.drop_column("verification_requests", "attempts")
    op.drop_column("verification_requests", "code_hash")
    # ### end Alembic commands ###

    op.execute("DROP TRIGGER university_memberships_trust_check ON university_memberships")
    for statement in (
        TEST_CLOCK_FUNCTION,
        DOMAIN_TRANSITION_FUNCTION,
        ASSOCIATION_CHECK_FUNCTION,
        MEMBERSHIP_TRUST_FUNCTION,
        MEMBERSHIP_TRUST_TRIGGER,
        UNIVERSITY_GUARD_FUNCTION,
        *FUNCTIONS,
        *TRIGGERS,
    ):
        op.execute(statement)
    _grant(conn, TABLE_GRANTS, FUNCTION_GRANTS, RUNTIME)


def downgrade() -> None:
    conn = op.get_bind()
    if conn.scalar(sa.text("SELECT count(*) FROM unibridge_deployment WHERE deployed")):
        raise RuntimeError(
            "Refusing to downgrade 0017 on a database marked deployed: it would put member "
            "verification codes back where the public role can read them."
        )
    for trigger, table in NEW_TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
    op.execute("DROP TRIGGER university_memberships_trust_check ON university_memberships")
    for signature in NEW_FUNCTIONS:
        op.execute(f"DROP FUNCTION IF EXISTS {signature}")
    for statement in (
        OLD_TEST_CLOCK_FUNCTION,
        OLD_DOMAIN_TRANSITION_FUNCTION,
        OLD_ASSOCIATION_CHECK_FUNCTION,
        OLD_MEMBERSHIP_TRUST_FUNCTION,
        OLD_MEMBERSHIP_TRUST_TRIGGER,
        OLD_UNIVERSITY_GUARD_FUNCTION,
    ):
        op.execute(statement)
    # Pending codes can't move back: supersede them, and give the old columns unusable values.
    op.execute(
        "UPDATE verification_requests SET superseded_at = now() "
        "WHERE verified_at IS NULL AND superseded_at IS NULL"
    )
    # ### commands auto generated by Alembic - please adjust! ###
    op.add_column(
        "verification_requests",
        sa.Column("code_hash", sa.VARCHAR(length=64), autoincrement=False, nullable=True),
    )
    op.add_column(
        "verification_requests",
        sa.Column(
            "attempts",
            sa.INTEGER(),
            server_default=sa.text("0"),
            autoincrement=False,
            nullable=False,
        ),
    )
    op.add_column(
        "verification_requests",
        sa.Column("token_hash", sa.VARCHAR(length=64), autoincrement=False, nullable=True),
    )
    op.execute(
        "UPDATE verification_requests SET code_hash = repeat('0', 64), "
        "token_hash = encode(sha256(convert_to('retired:' || id::text, 'UTF8')), 'hex')"
    )
    op.alter_column("verification_requests", "code_hash", nullable=False)
    op.alter_column("verification_requests", "token_hash", nullable=False)
    op.create_unique_constraint(
        op.f("uq_verification_requests_token_hash"),
        "verification_requests",
        ["token_hash"],
        postgresql_nulls_not_distinct=False,
    )
    op.drop_table("verification_redemptions")
    op.drop_table("verification_proofs")
    # ### end Alembic commands ###
    op.execute("DROP SCHEMA IF EXISTS unibridge_private CASCADE")
    _grant(conn, OLD_TABLE_GRANTS, OLD_FUNCTION_GRANTS, RUNTIME)
