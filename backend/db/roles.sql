-- UniBridge database roles (security plan, stage A). Run once per PostgreSQL cluster by the
-- cluster administrator (on managed PostgreSQL: the provider's admin user, which needs
-- CREATEROLE, not superuser; on PostgreSQL 16+ it then administers the roles it created):
--
--     psql -v ON_ERROR_STOP=1 -d postgres -f backend/db/roles.sql
--
-- Idempotent. Creates roles only; it sets no passwords (set them from the secret store with
-- \password <role> or ALTER ROLE ... PASSWORD, never in this file). Then, per database, run
-- backend/db/database.sql.
--
--   unibridge_owner        NOLOGIN. Owns the schema, tables, functions and triggers.
--   unibridge_migrator     LOGIN. Runs migrations by switching to unibridge_owner (SET ROLE).
--   unibridge_app          LOGIN. Public API and the worker's maintenance. Owns nothing.
--   unibridge_mailer       LOGIN. Email delivery (stage D): the only role that receives a
--                          verification code, and only for the address it was issued to.
--   unibridge_staff        LOGIN. Staff service. Owns nothing; staff-scoped privileges.
--   unibridge_maintenance  LOGIN. Reviewed manual purges of append-only audit history only.
--
-- No role here is a superuser or can create databases or roles, and the runtime roles are
-- members of nothing, so none of them can SET ROLE to another.

DO $$
DECLARE
    spec record;
BEGIN
    FOR spec IN SELECT * FROM (VALUES
        ('unibridge_owner', false),
        ('unibridge_migrator', true),
        ('unibridge_app', true),
        ('unibridge_staff', true),
        ('unibridge_mailer', true),
        ('unibridge_maintenance', true)
    ) AS r(name, can_login)
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = spec.name) THEN
            EXECUTE format(
                'CREATE ROLE %I %s NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS '
                'NOINHERIT',
                spec.name, CASE WHEN spec.can_login THEN 'LOGIN' ELSE 'NOLOGIN' END);
        ELSE
            -- A managed administrator isn't a superuser, and since PostgreSQL 16 only a superuser
            -- may name SUPERUSER, REPLICATION or BYPASSRLS in ALTER ROLE, even to remove them.
            -- An existing role holding any of them is refused, never silently kept.
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_roles
                WHERE rolname = spec.name AND (rolsuper OR rolreplication OR rolbypassrls)
            ) THEN
                RAISE EXCEPTION 'role % has SUPERUSER, REPLICATION or BYPASSRLS; a superuser '
                    'must remove it first', spec.name;
            END IF;
            EXECUTE format(
                'ALTER ROLE %I %s NOCREATEDB NOCREATEROLE NOINHERIT',
                spec.name, CASE WHEN spec.can_login THEN 'LOGIN' ELSE 'NOLOGIN' END);
        END IF;
    END LOOP;
END
$$;

-- The migrator may become the owner (SET ROLE), and only explicitly: NOINHERIT above means it
-- has none of the owner's privileges until it does.
GRANT unibridge_owner TO unibridge_migrator;
