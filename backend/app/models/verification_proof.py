"""Protected member email verification (security plan, stage D1).

Mailbox proof (the emailed link token and 6-digit code) is created, delivered and checked by
the database, never by the public runtime role:

* ``unibridge_verification_issue`` (public role) creates the request and its **proof**: a random
  per-request secret in ``verification_proofs``, which no runtime role can read. The token and
  code are derived from it; nothing returned to the caller reveals them. The address is bound as
  an HMAC under that secret, and the domain and link must be approved for the membership's
  institution.
* ``unibridge_verification_release`` (**mailer role only**: the email worker) returns the code
  and token for the address the request was issued to, and nothing for any other recipient.
* ``unibridge_verification_redeem_code`` / ``_redeem_token`` (public role) check the proof,
  mark the request used and leave a one-transaction **redemption** that the
  ``membership_verifications_redeemed`` trigger consumes: a runtime role can insert a trusted
  code-flow record only for exactly that member, membership, institution, domain and address.
* Code attempts are counted by a per-request sequence in the owner-only ``unibridge_private``
  schema. ``nextval`` isn't transactional, so rolling back doesn't return an attempt: guessing
  can't be retried by a caller that controls its own transaction.

Every function is SECURITY DEFINER, owned by ``unibridge_owner``, with a fixed search_path.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

MAX_ATTEMPTS = 5  # the database's ceiling; the application setting may only be lower
MAX_TTL_MINUTES = 60
ISSUE_LIMIT_PER_MEMBERSHIP_HOUR = 10
ISSUE_LIMIT_PER_ADDRESS_DAY = 10


class VerificationProof(Base):
    """Owner-only: the secret behind one request's link token and code."""

    __tablename__ = "verification_proofs"

    request_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("verification_requests.id", ondelete="CASCADE"), primary_key=True
    )
    secret: Mapped[bytes] = mapped_column(sa.LargeBinary)
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    address_digest: Mapped[str] = mapped_column(sa.String(64))
    max_attempts: Mapped[int] = mapped_column(sa.SmallInteger)
    released_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())


class VerificationRedemption(Base):
    """Owner-only: a redeemed proof, valid for the rest of the transaction that redeemed it."""

    __tablename__ = "verification_redemptions"

    backend_pid: Mapped[int] = mapped_column(sa.Integer, primary_key=True, autoincrement=False)
    xact_id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=False)
    request_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("verification_requests.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID]
    membership_id: Mapped[uuid.UUID]
    email_hash: Mapped[str] = mapped_column(sa.String(64))
    email_domain: Mapped[str] = mapped_column(sa.String(253))
    email_domain_id: Mapped[uuid.UUID | None]
    scope: Mapped[str | None] = mapped_column(sa.String(20))
    group_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())


PRIVATE_SCHEMA = "CREATE SCHEMA IF NOT EXISTS unibridge_private"

# The link token and the code, derived from the request's secret (owner-only helpers).
DERIVE_FUNCTIONS = (
    """
CREATE OR REPLACE FUNCTION public.unibridge_verification_token(p_secret bytea) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT pg_catalog.encode(public.hmac('link-token'::bytea, p_secret, 'sha256'), 'hex');
$$
""",
    """
CREATE OR REPLACE FUNCTION public.unibridge_verification_code(p_secret bytea) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT pg_catalog.lpad((((('x' || pg_catalog.substr(pg_catalog.encode(
        public.hmac('code'::bytea, p_secret, 'sha256'), 'hex'), 1, 15))::bit(60)::bigint)
        % 1000000)::text), 6, '0');
$$
""",
    """
CREATE OR REPLACE FUNCTION public.unibridge_verification_counter(p_request uuid) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT pg_catalog.format('unibridge_private.%I',
        'attempts_' || pg_catalog.replace(p_request::text, '-', ''));
$$
""",
)

# Shared checks: verification paused (the latest switch event), and the request's domain and
# link still approved for the membership's institution (demo fixtures never when deployed).
_PAUSED = """coalesce((SELECT e.paused FROM public.verification_control_events e
                 ORDER BY e.created_at DESC, e.id DESC LIMIT 1), false)"""

ISSUE_FUNCTION = f"""
CREATE OR REPLACE FUNCTION public.unibridge_verification_issue(
    p_user uuid, p_membership uuid, p_address text, p_email_hash text, p_email_domain_id uuid,
    p_ttl_minutes integer, p_max_attempts integer
) RETURNS TABLE (verification_id uuid, expires_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_university uuid;
    v_address text := pg_catalog.lower(p_address);
    v_domain text;
    v_scope text;
    v_group uuid;
    v_id uuid := pg_catalog.gen_random_uuid();
    v_secret bytea := public.gen_random_bytes(32);
    v_expires timestamptz;
    v_old uuid;
BEGIN
    SELECT m.university_id INTO v_university FROM public.university_memberships m
     WHERE m.id = p_membership AND m.user_id = p_user FOR UPDATE;
    IF v_university IS NULL THEN
        RAISE EXCEPTION USING MESSAGE = 'no such membership', ERRCODE = 'no_data_found';
    END IF;
    IF v_address !~ '^[a-z0-9._%+-]+@[a-z0-9.-]+$' OR p_email_hash !~ '^[0-9a-f]{{64}}$' THEN
        RAISE EXCEPTION USING MESSAGE = 'malformed address', ERRCODE = 'check_violation';
    END IF;
    v_domain := pg_catalog.split_part(v_address, '@', 2);
    IF {_PAUSED} THEN
        RAISE EXCEPTION USING MESSAGE = 'verification is paused',
            ERRCODE = 'insufficient_privilege';
    END IF;
    SELECT a.scope::text, a.group_id INTO v_scope, v_group
      FROM public.email_domains d
      JOIN public.email_domain_institutions a ON a.domain_id = d.id
     WHERE d.id = p_email_domain_id AND a.university_id = v_university
       AND d.status = 'approved' AND a.status = 'approved'
       AND NOT (d.source = 'demo_seed' AND public.unibridge_is_deployed())
       AND (v_domain = d.domain
            OR (d.allow_subdomains
                AND pg_catalog.right(v_domain, pg_catalog.length(d.domain) + 1) = '.' || d.domain));
    IF NOT FOUND THEN
        RAISE EXCEPTION USING
            MESSAGE = 'the address isn''t at an approved domain for this institution',
            ERRCODE = 'insufficient_privilege';
    END IF;
    -- Abuse limits the caller can't reset (requests are read-only to every runtime role).
    IF (SELECT pg_catalog.count(*) FROM public.verification_requests r
         WHERE r.membership_id = p_membership
           AND r.created_at > pg_catalog.now() - interval '1 hour')
           >= {ISSUE_LIMIT_PER_MEMBERSHIP_HOUR}
       OR (SELECT pg_catalog.count(*) FROM public.verification_requests r
            WHERE r.email_hash = p_email_hash
              AND r.created_at > pg_catalog.now() - interval '1 day')
           >= {ISSUE_LIMIT_PER_ADDRESS_DAY} THEN
        RAISE EXCEPTION USING MESSAGE = 'too many verification codes requested',
            ERRCODE = 'program_limit_exceeded';
    END IF;
    -- A new request supersedes earlier pending ones for this membership.
    FOR v_old IN UPDATE public.verification_requests r SET superseded_at = pg_catalog.now()
                  WHERE r.membership_id = p_membership AND r.user_id = p_user
                    AND r.verified_at IS NULL AND r.superseded_at IS NULL
                  RETURNING r.id
    LOOP
        EXECUTE 'DROP SEQUENCE IF EXISTS ' || public.unibridge_verification_counter(v_old);
    END LOOP;
    v_expires := pg_catalog.now() + pg_catalog.make_interval(
        mins => LEAST(GREATEST(p_ttl_minutes, 1), {MAX_TTL_MINUTES}));
    INSERT INTO public.verification_requests
        (id, user_id, membership_id, email_domain, email_hash, expires_at, email_domain_id,
         scope, group_id, created_at)
    VALUES (v_id, p_user, p_membership, v_domain, p_email_hash, v_expires, p_email_domain_id,
            v_scope, v_group, pg_catalog.now());
    INSERT INTO public.verification_proofs
        (request_id, secret, token_hash, address_digest, max_attempts)
    VALUES (v_id, v_secret,
            pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(
                public.unibridge_verification_token(v_secret), 'UTF8')), 'hex'),
            pg_catalog.encode(public.hmac(pg_catalog.convert_to(v_address, 'UTF8'), v_secret,
                                          'sha256'), 'hex'),
            LEAST(GREATEST(p_max_attempts, 1), {MAX_ATTEMPTS}));
    EXECUTE 'CREATE SEQUENCE ' || public.unibridge_verification_counter(v_id)
        || ' MINVALUE 1 MAXVALUE 1000 NO CYCLE';
    RETURN QUERY SELECT v_id, v_expires;
END;
$$
"""  # noqa: S608 - static SQL built from module constants

RELEASE_FUNCTION = f"""
CREATE OR REPLACE FUNCTION public.unibridge_verification_release(
    p_request uuid, p_recipient text, p_identity_hash text
) RETURNS TABLE (code text, token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_request public.verification_requests%ROWTYPE;
    v_proof public.verification_proofs%ROWTYPE;
    v_recipient text := pg_catalog.lower(p_recipient);
BEGIN
    SELECT * INTO v_request FROM public.verification_requests r WHERE r.id = p_request;
    SELECT * INTO v_proof FROM public.verification_proofs p WHERE p.request_id = p_request
       FOR UPDATE;
    IF v_request.id IS NULL OR v_proof.request_id IS NULL
            OR v_request.verified_at IS NOT NULL OR v_request.superseded_at IS NOT NULL
            OR v_request.expires_at <= pg_catalog.now() THEN
        RAISE EXCEPTION USING MESSAGE = 'this verification is no longer pending',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF {_PAUSED} THEN
        RAISE EXCEPTION USING MESSAGE = 'verification is paused',
            ERRCODE = 'insufficient_privilege';
    END IF;
    -- Only to the address it was issued for: the bound address, its domain and its identity.
    IF pg_catalog.encode(public.hmac(pg_catalog.convert_to(v_recipient, 'UTF8'), v_proof.secret,
                                     'sha256'), 'hex') <> v_proof.address_digest
            OR pg_catalog.split_part(v_recipient, '@', 2) <> v_request.email_domain
            OR p_identity_hash IS DISTINCT FROM v_request.email_hash THEN
        RAISE EXCEPTION USING MESSAGE = 'not the address this verification was issued to',
            ERRCODE = 'insufficient_privilege';
    END IF;
    UPDATE public.verification_proofs p SET released_at = pg_catalog.now()
     WHERE p.request_id = p_request;
    RETURN QUERY SELECT public.unibridge_verification_code(v_proof.secret),
                        public.unibridge_verification_token(v_proof.secret);
END;
$$
"""  # noqa: S608 - static SQL built from module constants

_RECORD_REDEMPTION = """
    UPDATE public.verification_requests r SET verified_at = pg_catalog.now()
     WHERE r.id = v_request.id;
    EXECUTE 'DROP SEQUENCE IF EXISTS ' || public.unibridge_verification_counter(v_request.id);
    DELETE FROM public.verification_redemptions x
     WHERE (x.backend_pid = pg_catalog.pg_backend_pid() AND x.xact_id <> v_xact)
        OR x.created_at < pg_catalog.now() - interval '1 day';
    INSERT INTO public.verification_redemptions
        (backend_pid, xact_id, request_id, user_id, membership_id, email_hash, email_domain,
         email_domain_id, scope, group_id)
    VALUES (pg_catalog.pg_backend_pid(), v_xact, v_request.id, v_request.user_id,
            v_request.membership_id, v_request.email_hash, v_request.email_domain,
            v_request.email_domain_id, v_request.scope::text, v_request.group_id)
    ON CONFLICT (backend_pid, xact_id) DO UPDATE SET
        request_id = EXCLUDED.request_id, user_id = EXCLUDED.user_id,
        membership_id = EXCLUDED.membership_id, email_hash = EXCLUDED.email_hash,
        email_domain = EXCLUDED.email_domain, email_domain_id = EXCLUDED.email_domain_id,
        scope = EXCLUDED.scope, group_id = EXCLUDED.group_id, created_at = pg_catalog.now();
"""

_PENDING_CHECK = f"""
    IF v_request.verified_at IS NOT NULL OR v_request.superseded_at IS NOT NULL
            OR v_request.expires_at <= pg_catalog.now() THEN
        RETURN QUERY SELECT 'not_pending'::text, 0, v_request.id;
        RETURN;
    END IF;
    IF {_PAUSED} THEN
        RETURN QUERY SELECT 'paused'::text, 0, v_request.id;
        RETURN;
    END IF;
"""

REDEEM_CODE_FUNCTION = f"""
CREATE OR REPLACE FUNCTION public.unibridge_verification_redeem_code(
    p_user uuid, p_request uuid, p_code text
) RETURNS TABLE (outcome text, attempts_remaining integer, verification_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;
    v_request public.verification_requests%ROWTYPE;
    v_proof public.verification_proofs%ROWTYPE;
    v_attempt bigint;
BEGIN
    SELECT * INTO v_request FROM public.verification_requests r WHERE r.id = p_request
       FOR UPDATE;
    IF v_request.id IS NULL OR v_request.user_id IS DISTINCT FROM p_user THEN
        RETURN QUERY SELECT 'not_found'::text, 0, NULL::uuid;
        RETURN;
    END IF;
{_PENDING_CHECK}
    SELECT * INTO v_proof FROM public.verification_proofs p WHERE p.request_id = p_request;
    IF v_proof.request_id IS NULL
            OR pg_catalog.to_regclass(public.unibridge_verification_counter(p_request)) IS NULL
            THEN
        RETURN QUERY SELECT 'not_pending'::text, 0, v_request.id;
        RETURN;
    END IF;
    -- Not transactional: a rolled-back guess still counts.
    v_attempt := pg_catalog.nextval(public.unibridge_verification_counter(p_request)::regclass);
    IF v_attempt > v_proof.max_attempts THEN
        RETURN QUERY SELECT 'too_many_attempts'::text, 0, v_request.id;
        RETURN;
    END IF;
    IF p_code IS NULL OR public.hmac(pg_catalog.convert_to(p_code, 'UTF8'), v_proof.secret,
                                     'sha256')
            <> public.hmac(pg_catalog.convert_to(
                   public.unibridge_verification_code(v_proof.secret), 'UTF8'),
                   v_proof.secret, 'sha256') THEN
        RETURN QUERY SELECT 'invalid_code'::text,
            (v_proof.max_attempts - v_attempt)::integer, v_request.id;
        RETURN;
    END IF;
{_RECORD_REDEMPTION}
    RETURN QUERY SELECT 'verified'::text, (v_proof.max_attempts - v_attempt)::integer,
        v_request.id;
END;
$$
"""  # noqa: S608 - static SQL built from module constants

REDEEM_TOKEN_FUNCTION = f"""
CREATE OR REPLACE FUNCTION public.unibridge_verification_redeem_token(
    p_user uuid, p_token text
) RETURNS TABLE (outcome text, attempts_remaining integer, verification_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;
    v_request public.verification_requests%ROWTYPE;
    v_target uuid;
BEGIN
    SELECT p.request_id INTO v_target FROM public.verification_proofs p
     WHERE p.token_hash = pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(
               coalesce(p_token, ''), 'UTF8')), 'hex');
    IF v_target IS NULL THEN
        RETURN QUERY SELECT 'invalid_token'::text, 0, NULL::uuid;
        RETURN;
    END IF;
    SELECT * INTO v_request FROM public.verification_requests r WHERE r.id = v_target
       FOR UPDATE;
    IF v_request.user_id IS DISTINCT FROM p_user THEN
        RETURN QUERY SELECT 'not_found'::text, 0, NULL::uuid;
        RETURN;
    END IF;
{_PENDING_CHECK}
{_RECORD_REDEMPTION}
    RETURN QUERY SELECT 'verified'::text, 0, v_request.id;
END;
$$
"""  # noqa: S608 - static SQL built from module constants

# Housekeeping: counters of requests that can no longer be redeemed (expired a day ago, or gone).
SWEEP_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_verification_sweep() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_name text;
    v_count integer := 0;
BEGIN
    FOR v_name IN
        SELECT c.relname FROM pg_catalog.pg_class c
          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'unibridge_private' AND c.relkind = 'S'
           AND c.relname LIKE 'attempts\\_%'
           AND NOT EXISTS (
               SELECT 1 FROM public.verification_requests r
                WHERE 'attempts_' || pg_catalog.replace(r.id::text, '-', '') = c.relname
                  AND r.verified_at IS NULL AND r.superseded_at IS NULL
                  AND r.expires_at > pg_catalog.now() - interval '1 day')
    LOOP
        EXECUTE pg_catalog.format('DROP SEQUENCE IF EXISTS unibridge_private.%I', v_name);
        v_count := v_count + 1;
    END LOOP;
    RETURN v_count;
END;
$$
"""

# Stage D3 keeps UPDATE on domains and links from the public role, and PostgreSQL wants UPDATE
# for row locks: confirmation's shared locks against a concurrent revocation (D4d-8) are taken
# here instead. They only lock; nothing is returned or changed.
HOLD_FUNCTIONS = (
    """
CREATE OR REPLACE FUNCTION public.unibridge_hold_domain(p_domain uuid) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT NULL::void FROM (SELECT d.id FROM public.email_domains d WHERE d.id = p_domain
                            FOR SHARE) held;
$$
""",
    """
CREATE OR REPLACE FUNCTION public.unibridge_hold_link(p_domain uuid, p_university uuid)
RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT NULL::void FROM (SELECT a.domain_id FROM public.email_domain_institutions a
                            WHERE a.domain_id = p_domain AND a.university_id = p_university
                            FOR SHARE) held;
$$
""",
)

# A runtime role inserts a verification record only as a trusted code-flow verification backed
# by a redemption in this transaction, for exactly what was redeemed. Anything else (pending
# review, legacy backfills) is the owner's: migrations and reviewed maintenance.
CONSUME_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_verification_consume(
    p_user uuid, p_membership uuid, p_email_hash text, p_domain text, p_email_domain_id uuid,
    p_scope text, p_group uuid
) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    DELETE FROM public.verification_redemptions x
     WHERE x.backend_pid = pg_catalog.pg_backend_pid()
       AND x.xact_id = pg_catalog.pg_current_xact_id()::text::bigint
       AND x.user_id = p_user AND x.membership_id = p_membership
       AND x.email_hash = p_email_hash AND x.email_domain = p_domain
       AND x.email_domain_id IS NOT DISTINCT FROM p_email_domain_id
       AND p_scope = CASE WHEN x.scope = 'shared' THEN 'shared' ELSE 'institution' END
       AND p_group IS NOT DISTINCT FROM CASE WHEN x.scope = 'shared' THEN x.group_id END;
    RETURN FOUND;
END;
$$
"""

# Stage D3 keeps UPDATE on domains and links from the public role, and PostgreSQL wants UPDATE
# for row locks: confirmation's shared locks against a concurrent revocation (D4d-8) are taken
# here instead. They only lock; nothing is returned or changed.
HOLD_FUNCTIONS = (
    """
CREATE OR REPLACE FUNCTION public.unibridge_hold_domain(p_domain uuid) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT NULL::void FROM (SELECT d.id FROM public.email_domains d WHERE d.id = p_domain
                            FOR SHARE) held;
$$
""",
    """
CREATE OR REPLACE FUNCTION public.unibridge_hold_link(p_domain uuid, p_university uuid)
RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT NULL::void FROM (SELECT a.domain_id FROM public.email_domain_institutions a
                            WHERE a.domain_id = p_domain AND a.university_id = p_university
                            FOR SHARE) held;
$$
""",
)

# A runtime role inserts a verification record only as a trusted code-flow verification backed
# by a redemption in this transaction, for exactly what was redeemed. Anything else (pending
# review, legacy backfills) is the owner's: migrations and reviewed maintenance. Runs as the
# caller (so ``current_user`` is the caller's role); the redemption itself is consumed by the
# definer function above.
REDEEMED_CHECK_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_verification_redeemed_check() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_member public.university_memberships%ROWTYPE;
BEGIN
    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',
                            'unibridge_maintenance') THEN
        RETURN NEW;
    END IF;
    IF NEW.state <> 'trusted' OR NEW.source <> 'code_flow' THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only a redeemed code-flow verification can be recorded at runtime',
            ERRCODE = 'insufficient_privilege';
    END IF;
    SELECT * INTO v_member FROM public.university_memberships m WHERE m.id = NEW.membership_id;
    IF v_member.id IS NULL OR v_member.user_id <> NEW.user_id
            OR v_member.university_id <> NEW.university_id
            OR NEW.relationship_at_verification::text
               IS DISTINCT FROM v_member.relationship_type::text
            OR NEW.expires_at > NEW.verified_at + interval '366 days'
            OR (NEW.verified_at > pg_catalog.now() + interval '5 minutes'
                AND NOT public.unibridge_test_clock_allowed()) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'a verification record must match its membership and redemption',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF NOT public.unibridge_verification_consume(
            NEW.user_id, NEW.membership_id, NEW.email_hash, NEW.domain, NEW.email_domain_id,
            NEW.scope::text, NEW.group_id) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'a trusted verification needs a code redeemed in this transaction',
            ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END;
$$
"""

FUNCTIONS: tuple[str, ...] = (
    *DERIVE_FUNCTIONS,
    ISSUE_FUNCTION,
    RELEASE_FUNCTION,
    REDEEM_CODE_FUNCTION,
    REDEEM_TOKEN_FUNCTION,
    SWEEP_FUNCTION,
    *HOLD_FUNCTIONS,
    CONSUME_FUNCTION,
    REDEEMED_CHECK_FUNCTION,
)

TRIGGERS: tuple[str, ...] = (
    "CREATE TRIGGER membership_verifications_redeemed BEFORE INSERT ON membership_verifications "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_verification_redeemed_check()",
)

DEFINER_FUNCTIONS: tuple[str, ...] = (
    "unibridge_verification_issue(uuid, uuid, text, text, uuid, integer, integer)",
    "unibridge_verification_release(uuid, text, text)",
    "unibridge_verification_redeem_code(uuid, uuid, text)",
    "unibridge_verification_redeem_token(uuid, text)",
    "unibridge_verification_sweep()",
    "unibridge_verification_consume(uuid, uuid, text, text, uuid, text, uuid)",
    "unibridge_hold_domain(uuid)",
    "unibridge_hold_link(uuid, uuid)",
)


def _create_rules(target: sa.MetaData, connection: sa.Connection, **_: object) -> None:
    """``create_all`` (test database): after every table exists."""
    for statement in (PRIVATE_SCHEMA, *FUNCTIONS, *TRIGGERS):
        connection.exec_driver_sql(statement)


sa.event.listen(Base.metadata, "after_create", _create_rules)
