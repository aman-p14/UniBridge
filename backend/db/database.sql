-- Per-database setup (security plan, stage A). Run once per database, after roles.sql, by the
-- database's owner or the cluster administrator, then run migrations as unibridge_migrator:
--
--     psql -v ON_ERROR_STOP=1 -d <database> -f backend/db/database.sql
--
-- Idempotent. Migration 0015 grants each runtime role exactly what it needs on each table.

-- Only the owner creates objects; nobody else gets CREATE on the schema.
ALTER SCHEMA public OWNER TO unibridge_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO unibridge_app, unibridge_staff, unibridge_mailer,
    unibridge_maintenance;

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
