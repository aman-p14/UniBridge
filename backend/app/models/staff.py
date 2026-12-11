"""Staff authority in the database (security plan, stages A-B).

The database never takes a caller's word for who is acting. Authority comes from two things a
public credential can't produce:

* **The database role** of the connection (``current_user``). ``unibridge_staff`` is the staff
  service's login; ``unibridge_app`` (public API, worker) can't become it. This establishes the
  *service's* authority only.
* **A staff action context** for the current transaction, created only by
  ``unibridge_staff_begin(token_hash)``. That is a SECURITY DEFINER function only
  ``unibridge_staff`` may execute; it validates a live staff session (stage C: opened after
  passkey sign-in) for a user with an active staff grant, and records *that* user, their staff
  role and whether their passkey step-up is fresh. This establishes the *human actor*.

Trust decisions need both: the staff role **and** an administrator context with a fresh
step-up (``unibridge_actor_may_decide_trust``). Moderator-level writes need a staff context of
either role. Audit rows written by staff must name the authenticated actor
(``unibridge_bind_actor``), so a staff write can't fabricate who did it.

Staff grants, sessions and contexts are owned by ``unibridge_owner``. The public role has no
privileges on them at all; the staff role can read grants and sessions but writes them only
through the definer functions (stage C adds passkey credentials the same way).

What this can't stop: whoever holds the *staff* database credential can call the staff
functions the staff service calls. See the README (Security design).

Not deployed vs deployed: ``unibridge_deployment`` (owner-written, default **deployed**, so a
database fails closed) replaces the forgeable ``unibridge.deployed`` setting for trust
decisions: demo seeding and development staff sessions only work where it says not deployed.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

STEP_UP_WINDOW = "5 minutes"  # in unibridge_staff_begin


class StaffGrant(Base):
    """Who is staff, and at which level. The source of truth for staff authority."""

    __tablename__ = "staff_grants"
    __table_args__ = (sa.CheckConstraint("role IN ('moderator', 'admin')", name="staff_role"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(sa.String(20))
    granted_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
    granted_by_id: Mapped[uuid.UUID | None]  # no FK: history outlives accounts
    revoked_at: Mapped[datetime | None]


class StaffGrantEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only history of staff grants."""

    __tablename__ = "staff_grant_events"

    user_id: Mapped[uuid.UUID]  # no FK: history outlives accounts
    event: Mapped[str] = mapped_column(sa.String(20))  # granted | changed | revoked
    role: Mapped[str | None] = mapped_column(sa.String(20))
    actor_id: Mapped[uuid.UUID | None]  # None: bootstrap by the migration identity


class StaffSession(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A staff session (stage C issues these after passkey sign-in). Only a hash is stored."""

    __tablename__ = "staff_sessions"
    __table_args__ = (sa.CheckConstraint("length(token_hash) = 64", name="token_hash_length"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    step_up_at: Mapped[datetime | None]
    last_seen_at: Mapped[datetime | None]
    # Stage C: the CSRF token's hash, and the passkey the session was opened with (revoking the
    # passkey ends the session).
    csrf_hash: Mapped[str | None] = mapped_column(sa.String(64))
    credential_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("staff_credentials.id", ondelete="SET NULL")
    )


class StaffCredential(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A staff member's passkey (stage C). The public key is not secret; the staff service reads
    it to verify assertions. Written only through definer functions."""

    __tablename__ = "staff_credentials"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    credential_id: Mapped[bytes] = mapped_column(sa.LargeBinary, unique=True)
    public_key: Mapped[bytes] = mapped_column(sa.LargeBinary)
    sign_count: Mapped[int] = mapped_column(sa.BigInteger, server_default="0")
    transports: Mapped[str | None] = mapped_column(sa.String(200))
    label: Mapped[str | None] = mapped_column(sa.String(80))
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class StaffChallenge(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A WebAuthn challenge, generated by the database, single use, five minutes."""

    __tablename__ = "staff_challenges"
    __table_args__ = (
        sa.CheckConstraint("purpose IN ('sign_in', 'step_up', 'enroll')", name="purpose"),
    )

    purpose: Mapped[str] = mapped_column(sa.String(20))
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("staff_sessions.id", ondelete="CASCADE")
    )
    enrollment_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("staff_enrollments.id", ondelete="CASCADE")
    )
    challenge: Mapped[bytes] = mapped_column(sa.LargeBinary)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class StaffEnrollment(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A one-time passkey enrollment, issued only by the migration identity (CLI) after an
    out-of-band identity check. Only a hash of the token is stored."""

    __tablename__ = "staff_enrollments"
    __table_args__ = (sa.CheckConstraint("length(token_hash) = 64", name="token_hash_length"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class StaffAuthEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only history of staff authentication: enrollments, sign-ins, step-ups, sign-outs,
    revocations. Written only by definer functions."""

    __tablename__ = "staff_auth_events"

    user_id: Mapped[uuid.UUID]  # no FK: history outlives accounts
    event: Mapped[str] = mapped_column(sa.String(30))
    credential_id: Mapped[uuid.UUID | None]
    session_id: Mapped[uuid.UUID | None]
    actor_id: Mapped[uuid.UUID | None]


class StaffAttestationKey(Base):
    """Keys the database checks staff-service attestations with (HMAC-SHA-256). Owner-only: no
    runtime role can read them, so a stolen database credential can't attest a passkey check.
    The staff service holds the same keys (``STAFF_ATTESTATION_KEYS``) from the secret store."""

    __tablename__ = "staff_attestation_keys"

    version: Mapped[str] = mapped_column(sa.String(10), primary_key=True)
    key: Mapped[bytes] = mapped_column(sa.LargeBinary)
    created_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
    retired_at: Mapped[datetime | None]


class StaffActionContext(Base):
    """Who is acting in the current transaction, as validated by ``unibridge_staff_begin``.
    Keyed by backend process and transaction id, so it can't leak into another transaction."""

    __tablename__ = "staff_action_contexts"

    backend_pid: Mapped[int] = mapped_column(primary_key=True)
    xact_id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True)
    user_id: Mapped[uuid.UUID | None]  # None for a 'seed' context
    role: Mapped[str] = mapped_column(sa.String(20))  # moderator | admin | seed
    step_up: Mapped[bool]
    session_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())


class DeploymentMarker(Base):
    """One row: is this a deployed database? Written by the migration identity only."""

    __tablename__ = "unibridge_deployment"
    __table_args__ = (sa.CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(
        sa.SmallInteger, primary_key=True, autoincrement=False, default=1
    )
    deployed: Mapped[bool] = mapped_column(server_default=sa.true())


# --- Functions ------------------------------------------------------------------------------
# Definer functions: owned by unibridge_owner, fixed search_path, every name schema-qualified,
# EXECUTE revoked from PUBLIC and granted to named roles only (app.db.privileges).

IS_DEPLOYED_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_is_deployed() RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    -- Fails closed: no row means deployed.
    SELECT coalesce((SELECT d.deployed FROM public.unibridge_deployment d WHERE d.id = 1), true);
$$
"""

STAFF_ACTOR_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_staff_actor()
RETURNS TABLE (user_id uuid, role text, step_up boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT c.user_id, c.role::text, c.step_up
    FROM public.staff_action_contexts c
    WHERE c.backend_pid = pg_catalog.pg_backend_pid()
      AND c.xact_id = pg_catalog.pg_current_xact_id_if_assigned()::text::bigint;
$$
"""

_RECORD_CONTEXT = """
    DELETE FROM public.staff_action_contexts c
    WHERE (c.backend_pid = pg_catalog.pg_backend_pid() AND c.xact_id <> v_xact)
       OR c.created_at < pg_catalog.now() - interval '1 day';
    INSERT INTO public.staff_action_contexts
        (backend_pid, xact_id, user_id, role, step_up, session_id)
    VALUES (pg_catalog.pg_backend_pid(), v_xact, v_user, v_role, v_step_up, v_session)
    ON CONFLICT (backend_pid, xact_id) DO UPDATE SET
        user_id = EXCLUDED.user_id, role = EXCLUDED.role, step_up = EXCLUDED.step_up,
        session_id = EXCLUDED.session_id, created_at = pg_catalog.now();
"""

STAFF_BEGIN_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_staff_begin(p_token_hash text)
RETURNS TABLE (user_id uuid, role text, step_up boolean, csrf_hash text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;
    v_user uuid;
    v_role text;
    v_step_up boolean;
    v_session uuid;
    v_csrf text;
BEGIN
    SELECT s.id, s.user_id, g.role,
           coalesce(s.step_up_at > pg_catalog.now() - interval '5 minutes', false), s.csrf_hash
      INTO v_session, v_user, v_role, v_step_up, v_csrf
      FROM public.staff_sessions s
      JOIN public.staff_grants g ON g.user_id = s.user_id AND g.revoked_at IS NULL
      JOIN public.users u ON u.id = s.user_id AND u.status = 'active'
     WHERE s.token_hash = p_token_hash
       AND s.revoked_at IS NULL
       AND s.expires_at > pg_catalog.now()
       AND (s.credential_id IS NULL OR EXISTS (
            SELECT 1 FROM public.staff_credentials c
            WHERE c.id = s.credential_id AND c.revoked_at IS NULL));
    IF v_session IS NULL THEN
        RAISE EXCEPTION USING MESSAGE = 'no valid staff session',
            ERRCODE = 'insufficient_privilege';
    END IF;
{record_context}
    UPDATE public.staff_sessions s SET last_seen_at = pg_catalog.now() WHERE s.id = v_session;
    RETURN QUERY SELECT v_user, v_role, v_step_up, v_csrf;
END;
$$
""".replace("{record_context}", _RECORD_CONTEXT)

SEED_BEGIN_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_seed_begin() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;
    v_user uuid := NULL;
    v_role text := 'seed';
    v_step_up boolean := true;
    v_session uuid := NULL;
BEGIN
    IF public.unibridge_is_deployed() THEN
        RAISE EXCEPTION USING MESSAGE = 'demo seeding is not allowed in a deployed database',
            ERRCODE = 'insufficient_privilege';
    END IF;
{record_context}
END;
$$
""".replace("{record_context}", _RECORD_CONTEXT)

# Development and tests only, until stage C issues real sessions after passkey sign-in: opens a
# short session (step-up fresh) for an existing active staff grant. Refused on a deployed
# database, whatever the application's configuration says.
DEV_SESSION_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_staff_dev_session(p_user uuid, p_token_hash text)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF public.unibridge_is_deployed() THEN
        RAISE EXCEPTION USING MESSAGE = 'development staff sessions are refused when deployed',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.staff_grants g
                   WHERE g.user_id = p_user AND g.revoked_at IS NULL) THEN
        RAISE EXCEPTION USING MESSAGE = 'not a staff member', ERRCODE = 'insufficient_privilege';
    END IF;
    INSERT INTO public.staff_sessions (id, user_id, token_hash, expires_at, step_up_at)
    VALUES (pg_catalog.gen_random_uuid(), p_user, p_token_hash,
            pg_catalog.now() + interval '1 hour', pg_catalog.now());
END;
$$
"""

# Role changes: the only way a runtime role changes users.role. Requires an administrator
# context with a fresh step-up; keeps staff_grants (authority) and users.role (display) in step.
SET_STAFF_ROLE_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_set_staff_role(p_user uuid, p_role text)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_actor uuid;
BEGIN
    SELECT a.user_id INTO v_actor FROM public.unibridge_staff_actor() a
    WHERE a.role = 'admin' AND a.step_up;
    IF v_actor IS NULL THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only an administrator with a fresh step-up can change staff roles',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF p_role NOT IN ('user', 'moderator', 'admin') THEN
        RAISE EXCEPTION USING MESSAGE = 'unknown role', ERRCODE = 'check_violation';
    END IF;
    PERFORM public.unibridge_apply_staff_role(p_user, p_role, v_actor);
END;
$$
"""

# Shared by the admin path above and the migration identity's bootstrap (create_admin).
APPLY_STAFF_ROLE_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_apply_staff_role(
    p_user uuid, p_role text, p_actor uuid
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_previous text;
BEGIN
    SELECT g.role INTO v_previous FROM public.staff_grants g
    WHERE g.user_id = p_user AND g.revoked_at IS NULL FOR UPDATE;
    IF p_role = 'user' THEN
        UPDATE public.staff_grants g SET revoked_at = pg_catalog.now()
        WHERE g.user_id = p_user AND g.revoked_at IS NULL;
        UPDATE public.staff_sessions s SET revoked_at = pg_catalog.now()
        WHERE s.user_id = p_user AND s.revoked_at IS NULL;
    ELSE
        INSERT INTO public.staff_grants (user_id, role, granted_by_id)
        VALUES (p_user, p_role, p_actor)
        ON CONFLICT (user_id) DO UPDATE SET role = EXCLUDED.role, revoked_at = NULL,
            granted_at = pg_catalog.now(), granted_by_id = EXCLUDED.granted_by_id;
    END IF;
    UPDATE public.users u SET role = p_role WHERE u.id = p_user;
    IF v_previous IS DISTINCT FROM NULLIF(p_role, 'user') THEN
        INSERT INTO public.staff_grant_events (id, user_id, event, role, actor_id)
        VALUES (pg_catalog.gen_random_uuid(), p_user,
                CASE WHEN p_role = 'user' THEN 'revoked'
                     WHEN v_previous IS NULL THEN 'granted' ELSE 'changed' END,
                NULLIF(p_role, 'user'), p_actor);
    END IF;
END;
$$
"""

# Demo seeding and test fixtures: staff accounts on a database marked not deployed only.
SEED_STAFF_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_seed_staff_role(p_user uuid, p_role text)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF public.unibridge_is_deployed() THEN
        RAISE EXCEPTION USING MESSAGE = 'demo staff accounts are refused when deployed',
            ERRCODE = 'insufficient_privilege';
    END IF;
    PERFORM public.unibridge_apply_staff_role(p_user, p_role, NULL);
END;
$$
"""

# Replaces the forgeable unibridge.actor_role setting (0011). Invoker: current_user is the
# connection's role; the context can only have been created by unibridge_staff_begin.
ACTOR_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_actor_may_decide_trust() RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.unibridge_staff_actor() a
        WHERE (a.role = 'admin' AND a.step_up
               AND pg_catalog.pg_has_role(current_user, 'unibridge_staff', 'USAGE'))
           OR (a.role = 'seed' AND NOT public.unibridge_is_deployed())
    );
$$
"""

# Audit-actor binding. TG_ARGV: actor column, role column ('' if none), mode:
#   any         - the public role may write (never a staff role label); staff writes name the
#                 authenticated actor;
#   staff_actor - as above, and the public role may only write a NULL actor;
#   moderator   - staff only, any staff context;
#   admin       - staff only, administrator context.
BIND_ACTOR_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_bind_actor() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_row jsonb := pg_catalog.to_jsonb(NEW);
    v_actor text := v_row ->> TG_ARGV[0];
    v_role text := CASE WHEN TG_ARGV[1] <> '' THEN v_row ->> TG_ARGV[1] END;
    v_mode text := TG_ARGV[2];
    v_ctx_user uuid;
    v_ctx_role text;
BEGIN
    IF TG_OP = 'UPDATE' AND v_actor IS NOT DISTINCT FROM (pg_catalog.to_jsonb(OLD) ->> TG_ARGV[0])
            THEN
        RETURN NEW;
    END IF;
    IF current_user = 'unibridge_staff' THEN
        SELECT a.user_id, a.role INTO v_ctx_user, v_ctx_role
        FROM public.unibridge_staff_actor() a WHERE a.role IN ('moderator', 'admin');
        IF v_ctx_role IS NULL THEN
            RAISE EXCEPTION USING
                MESSAGE = TG_TABLE_NAME || ': a staff write needs an authenticated staff actor',
                ERRCODE = 'insufficient_privilege';
        END IF;
        IF v_mode = 'admin' AND v_ctx_role <> 'admin' THEN
            RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ': administrators only',
                ERRCODE = 'insufficient_privilege';
        END IF;
        IF v_actor IS NOT NULL AND v_actor <> v_ctx_user::text THEN
            RAISE EXCEPTION USING
                MESSAGE = TG_TABLE_NAME || ': the recorded actor must be the authenticated '
                    || 'staff member',
                ERRCODE = 'insufficient_privilege';
        END IF;
        IF v_role IN ('moderator', 'admin') AND v_role <> v_ctx_role THEN
            RAISE EXCEPTION USING
                MESSAGE = TG_TABLE_NAME || ': the recorded role must be the actor''s staff role',
                ERRCODE = 'insufficient_privilege';
        END IF;
    ELSIF current_user IN ('unibridge_app', 'unibridge_maintenance') THEN
        IF v_mode IN ('moderator', 'admin') THEN
            RAISE EXCEPTION USING MESSAGE = 'only staff write ' || TG_TABLE_NAME,
                ERRCODE = 'insufficient_privilege';
        END IF;
        IF v_mode = 'staff_actor' AND v_actor IS NOT NULL THEN
            RAISE EXCEPTION USING
                MESSAGE = TG_TABLE_NAME || ': only staff record a deciding actor',
                ERRCODE = 'insufficient_privilege';
        END IF;
        IF v_role IN ('moderator', 'admin') THEN
            RAISE EXCEPTION USING
                MESSAGE = TG_TABLE_NAME || ': the public service can''t record a staff actor',
                ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    RETURN NEW;
END;
$$
"""

# Accounts: runtime roles never create staff accounts or change roles (only
# unibridge_apply_staff_role, as the owner, does). The public role may only lift a timed
# restriction that has elapsed; staff status changes need an authenticated staff actor.
USER_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_user_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.role <> 'user' THEN
            RAISE EXCEPTION USING MESSAGE = 'new accounts are never staff',
                ERRCODE = 'insufficient_privilege';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.role IS DISTINCT FROM OLD.role THEN
        RAISE EXCEPTION USING MESSAGE = 'roles change only through unibridge_set_staff_role',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status OR NEW.status_until IS DISTINCT FROM OLD.status_until
            THEN
        IF current_user = 'unibridge_staff' THEN
            IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a
                           WHERE a.role IN ('moderator', 'admin')) THEN
                RAISE EXCEPTION USING
                    MESSAGE = 'account status changes need an authenticated staff actor',
                    ERRCODE = 'insufficient_privilege';
            END IF;
            IF EXISTS (SELECT 1 FROM public.staff_grants g
                       WHERE g.user_id = NEW.id AND g.revoked_at IS NULL)
                    AND NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a
                                    WHERE a.role = 'admin' AND a.step_up) THEN
                RAISE EXCEPTION USING
                    MESSAGE = 'only an administrator with a fresh step-up can restrict a staff '
                        || 'account',
                    ERRCODE = 'insufficient_privilege';
            END IF;
        ELSIF NOT (NEW.status = 'active' AND OLD.status <> 'active'
                   AND OLD.status_until IS NOT NULL AND OLD.status_until <= pg_catalog.now()
                   AND (NEW.status_until IS NULL
                        OR NEW.status_until IS NOT DISTINCT FROM OLD.status_until)) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'the public service only lifts a restriction that has ended',
                ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    RETURN NEW;
END;
$$
"""

# The membership's verification state is a cache of its current verification record; it can't
# claim more than the record (which only administrators, or the code flow, make trusted).
# Deferred: checked at commit, after the record and the membership are both written.
MEMBERSHIP_TRUST_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_membership_trust_check() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_state text;
    v_current uuid;
BEGIN
    -- Constrains the runtime roles; the owner (migrations, reviewed maintenance) is trusted.
    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN
        RETURN NULL;
    END IF;
    -- The row as it is at commit, not as this (possibly earlier) statement left it.
    SELECT m.verification_state::text, m.current_verification_id INTO v_state, v_current
    FROM public.university_memberships m WHERE m.id = NEW.id;
    IF v_state IS NULL THEN
        RETURN NULL;
    END IF;
    -- Stage D1: what the membership claims (domain, address, scope) is the record's too.
    IF NOT EXISTS (
        SELECT 1 FROM public.membership_verifications v
        JOIN public.university_memberships m ON m.id = NEW.id
        WHERE v.id = v_current AND v.membership_id = NEW.id AND v.state::text = v_state
          AND (v_state <> 'trusted'
               OR (m.verified_email_hash IS NOT DISTINCT FROM v.email_hash
                   AND m.verified_domain IS NOT DISTINCT FROM v.domain
                   AND m.verification_scope::text IS NOT DISTINCT FROM v.scope::text))
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'a membership''s verification state must match its current verification '
                || 'record',
            ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NULL;
END;
$$
"""

# A member's code-flow verification is public (the code is checked by the application), but it
# can only ever be for an approved domain with an approved link to that institution, while
# verification isn't paused: the same rules the application applies, enforced here too.
CODE_FLOW_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_code_flow_check() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.state <> 'trusted' OR NEW.source <> 'code_flow' THEN
        RETURN NEW;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.email_domains d
        JOIN public.email_domain_institutions a ON a.domain_id = d.id
        WHERE d.id = NEW.email_domain_id AND a.university_id = NEW.university_id
          AND d.status = 'approved' AND a.status = 'approved'
          AND NOT (d.source = 'demo_seed' AND public.unibridge_is_deployed())
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'a code-flow verification needs an approved domain and link',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF coalesce((SELECT e.paused FROM public.verification_control_events e
                 ORDER BY e.created_at DESC, e.id DESC LIMIT 1), false) THEN
        RAISE EXCEPTION USING MESSAGE = 'verification is paused',
            ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END;
$$
"""

BIND_ACTOR_TARGETS: tuple[tuple[str, str, str, str], ...] = (
    # (table, actor column, role column, mode)
    ("audit_logs", "actor_id", "actor_role", "any"),
    ("email_domain_events", "actor_id", "actor_role", "any"),
    ("verification_control_events", "actor_id", "actor_role", "admin"),
    ("moderation_actions", "moderator_id", "moderator_role", "moderator"),
    ("report_notes", "author_id", "author_role", "moderator"),
    ("domain_requests", "decided_by_id", "", "staff_actor"),
    ("membership_verifications", "state_changed_by_id", "", "staff_actor"),
    ("email_domain_institutions", "approved_by_id", "", "staff_actor"),
)


def bind_actor_trigger(table: str, actor: str, role: str, mode: str) -> str:
    return (
        f"CREATE TRIGGER {table}_bind_actor BEFORE INSERT OR UPDATE OF {actor} ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION unibridge_bind_actor('{actor}', '{role}', '{mode}')"
    )


# --- Stage C: passkey ceremonies, attested by the staff service ------------------------------
# The database can't verify a WebAuthn signature itself. The staff service verifies it (py_webauthn)
# and then attests the result with HMAC-SHA-256 under a key the database holds in an owner-only
# table: a stolen staff (or public) database credential can't produce that attestation, so it can't
# open a session, record a step-up or enroll a passkey. Challenges are generated here, single use
# and short-lived; sign counts must move forward.

MAC_OK_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_staff_mac_ok(
    p_version text, p_message text, p_mac text
) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.staff_attestation_keys k
        WHERE k.version = p_version AND k.retired_at IS NULL
          AND pg_catalog.encode(
                public.hmac(pg_catalog.convert_to(p_message, 'UTF8'), k.key, 'sha256'), 'hex'
              ) = p_mac
    );
$$
"""

CHALLENGE_OPEN_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_staff_challenge_open(
    p_purpose text, p_user uuid, p_secret_hash text
) RETURNS TABLE (challenge_id uuid, challenge bytea, for_user uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_user uuid;
    v_session uuid;
    v_enrollment uuid;
    v_id uuid := pg_catalog.gen_random_uuid();
    v_challenge bytea := public.gen_random_bytes(32);
BEGIN
    DELETE FROM public.staff_challenges c WHERE c.expires_at < pg_catalog.now() - interval '1 day';
    IF p_purpose = 'sign_in' THEN
        SELECT u.id INTO v_user FROM public.users u
        JOIN public.staff_grants g ON g.user_id = u.id AND g.revoked_at IS NULL
        WHERE u.id = p_user AND u.status = 'active';
    ELSIF p_purpose = 'step_up' THEN
        SELECT s.user_id, s.id INTO v_user, v_session FROM public.staff_sessions s
        JOIN public.staff_grants g ON g.user_id = s.user_id AND g.revoked_at IS NULL
        WHERE s.token_hash = p_secret_hash AND s.revoked_at IS NULL
          AND s.expires_at > pg_catalog.now();
    ELSIF p_purpose = 'enroll' THEN
        SELECT e.user_id, e.id INTO v_user, v_enrollment FROM public.staff_enrollments e
        JOIN public.staff_grants g ON g.user_id = e.user_id AND g.revoked_at IS NULL
        WHERE e.token_hash = p_secret_hash AND e.used_at IS NULL
          AND e.expires_at > pg_catalog.now();
    ELSE
        RAISE EXCEPTION USING MESSAGE = 'unknown challenge purpose', ERRCODE = 'check_violation';
    END IF;
    IF v_user IS NULL THEN
        RAISE EXCEPTION USING MESSAGE = 'no staff challenge for this request',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF (SELECT count(*) FROM public.staff_challenges c
        WHERE c.user_id = v_user AND c.used_at IS NULL AND c.expires_at > pg_catalog.now()) >= 20
            THEN
        RAISE EXCEPTION USING MESSAGE = 'too many open staff challenges',
            ERRCODE = 'insufficient_privilege';
    END IF;
    INSERT INTO public.staff_challenges
        (id, purpose, user_id, session_id, enrollment_id, challenge, expires_at)
    VALUES (v_id, p_purpose, v_user, v_session, v_enrollment, v_challenge,
            pg_catalog.now() + interval '5 minutes');
    RETURN QUERY SELECT v_id, v_challenge, v_user;
END;
$$
"""

_CONSUME_CHALLENGE = """
    SELECT c.user_id, c.session_id, c.enrollment_id, c.used_at, c.expires_at
      INTO v_user, v_challenge_session, v_challenge_enrollment, v_used, v_expires
      FROM public.staff_challenges c
     WHERE c.id = p_challenge AND c.purpose = '{purpose}'
       FOR UPDATE;
    IF v_user IS NULL OR v_used IS NOT NULL OR v_expires <= pg_catalog.now() THEN
        RAISE EXCEPTION USING MESSAGE = 'staff challenge expired, used or unknown',
            ERRCODE = 'insufficient_privilege';
    END IF;
    UPDATE public.staff_challenges c SET used_at = pg_catalog.now() WHERE c.id = p_challenge;
"""

_CHECK_PASSKEY = """
    SELECT c.id, c.user_id, c.sign_count INTO v_credential, v_owner, v_stored_count
      FROM public.staff_credentials c
     WHERE c.credential_id = p_credential AND c.revoked_at IS NULL
       FOR UPDATE;
    IF v_credential IS NULL OR v_owner <> v_user THEN
        RAISE EXCEPTION USING MESSAGE = 'unknown or revoked passkey',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF (v_stored_count > 0 OR p_sign_count > 0) AND p_sign_count <= v_stored_count THEN
        RAISE EXCEPTION USING MESSAGE = 'passkey signature counter went backwards',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.users u
                   JOIN public.staff_grants g ON g.user_id = u.id AND g.revoked_at IS NULL
                   WHERE u.id = v_user AND u.status = 'active') THEN
        RAISE EXCEPTION USING MESSAGE = 'not an active staff member',
            ERRCODE = 'insufficient_privilege';
    END IF;
    UPDATE public.staff_credentials c
       SET sign_count = p_sign_count, last_used_at = pg_catalog.now()
     WHERE c.id = v_credential;
"""

_CEREMONY_DECLARE = """
DECLARE
    v_user uuid;
    v_challenge_session uuid;
    v_challenge_enrollment uuid;
    v_used timestamptz;
    v_expires timestamptz;
    v_credential uuid;
    v_owner uuid;
    v_stored_count bigint;
    v_session uuid;
"""


def _sql(*parts: str) -> str:
    """Join constant SQL fragments (no request data is ever interpolated)."""
    return "".join(parts)


def _attested(purpose: str, message: str) -> str:
    return (
        "    IF NOT public.unibridge_staff_mac_ok(p_key_version, pg_catalog.concat_ws('|', '"
        + purpose
        + "', "
        + message
        + "), p_mac) THEN\n"
        "        RAISE EXCEPTION USING MESSAGE = 'staff authentication is not attested',\n"
        "            ERRCODE = 'insufficient_privilege';\n"
        "    END IF;\n"
    )


SIGN_IN_FUNCTION = _sql(
    """
CREATE OR REPLACE FUNCTION public.unibridge_staff_sign_in(
    p_challenge uuid, p_credential bytea, p_sign_count bigint, p_token_hash text,
    p_csrf_hash text, p_key_version text, p_mac text
) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$""",
    _CEREMONY_DECLARE,
    "BEGIN\n",
    _attested(
        "sign_in",
        "p_challenge::text, pg_catalog.encode(p_credential, 'hex'), p_sign_count::text, "
        "p_token_hash, p_csrf_hash",
    ),
    _CONSUME_CHALLENGE.replace("{purpose}", "sign_in"),
    _CHECK_PASSKEY,
    """    v_session := pg_catalog.gen_random_uuid();
    INSERT INTO public.staff_sessions
        (id, user_id, token_hash, csrf_hash, credential_id, expires_at, step_up_at)
    VALUES (v_session, v_user, p_token_hash, p_csrf_hash, v_credential,
            pg_catalog.now() + interval '8 hours', pg_catalog.now());
    INSERT INTO public.staff_auth_events (id, user_id, event, credential_id, session_id)
    VALUES (pg_catalog.gen_random_uuid(), v_user, 'signed_in', v_credential, v_session);
    RETURN v_session;
END;
$$
""",
)

STEP_UP_FUNCTION = _sql(
    """
CREATE OR REPLACE FUNCTION public.unibridge_staff_step_up(
    p_challenge uuid, p_credential bytea, p_sign_count bigint, p_token_hash text,
    p_key_version text, p_mac text
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$""",
    _CEREMONY_DECLARE,
    "BEGIN\n",
    _attested(
        "step_up",
        "p_challenge::text, pg_catalog.encode(p_credential, 'hex'), p_sign_count::text, "
        "p_token_hash",
    ),
    _CONSUME_CHALLENGE.replace("{purpose}", "step_up"),
    """    SELECT s.id INTO v_session FROM public.staff_sessions s
     WHERE s.token_hash = p_token_hash AND s.revoked_at IS NULL
       AND s.expires_at > pg_catalog.now() AND s.user_id = v_user
       FOR UPDATE;
    IF v_session IS NULL OR v_session IS DISTINCT FROM v_challenge_session THEN
        RAISE EXCEPTION USING MESSAGE = 'the step-up challenge belongs to another session',
            ERRCODE = 'insufficient_privilege';
    END IF;
""",
    _CHECK_PASSKEY,
    """    UPDATE public.staff_sessions s SET step_up_at = pg_catalog.now() WHERE s.id = v_session;
    INSERT INTO public.staff_auth_events (id, user_id, event, credential_id, session_id)
    VALUES (pg_catalog.gen_random_uuid(), v_user, 'stepped_up', v_credential, v_session);
END;
$$
""",
)

CREDENTIAL_ADD_FUNCTION = _sql(
    """
CREATE OR REPLACE FUNCTION public.unibridge_staff_credential_add(
    p_enrollment_hash text, p_challenge uuid, p_credential bytea, p_public_key bytea,
    p_sign_count bigint, p_transports text, p_label text, p_key_version text, p_mac text
) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$""",
    _CEREMONY_DECLARE,
    "    v_enrollment uuid;\nBEGIN\n",
    _attested(
        "enroll",
        "p_challenge::text, pg_catalog.encode(p_credential, 'hex'), p_sign_count::text, "
        "p_enrollment_hash, pg_catalog.encode(pg_catalog.sha256(p_public_key), 'hex')",
    ),
    _CONSUME_CHALLENGE.replace("{purpose}", "enroll"),
    """    SELECT e.id INTO v_enrollment FROM public.staff_enrollments e
     WHERE e.token_hash = p_enrollment_hash AND e.used_at IS NULL
       AND e.expires_at > pg_catalog.now() AND e.user_id = v_user
       FOR UPDATE;
    IF v_enrollment IS NULL OR v_enrollment IS DISTINCT FROM v_challenge_enrollment THEN
        RAISE EXCEPTION USING MESSAGE = 'the enrollment is expired, used or unknown',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.staff_grants g
                   WHERE g.user_id = v_user AND g.revoked_at IS NULL) THEN
        RAISE EXCEPTION USING MESSAGE = 'not an active staff member',
            ERRCODE = 'insufficient_privilege';
    END IF;
    UPDATE public.staff_enrollments e SET used_at = pg_catalog.now() WHERE e.id = v_enrollment;
    v_credential := pg_catalog.gen_random_uuid();
    INSERT INTO public.staff_credentials
        (id, user_id, credential_id, public_key, sign_count, transports, label)
    VALUES (v_credential, v_user, p_credential, p_public_key, p_sign_count,
            left(p_transports, 200), left(p_label, 80));
    INSERT INTO public.staff_auth_events (id, user_id, event, credential_id)
    VALUES (pg_catalog.gen_random_uuid(), v_user, 'enrolled', v_credential);
    RETURN v_credential;
END;
$$
""",
)

CREDENTIAL_REVOKE_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_staff_credential_revoke(p_credential uuid)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_actor uuid;
    v_actor_role text;
    v_owner uuid;
BEGIN
    SELECT a.user_id, a.role INTO v_actor, v_actor_role FROM public.unibridge_staff_actor() a
    WHERE a.step_up AND a.role IN ('moderator', 'admin');
    SELECT c.user_id INTO v_owner FROM public.staff_credentials c WHERE c.id = p_credential;
    IF v_owner IS NULL OR v_actor IS NULL
            OR NOT (v_actor_role = 'admin' OR v_actor = v_owner) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only the owner or an administrator, with a fresh step-up, revokes a passkey',
            ERRCODE = 'insufficient_privilege';
    END IF;
    UPDATE public.staff_credentials c SET revoked_at = pg_catalog.now()
     WHERE c.id = p_credential AND c.revoked_at IS NULL;
    UPDATE public.staff_sessions s SET revoked_at = pg_catalog.now()
     WHERE s.credential_id = p_credential AND s.revoked_at IS NULL;
    INSERT INTO public.staff_auth_events (id, user_id, event, credential_id, actor_id)
    VALUES (pg_catalog.gen_random_uuid(), v_owner, 'passkey_revoked', p_credential, v_actor);
END;
$$
"""

SESSION_CLOSE_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_staff_session_close(p_token_hash text)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_user uuid;
    v_session uuid;
BEGIN
    UPDATE public.staff_sessions s SET revoked_at = pg_catalog.now()
     WHERE s.token_hash = p_token_hash AND s.revoked_at IS NULL
    RETURNING s.user_id, s.id INTO v_user, v_session;
    IF v_session IS NOT NULL THEN
        INSERT INTO public.staff_auth_events (id, user_id, event, session_id)
        VALUES (pg_catalog.gen_random_uuid(), v_user, 'signed_out', v_session);
    END IF;
END;
$$
"""

# Institution records: members may only suggest (unpublished, inactive, user-submitted);
# publication, activation, holds and deletion need an administrator with a fresh step-up.
UNIVERSITY_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_university_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_sample jsonb;
BEGIN
    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_maintenance') THEN
        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END IF;
    IF current_user <> 'unibridge_staff' THEN
        IF TG_OP <> 'INSERT' THEN
            RAISE EXCEPTION USING MESSAGE = 'only staff change institution records',
                ERRCODE = 'insufficient_privilege';
        END IF;
        IF NEW.data_source <> 'user_submitted' OR NEW.is_active
                OR NEW.publication_status = 'published' THEN
            RAISE EXCEPTION USING
                MESSAGE = 'members only suggest unpublished institutions',
                ERRCODE = 'insufficient_privilege';
        END IF;
        RETURN NEW;
    END IF;
    -- Stage D3: the staff credential alone changes nothing; an administrator's session does.
    IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a WHERE a.role = 'admin') THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only an administrator changes institution records',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF (TG_OP = 'DELETE')
            OR (TG_OP = 'INSERT' AND (NEW.is_active OR NEW.publication_status = 'published'
                OR NEW.publication_hold_reason IS NOT NULL))
            OR (TG_OP = 'UPDATE' AND (NEW.is_active IS DISTINCT FROM OLD.is_active
                OR NEW.publication_status IS DISTINCT FROM OLD.publication_status
                OR NEW.publication_hold_reason IS DISTINCT FROM OLD.publication_hold_reason)) THEN
        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a
                       WHERE a.role = 'admin' AND a.step_up) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'only an administrator with a fresh step-up publishes, withdraws, '
                    || 'holds or removes an institution',
                ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    -- D5 review: an imported record's source counts as validated only once every institution in
    -- its import's validation sample has a reviewer decision and every one decided as held is
    -- still held; and an institution whose latest decision is "hold" is never published.
    IF TG_OP = 'UPDATE' AND NEW.data_source = 'official' AND NEW.import_run_id IS NOT NULL
            AND NEW.source_validated_at IS NOT NULL
            AND NEW.source_validated_at IS DISTINCT FROM OLD.source_validated_at THEN
        SELECT r.counts -> 'validation_sample' INTO v_sample
          FROM public.directory_import_runs r WHERE r.id = NEW.import_run_id;
        IF v_sample IS NULL OR pg_catalog.jsonb_typeof(v_sample) <> 'array'
                OR pg_catalog.jsonb_array_length(v_sample) = 0
                OR EXISTS (
                    SELECT 1 FROM pg_catalog.jsonb_array_elements(v_sample) s
                    WHERE NOT EXISTS (
                        SELECT 1 FROM public.directory_review_decisions d
                        WHERE d.run_id = NEW.import_run_id
                          AND d.unitid = (s ->> 'unitid')::integer))
                OR EXISTS (
                    SELECT 1 FROM public.directory_review_decisions d
                    JOIN public.universities u ON u.ipeds_unitid = d.unitid
                    WHERE d.run_id = NEW.import_run_id AND d.decision = 'hold'
                      AND u.publication_hold_reason IS NULL) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'an import is validated only after every sampled institution has a '
                    || 'reviewer decision and every held one is still held',
                ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    IF TG_OP <> 'DELETE' AND NEW.publication_status = 'published' AND NEW.ipeds_unitid IS NOT NULL
            AND (TG_OP = 'INSERT' OR OLD.publication_status <> 'published')
            AND (SELECT d.decision FROM public.directory_review_decisions d
                 JOIN public.directory_import_runs r ON r.id = d.run_id
                 WHERE d.unitid = NEW.ipeds_unitid AND r.source = 'ipeds_hd'
                 ORDER BY d.decided_at DESC LIMIT 1) = 'hold' THEN
        RAISE EXCEPTION USING
            MESSAGE = 'a reviewer decided to hold this institution; record a new decision first',
            ERRCODE = 'insufficient_privilege';
    END IF;
    -- A hold names who placed it (the authenticated administrator) and when; nobody edits that.
    IF TG_OP <> 'DELETE' THEN
        IF NEW.publication_hold_reason IS NULL THEN
            NEW.publication_hold_by_id := NULL;
            NEW.publication_hold_at := NULL;
        ELSIF TG_OP = 'INSERT'
                OR NEW.publication_hold_reason IS DISTINCT FROM OLD.publication_hold_reason THEN
            NEW.publication_hold_by_id := (SELECT a.user_id FROM public.unibridge_staff_actor() a);
            NEW.publication_hold_at := pg_catalog.now();
        ELSE
            NEW.publication_hold_by_id := OLD.publication_hold_by_id;
            NEW.publication_hold_at := OLD.publication_hold_at;
        END IF;
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END;
$$
"""

# Stage D3: groups, majors and imports are authoritative directory data: written only by the
# staff service in an administrator's session (removing them needs a fresh step-up too).
DIRECTORY_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_directory_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',
                            'unibridge_maintenance') THEN
        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END IF;
    IF current_user <> 'unibridge_staff'
            OR NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a
                           WHERE a.role = 'admin') THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only an administrator changes the institution directory',
            ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END;
$$
"""
# D5: reviewer decisions and background import jobs. Only an administrator's staff session writes
# them; the database stamps who (a decision's reviewer on every write, a job's requester once),
# keeps them (no deletes), and freezes what a decision is about and a finished job.
DIRECTORY_REVIEW_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_directory_review_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_actor uuid;
BEGIN
    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',
                            'unibridge_maintenance') THEN
        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END IF;
    SELECT a.user_id INTO v_actor FROM public.unibridge_staff_actor() a WHERE a.role = 'admin';
    IF current_user <> 'unibridge_staff' OR v_actor IS NULL THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only an administrator reviews the institution directory',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ' rows are kept',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF TG_TABLE_NAME = 'directory_review_decisions' THEN
        IF TG_OP = 'UPDATE' AND (NEW.run_id, NEW.unitid, NEW.source_release)
                IS DISTINCT FROM (OLD.run_id, OLD.unitid, OLD.source_release) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'a review decision stays about its institution and release',
                ERRCODE = 'insufficient_privilege';
        END IF;
        NEW.reviewer_id := v_actor;
        NEW.decided_at := pg_catalog.now();
    ELSIF TG_OP = 'INSERT' THEN
        NEW.requested_by_id := v_actor;
    ELSE
        IF OLD.status <> 'running' OR NEW.kind IS DISTINCT FROM OLD.kind
                OR NEW.run_id IS DISTINCT FROM OLD.run_id
                OR NEW.requested_by_id IS DISTINCT FROM OLD.requested_by_id
                OR NEW.started_at IS DISTINCT FROM OLD.started_at THEN
            RAISE EXCEPTION USING
                MESSAGE = 'a finished import job, and who requested it, don''t change',
                ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    RETURN NEW;
END;
$$
"""
DIRECTORY_REVIEW_TABLES = ("directory_review_decisions", "directory_import_jobs")
D5_FUNCTIONS: tuple[str, ...] = (DIRECTORY_REVIEW_GUARD_FUNCTION,)
D5_TRIGGERS: tuple[str, ...] = tuple(
    f"CREATE TRIGGER {table}_guard BEFORE INSERT OR UPDATE OR DELETE ON {table} "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_directory_review_guard()"
    for table in DIRECTORY_REVIEW_TABLES
)

# Academic programs (IPEDS Completions). Only an administrator's staff session writes them; they
# arrive as drafts; publishing or withdrawing needs a fresh step-up; a reviewed row keeps its
# official values; and (statement check) a draft is published only when every institution in its
# import's validation sample has a reviewer decision and none of its own institution says "hold".
PROGRAM_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_program_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',
                            'unibridge_maintenance') THEN
        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END IF;
    IF current_user <> 'unibridge_staff'
            OR NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a
                           WHERE a.role = 'admin') THEN
        RAISE EXCEPTION USING
            MESSAGE = 'only an administrator changes academic programs',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.publication_status <> 'draft' THEN
            RAISE EXCEPTION USING MESSAGE = 'imported programs arrive as drafts',
                ERRCODE = 'insufficient_privilege';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' THEN
        IF OLD.publication_status <> 'draft' THEN
            RAISE EXCEPTION USING MESSAGE = 'only unpublished program drafts are removed',
                ERRCODE = 'insufficient_privilege';
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.publication_status <> 'draft'
            AND (NEW.university_id, NEW.cip_code, NEW.cip_title, NEW.award_level,
                 NEW.first_major_completions, NEW.second_major_completions, NEW.source_release,
                 NEW.award_year, NEW.import_run_id)
            IS DISTINCT FROM
                (OLD.university_id, OLD.cip_code, OLD.cip_title, OLD.award_level,
                 OLD.first_major_completions, OLD.second_major_completions, OLD.source_release,
                 OLD.award_year, OLD.import_run_id) THEN
        RAISE EXCEPTION USING MESSAGE = 'a reviewed program keeps its official values',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.publication_status IS DISTINCT FROM OLD.publication_status THEN
        IF NEW.publication_status = 'draft' THEN
            RAISE EXCEPTION USING MESSAGE = 'a reviewed program never returns to draft',
                ERRCODE = 'insufficient_privilege';
        END IF;
        IF NOT EXISTS (SELECT 1 FROM public.unibridge_staff_actor() a
                       WHERE a.role = 'admin' AND a.step_up) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'only an administrator with a fresh step-up publishes or withdraws '
                    || 'academic programs',
                ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    RETURN NEW;
END;
$$
"""
PROGRAM_PUBLICATION_CHECK_FUNCTION = """
CREATE OR REPLACE FUNCTION public.unibridge_program_publication_check() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF current_user NOT IN ('unibridge_app', 'unibridge_staff', 'unibridge_mailer',
                            'unibridge_maintenance') THEN
        RETURN NULL;
    END IF;
    IF EXISTS (
        SELECT 1
        FROM (SELECT DISTINCT n.import_run_id FROM new_rows n JOIN old_rows o ON o.id = n.id
              WHERE n.publication_status = 'published'
                AND o.publication_status = 'draft') p
        JOIN public.directory_import_runs r ON r.id = p.import_run_id
        WHERE r.source <> 'ipeds_completions' OR r.status <> 'applied'
           OR pg_catalog.jsonb_typeof(r.counts -> 'validation_sample') IS DISTINCT FROM 'array'
           OR pg_catalog.jsonb_array_length(r.counts -> 'validation_sample') = 0
           OR EXISTS (
                SELECT 1 FROM pg_catalog.jsonb_array_elements(r.counts -> 'validation_sample') s
                WHERE NOT EXISTS (
                    SELECT 1 FROM public.directory_review_decisions d
                    WHERE d.run_id = r.id AND d.unitid = (s ->> 'unitid')::integer))) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'programs are published only after every sampled institution has a '
                || 'reviewer decision',
            ERRCODE = 'insufficient_privilege';
    END IF;
    IF EXISTS (
        SELECT 1 FROM new_rows n JOIN old_rows o ON o.id = n.id
        JOIN public.universities u ON u.id = n.university_id
        JOIN public.directory_review_decisions d
          ON d.run_id = n.import_run_id AND d.unitid = u.ipeds_unitid
        WHERE n.publication_status = 'published' AND o.publication_status = 'draft'
          AND d.decision = 'hold') THEN
        RAISE EXCEPTION USING
            MESSAGE = 'a reviewer held this institution''s programs; record a new decision first',
            ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NULL;
END;
$$
"""
PROGRAM_FUNCTIONS: tuple[str, ...] = (PROGRAM_GUARD_FUNCTION, PROGRAM_PUBLICATION_CHECK_FUNCTION)
PROGRAM_TRIGGERS: tuple[str, ...] = (
    "CREATE TRIGGER university_programs_guard BEFORE INSERT OR UPDATE OR DELETE "
    "ON university_programs FOR EACH ROW EXECUTE FUNCTION unibridge_program_guard()",
    "CREATE TRIGGER university_programs_publication_check AFTER UPDATE ON university_programs "
    "REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows "
    "FOR EACH STATEMENT EXECUTE FUNCTION unibridge_program_publication_check()",
)

DIRECTORY_GUARDED_TABLES = (
    "institution_groups",
    "majors",
    "university_majors",
    "directory_import_runs",
    "directory_import_changes",
)
STAGE_D_FUNCTIONS: tuple[str, ...] = (DIRECTORY_GUARD_FUNCTION,)
STAGE_D_TRIGGERS: tuple[str, ...] = tuple(
    f"CREATE TRIGGER {table}_guard BEFORE INSERT OR UPDATE OR DELETE ON {table} "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_directory_guard()"
    for table in DIRECTORY_GUARDED_TABLES
)

STAGE_C_FUNCTIONS: tuple[str, ...] = (
    MAC_OK_FUNCTION,
    CHALLENGE_OPEN_FUNCTION,
    SIGN_IN_FUNCTION,
    STEP_UP_FUNCTION,
    CREDENTIAL_ADD_FUNCTION,
    CREDENTIAL_REVOKE_FUNCTION,
    SESSION_CLOSE_FUNCTION,
    UNIVERSITY_GUARD_FUNCTION,
)

STAGE_C_TRIGGERS: tuple[str, ...] = (
    "CREATE TRIGGER staff_auth_events_append_only BEFORE UPDATE OR DELETE "
    "ON staff_auth_events FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()",
    "CREATE TRIGGER universities_guard BEFORE INSERT OR UPDATE OR DELETE ON universities "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_university_guard()",
)


FUNCTIONS: tuple[str, ...] = (
    IS_DEPLOYED_FUNCTION,
    STAFF_ACTOR_FUNCTION,
    STAFF_BEGIN_FUNCTION,
    SEED_BEGIN_FUNCTION,
    DEV_SESSION_FUNCTION,
    APPLY_STAFF_ROLE_FUNCTION,
    SET_STAFF_ROLE_FUNCTION,
    SEED_STAFF_FUNCTION,
    BIND_ACTOR_FUNCTION,
    USER_GUARD_FUNCTION,
    MEMBERSHIP_TRUST_FUNCTION,
    CODE_FLOW_FUNCTION,
)

TRIGGERS: tuple[str, ...] = (
    "CREATE TRIGGER users_guard BEFORE INSERT OR UPDATE ON users "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_user_guard()",
    "CREATE CONSTRAINT TRIGGER university_memberships_trust_check "
    "AFTER INSERT OR UPDATE OF verification_state, current_verification_id, verified_email_hash, "
    "verified_domain, verification_scope "
    "ON university_memberships DEFERRABLE INITIALLY DEFERRED "
    "FOR EACH ROW EXECUTE FUNCTION unibridge_membership_trust_check()",
    "CREATE TRIGGER membership_verifications_code_flow BEFORE INSERT "
    "ON membership_verifications FOR EACH ROW EXECUTE FUNCTION unibridge_code_flow_check()",
    *(bind_actor_trigger(*target) for target in BIND_ACTOR_TARGETS),
    "CREATE TRIGGER staff_grant_events_append_only BEFORE UPDATE OR DELETE "
    "ON staff_grant_events FOR EACH ROW EXECUTE FUNCTION unibridge_reject_change()",
)

DEFINER_FUNCTIONS: tuple[str, ...] = (
    "unibridge_staff_actor()",
    "unibridge_staff_begin(text)",
    "unibridge_seed_begin()",
    "unibridge_staff_dev_session(uuid, text)",
    "unibridge_set_staff_role(uuid, text)",
    "unibridge_apply_staff_role(uuid, text, uuid)",
    "unibridge_seed_staff_role(uuid, text)",
    "unibridge_staff_mac_ok(text, text, text)",
    "unibridge_staff_challenge_open(text, uuid, text)",
    "unibridge_staff_sign_in(uuid, bytea, bigint, text, text, text, text)",
    "unibridge_staff_step_up(uuid, bytea, bigint, text, text, text)",
    "unibridge_staff_credential_add(text, uuid, bytea, bytea, bigint, text, text, text, text)",
    "unibridge_staff_credential_revoke(uuid)",
    "unibridge_staff_session_close(text)",
)


def _create_staff_rules(target: sa.MetaData, connection: sa.Connection, **_: object) -> None:
    """``create_all`` (test database): the functions need every table, so they come last."""
    for statement in (
        *FUNCTIONS,
        ACTOR_FUNCTION,
        *STAGE_C_FUNCTIONS,
        *STAGE_D_FUNCTIONS,
        *D5_FUNCTIONS,
        *PROGRAM_FUNCTIONS,
        *TRIGGERS,
        *STAGE_C_TRIGGERS,
        *STAGE_D_TRIGGERS,
        *D5_TRIGGERS,
        *PROGRAM_TRIGGERS,
    ):
        connection.exec_driver_sql(statement)


sa.event.listen(Base.metadata, "after_create", _create_staff_rules)
