"""Launch gate: the database's security boundary, as it actually is (security plan, stage D4).

``security_boundary_findings`` compares the live database with what the application relies on:

* the connection's role: a runtime login, not a superuser, the owner or the migrator (deployed);
* every runtime role's table privileges, exactly as ``app.db.privileges`` lists them, and no
  runtime role with elevated attributes or membership of another role;
* every UniBridge function owned by ``unibridge_owner``, definer functions with a fixed
  ``search_path``, EXECUTE exactly as listed and never for PUBLIC;
* the owner-only secrets (passkey enrollments and keys, verification proofs and redemptions,
  the attempt counters' schema) unreadable by any runtime role;
* the triggers that guard trust, staff accounts, the directory and member verification present
  and enabled;
* the public API serving no staff route (staff service isolation).

Findings are counts by category only. Read-only; safe to run with the runtime credential.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import privileges
from app.models import staff, verification_proof
from app.services.production_data import DataFinding

TABLE_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
RUNTIME_LOGINS = ("unibridge_app", "unibridge_staff", "unibridge_mailer")
OWNER_ONLY_TABLES = (
    "staff_sessions",
    "staff_action_contexts",
    "staff_enrollments",
    "staff_attestation_keys",
    "verification_proofs",
    "verification_redemptions",
)
REQUIRED_TRIGGERS: dict[str, str] = {
    # Trust decisions and member verification.
    "email_domains_transition": "email_domains",
    "email_domain_institutions_check": "email_domain_institutions",
    "membership_verifications_state_check": "membership_verifications",
    "membership_verifications_code_flow": "membership_verifications",
    "membership_verifications_redeemed": "membership_verifications",
    "university_memberships_trust_check": "university_memberships",
    "university_memberships_verification_clock": "university_memberships",
    # Staff accounts and history.
    "users_guard": "users",
    "staff_grant_events_append_only": "staff_grant_events",
    "staff_auth_events_append_only": "staff_auth_events",
    "audit_logs_append_only": "audit_logs",
    # The directory (stages C and D3).
    "universities_guard": "universities",
    **{f"{table}_guard": table for table in staff.DIRECTORY_GUARDED_TABLES},
    **{f"{table}_guard": table for table in staff.DIRECTORY_REVIEW_TABLES},
}


def _expected(table: str, role: str) -> set[str]:
    granted = privileges.TABLES.get(table, {}).get(role, "")
    return {p.strip() for p in granted.split(",") if p.strip()}


async def security_boundary_findings(db: AsyncSession, *, deployed: bool) -> list[DataFinding]:
    findings: list[DataFinding] = []

    def add(category: str, count: int) -> None:
        if count:
            findings.append(DataFinding(category=category, count=count))

    # --- The connection's role -------------------------------------------------------------
    if deployed:
        row = (
            await db.execute(
                text(
                    "SELECT r.rolname, r.rolsuper, "
                    "pg_has_role(r.rolname, 'unibridge_owner', 'MEMBER') AS owner "
                    "FROM pg_roles r WHERE r.rolname = session_user"
                )
            )
        ).one()
        add("connected as a superuser", int(row.rolsuper))
        add("connected as the schema owner or migrator", int(row.owner))
        add(
            "connected as a role that isn't a runtime role",
            int(row.rolname not in RUNTIME_LOGINS and not row.rolsuper and not row.owner),
        )
        if findings:
            # The gate must run as the deployed runtime credential; nothing below is meaningful
            # (or even readable) from another connection.
            return findings

    # --- Runtime roles: attributes and memberships --------------------------------------------
    elevated = await db.scalar(
        text(
            "SELECT count(*) FROM pg_roles WHERE rolname = ANY(:roles) AND (rolsuper "
            "OR rolcreaterole OR rolcreatedb OR rolbypassrls OR rolreplication)"
        ),
        {"roles": list(privileges.RUNTIME_ROLES)},
    )
    add("runtime roles with elevated attributes", int(elevated or 0))
    member_of = await db.scalar(
        text(
            "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member "
            "WHERE r.rolname = ANY(:roles)"
        ),
        {"roles": list(privileges.RUNTIME_ROLES)},
    )
    add("runtime roles that are members of another role", int(member_of or 0))
    missing_roles = await db.scalar(
        text(
            "SELECT count(*) FROM unnest(CAST(:roles AS text[])) r(name) "
            "WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r.name)"
        ),
        {"roles": list(privileges.RUNTIME_ROLES)},
    )
    add("runtime roles missing", int(missing_roles or 0))
    if missing_roles:
        return findings

    # --- Table privileges, exactly as registered ---------------------------------------------
    tables = list(
        (
            await db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        ).scalars()
    )
    unclassified = [t for t in tables if t not in privileges.TABLES and t != "alembic_version"]
    add("tables without a privilege classification", len(unclassified))
    actual = {
        (r.table, r.role, r.privilege)
        for r in (
            await db.execute(
                text(
                    "SELECT t.tablename AS table, r.role, p.privilege "
                    "FROM pg_tables t, unnest(CAST(:roles AS text[])) r(role), "
                    "unnest(CAST(:privs AS text[])) p(privilege) "
                    "WHERE t.schemaname = 'public' AND t.tablename <> 'alembic_version' "
                    "AND has_table_privilege(r.role, 'public.' || quote_ident(t.tablename), "
                    "p.privilege)"
                ),
                {"roles": list(privileges.RUNTIME_ROLES), "privs": list(TABLE_PRIVILEGES)},
            )
        ).all()
    }
    expected = {
        (table, role, privilege)
        for table in tables
        if table in privileges.TABLES
        for role in privileges.RUNTIME_ROLES
        for privilege in _expected(table, role)
    }
    add("runtime table privileges beyond the registry", len(actual - expected))
    add("runtime table privileges missing from the registry", len(expected - actual))
    readable_secrets = await db.scalar(
        text(
            "SELECT count(*) FROM unnest(CAST(:tables AS text[])) t(name), "
            "unnest(CAST(:roles AS text[])) r(role) "
            "WHERE to_regclass('public.' || t.name) IS NOT NULL "
            "AND has_table_privilege(r.role, 'public.' || t.name, 'SELECT')"
        ),
        {"tables": list(OWNER_ONLY_TABLES), "roles": list(privileges.RUNTIME_ROLES)},
    )
    add("staff or verification secrets readable by a runtime role", int(readable_secrets or 0))
    private_schema = (
        await db.scalar(
            text(
                "SELECT count(*) FROM unnest(CAST(:roles AS text[])) r(role) "
                "WHERE has_schema_privilege(r.role, 'unibridge_private', 'USAGE') "
                "OR has_schema_privilege(r.role, 'unibridge_private', 'CREATE')"
            ),
            {"roles": list(privileges.RUNTIME_ROLES)},
        )
        if await db.scalar(
            text("SELECT count(*) FROM pg_namespace WHERE nspname = 'unibridge_private'")
        )
        else None
    )
    if private_schema is None:
        add("verification attempt counters' schema missing (0017)", 1)
    else:
        add("verification attempt counters usable by a runtime role", int(private_schema))
    schema_create = await db.scalar(
        text(
            "SELECT count(*) FROM unnest(CAST(:roles AS text[])) r(role) "
            "WHERE has_schema_privilege(r.role, 'public', 'CREATE')"
        ),
        {"roles": list(privileges.RUNTIME_ROLES)},
    )
    add("runtime roles that can create objects", int(schema_create or 0))

    # --- Functions: owner, definer settings, EXECUTE --------------------------------------
    functions = (
        await db.execute(
            text(
                "SELECT p.oid::regprocedure::text AS signature, "
                "pg_get_userbyid(p.proowner) AS owner, p.prosecdef AS definer, "
                "coalesce(array_to_string(p.proconfig, ','), '') AS config, "
                "coalesce(p.proacl::text, '') AS acl "
                "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'public' AND p.proname LIKE 'unibridge%'"
            )
        )
    ).all()

    def norm(signature: str) -> str:  # regprocedure text has no space after commas
        return signature.replace(" ", "")

    names = {norm(f.signature) for f in functions}
    add(
        "security functions missing",
        len({s for s in privileges.FUNCTIONS if norm(s) not in names}),
    )
    add(
        "security functions not owned by unibridge_owner",
        sum(f.owner != "unibridge_owner" for f in functions),
    )
    add(
        "definer functions without a fixed search_path",
        sum(f.definer and "search_path=pg_catalog, pg_temp" not in f.config for f in functions),
    )
    add(
        "security functions executable by PUBLIC",
        sum(f.acl.startswith("{=X") or ",=X" in f.acl for f in functions),
    )
    expected_definers = {
        norm(s) for s in (*staff.DEFINER_FUNCTIONS, *verification_proof.DEFINER_FUNCTIONS)
    }
    add(
        "expected definer functions that aren't SECURITY DEFINER",
        sum(norm(f.signature) in expected_definers and not f.definer for f in functions),
    )
    wrong_execute = 0
    for signature, granted in privileges.FUNCTIONS.items():
        if norm(signature) not in names:
            continue
        for role in privileges.RUNTIME_ROLES:
            can = await db.scalar(
                text("SELECT has_function_privilege(:r, CAST(:f AS regprocedure), 'EXECUTE')"),
                {"r": role, "f": signature},
            )
            wrong_execute += int(bool(can) != (role in granted))
    add("security function EXECUTE grants differ from the registry", wrong_execute)

    # --- Triggers ------------------------------------------------------------------------------
    present = {
        (r.tgname, r.relname): (
            r.tgenabled.decode() if isinstance(r.tgenabled, bytes) else str(r.tgenabled)
        )
        for r in (
            await db.execute(
                text(
                    "SELECT t.tgname, c.relname, t.tgenabled FROM pg_trigger t "
                    "JOIN pg_class c ON c.oid = t.tgrelid WHERE NOT t.tgisinternal"
                )
            )
        ).all()
    }
    add(
        "security triggers missing",
        sum((name, table) not in present for name, table in REQUIRED_TRIGGERS.items()),
    )
    add(
        "security triggers disabled",
        sum(
            present.get((name, table), "O") not in ("O", "A")
            for name, table in REQUIRED_TRIGGERS.items()
        ),
    )
    return findings


def staff_isolation_findings() -> list[DataFinding]:
    """The public API serves no staff route (stage C: they live only in the staff service)."""
    from app.main import create_app

    public = create_app()
    staff_paths = [
        route.path  # type: ignore[attr-defined]
        for route in public.routes
        if getattr(route, "path", "").startswith(("/api/v1/admin", "/api/v1/staff"))
    ]
    if staff_paths:
        return [
            DataFinding(category="staff routes served by the public API", count=len(staff_paths))
        ]
    return []
