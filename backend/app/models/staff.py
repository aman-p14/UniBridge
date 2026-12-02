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
functions the staff service calls. See ``docs/UNIBRIDGE_PRODUCTION_SECURITY_CI_PLAN.md``.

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
RETURNS TABLE (user_id uuid, role text, step_up boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_xact bigint := pg_catalog.pg_current_xact_id()::text::bigint;
    v_user uuid;
    v_role text;
    v_step_up boolean;
    v_session uuid;
BEGIN
    SELECT s.id, s.user_id, g.role,
           coalesce(s.step_up_at > pg_catalog.now() - interval '5 minutes', false)
      INTO v_session, v_user, v_role, v_step_up
      FROM public.staff_sessions s
      JOIN public.staff_grants g ON g.user_id = s.user_id AND g.revoked_at IS NULL
      JOIN public.users u ON u.id = s.user_id AND u.status = 'active'
     WHERE s.token_hash = p_token_hash
       AND s.revoked_at IS NULL
       AND s.expires_at > pg_catalog.now();
    IF v_session IS NULL THEN
        RAISE EXCEPTION USING MESSAGE = 'no valid staff session',
            ERRCODE = 'insufficient_privilege';
    END IF;
{record_context}
    UPDATE public.staff_sessions s SET last_seen_at = pg_catalog.now() WHERE s.id = v_session;
    RETURN QUERY SELECT v_user, v_role, v_step_up;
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
    IF NOT EXISTS (
        SELECT 1 FROM public.membership_verifications v
        WHERE v.id = v_current AND v.membership_id = NEW.id AND v.state::text = v_state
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
    "AFTER INSERT OR UPDATE OF verification_state, current_verification_id "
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
)


def _create_staff_rules(target: sa.MetaData, connection: sa.Connection, **_: object) -> None:
    """``create_all`` (test database): the functions need every table, so they come last."""
    for statement in (*FUNCTIONS, ACTOR_FUNCTION, *TRIGGERS):
        connection.exec_driver_sql(statement)


sa.event.listen(Base.metadata, "after_create", _create_staff_rules)
