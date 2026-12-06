-- Per-database setup (security plan, stage A). Run once per database, after roles.sql, by the
-- database's owner or the cluster administrator, then run migrations as unibridge_migrator:
--
--     psql -v ON_ERROR_STOP=1 -d <database> -f backend/db/database.sql
--
-- Idempotent. Migration 0015 grants each runtime role exactly what it needs on each table.

-- Only the owner creates objects; nobody else gets CREATE on the schema.
-- A managed administrator (CREATEROLE, not superuser) may hand a schema only to a role it can
-- SET ROLE to; on PostgreSQL 16+ administering a role doesn't include that. It takes SET-only
-- membership for this one statement and gives it up again.
DO $$
DECLARE
    v_granted boolean := false;
BEGIN
    IF NOT pg_catalog.pg_has_role(current_user, 'unibridge_owner', 'SET') THEN
        EXECUTE format('GRANT unibridge_owner TO %I WITH INHERIT FALSE, SET TRUE', current_user);
        v_granted := true;
    END IF;
    ALTER SCHEMA public OWNER TO unibridge_owner;
    -- Schema privileges are changed by their owner: run by anyone else, they silently do nothing.
    SET LOCAL ROLE unibridge_owner;
    REVOKE ALL ON SCHEMA public FROM PUBLIC;
    -- The migrator needs only to see the schema (to find alembic_version) before it switches
    -- to the owner; it never gets CREATE.
    GRANT USAGE ON SCHEMA public TO unibridge_migrator, unibridge_app, unibridge_staff,
        unibridge_mailer, unibridge_maintenance;
    RESET ROLE;
    IF v_granted THEN
        EXECUTE format('REVOKE unibridge_owner FROM %I', current_user);
    END IF;
END
$$;

-- Runtime roles may connect; PUBLIC may not.
DO $$
BEGIN
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO unibridge_migrator, unibridge_app, unibridge_staff, '
        'unibridge_mailer, unibridge_maintenance',
        current_database());
END
$$;

-- pg_trgm (fuzzy search) is created by the first migration as the owner; extensions need
-- CREATE on the database for that one step.
DO $$
BEGIN
    EXECUTE format('GRANT CREATE ON DATABASE %I TO unibridge_owner', current_database());
END
$$;
