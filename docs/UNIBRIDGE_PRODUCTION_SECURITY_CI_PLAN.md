# UniBridge: production security and CI plan (after D4e)

Proposal, 2026-12-01; direction approved the same day (see the end). **Not implemented. Nothing
here has been configured.** Several steps need accounts or infrastructure only the owner can create.

## Where things stand

- **One database role does everything.**
  - Migrations, the API and the worker all connect as one role (`unibridge` locally). It isn't a
    superuser, but it **owns every table and function**.
  - So any SQL the application can run could:
    - disable a trigger (`ALTER TABLE … DISABLE TRIGGER`);
    - replace a protected function (`CREATE OR REPLACE FUNCTION`);
    - drop a constraint;
    - set the transaction-local markers the triggers trust.
  - Those markers are `unibridge.actor_role`, `unibridge.audit_maintenance`,
    `unibridge.deployed` and `unibridge.test_clock`.
  - This is the residual risk recorded in D4d. Custom settings are not a security boundary while
    the runtime role can forge them.
- **The database rules are the second line of defense.** 28 trigger functions and triggers
  across the migrations enforce trust decisions, audit immutability, verification dates and
  domain state. They protect against application bugs, not against a role that owns them.
- **CI has never run on GitHub.**
  - `.github/workflows/ci.yml` exists (backend on PostgreSQL 16; full build; Playwright desktop,
    Firefox, phone, WebKit and iPhone), but the repository has no remote.
  - WebKit and iPhone have only been run there in principle, never here.
  - The workflow runs `--project=desktop` but not `desktop-global-state`.
- **No staging environment exists.**
  - The launch gate (`check_production_data`) checks for demo data, authorization-setting
    defaults, test-named databases, the test clock and email keys.
  - The email config check is ready.

## A. Separate the migration owner from a least-privilege runtime role

**Roles** (names illustrative):

- **`unibridge_owner`:** owns the schema, tables, functions and triggers. Used **only** by
  migrations, run as a one-off deploy step with credentials the app never holds. `NOLOGIN` except
  during deploys, if the platform allows.
- **`unibridge_app`:** what the API and worker connect as. `LOGIN`, `NOSUPERUSER`,
  `NOCREATEDB`, `NOCREATEROLE`, `NOBYPASSRLS`, and not a member of the owner role.
- **`unibridge_readonly` (optional):** for operators and reporting.

**Grants:**

- `REVOKE ALL ON SCHEMA public FROM PUBLIC`; `GRANT USAGE ON SCHEMA public TO unibridge_app`.
- `SELECT, INSERT, UPDATE, DELETE` per table, **narrowed where the app never needs a verb**:
  - audit logs: `INSERT, SELECT` only, no `UPDATE` or `DELETE`, except the retention path,
    which becomes a `SECURITY DEFINER` function owned by the owner with a fixed body;
  - `alembic_version`: `SELECT` only;
  - sequences: `USAGE`.
- `EXECUTE` only on the functions the app calls.
- `ALTER DEFAULT PRIVILEGES FOR ROLE unibridge_owner …`, so future tables get the same grants.
  Each migration is reviewed for new grants.

**Settings the triggers trust:**

- Keep them, but stop treating them as authority. A trigger that relies on
  `unibridge.actor_role = 'admin'` should check something the runtime role can't forge:
  - **Preferred:** move each privileged trust decision (staff approve, restore, mark trusted)
    into a `SECURITY DEFINER` function owned by `unibridge_owner`. The function takes the acting
    staff user's id and checks it against `users.role` itself. Revoke the direct `UPDATE` paths
    those triggers guard, so the only way in is the function.
  - The function body is fixed by migration. The app can call it but can't change it or skip it.
- **`unibridge.test_clock`:**
  - Refuse it outright unless the database is test-named **and** the session user is a
    dedicated test role. Deployed databases never have that role.
  - Or drop the clock from deployed schemas entirely: a migration branch can create the function
    as `RETURN false` when a deploy-time flag is set.
- **Persistent defaults:** `ALTER ROLE unibridge_app RESET ALL`, and the launch gate already
  flags database and role defaults.

**Code changes:**

- **Settings:** separate URLs. `DATABASE_URL` is the app role. `MIGRATION_DATABASE_URL` is the
  owner, read only by `alembic/env.py` and refused by the API at startup if it's the same role.
- **New migration (0015):**
  - creates nothing it can't, since roles are cluster-level;
  - grants to a role named in settings;
  - converts the privileged trigger paths to `SECURITY DEFINER` functions with
    `SET search_path = public, pg_temp`.
- **Cluster setup:** a bootstrap SQL file creates the roles, run once by a cluster admin per
  environment. The repository holds the file, not the passwords.
- **Launch gate:** refuse a deployed connection whose `current_user` owns any table, is a
  superuser, or can `SET ROLE` to the owner.

## B. Prove ordinary runtime SQL can't get around the rules

A new test module runs **as `unibridge_app`** against a freshly migrated database. CI creates
both roles in the PostgreSQL service container. Every attempt must fail with a permission
error:

- `ALTER TABLE … DISABLE TRIGGER` / `DROP TRIGGER` on each protected table (generated from
  `pg_trigger`, so new triggers are covered automatically).
- `CREATE OR REPLACE FUNCTION` for each protected function (generated from `pg_proc` where
  owner = `unibridge_owner`).
- `ALTER TABLE … DROP CONSTRAINT`, `TRUNCATE`, `DELETE`/`UPDATE` on audit logs, and
  `UPDATE alembic_version`.
- `SET unibridge.actor_role = 'admin'` followed by each privileged state change (mark trusted,
  approve a domain, restore a verification). Refused, because the change now goes only through
  the definer function, which checks the real staff role.
- Calling a definer function with a non-staff user id: refused.
- `SET unibridge.test_clock = 'on'` / `deployed = 'off'`, then a date change. Refused.
- `ALTER ROLE`, `CREATE ROLE`, `SET ROLE unibridge_owner`, `SET SESSION AUTHORIZATION`: refused.
- `ALTER DATABASE … SET …`: refused.
- `COPY … TO PROGRAM`, `pg_read_file` and similar: refused.
- **Control:** each legitimate path still works as the app role.

The existing test suite also runs as `unibridge_app`, with migrations as the owner. Any test that
quietly relied on owner privileges fails and gets fixed. The current tests run as the owner,
which this plan changes.

**What it still can't prove:** a compromised application can do anything its grants allow, so
grants are the boundary. Bugs inside a definer function are covered by its own tests and review.

## C. Run the full CI workflow on a private repository

1. **You:** create a **private** GitHub repository (or org repo) and add it as a remote. I won't
   create it or push without your explicit go-ahead.
2. **Before the first push:** a secret scan of the full history (gitleaks or trufflehog, run
   locally), and confirm `.gitignore` covers `.env*`, `review/` and local
   databases.
3. **Workflow changes:**
   - add `desktop-global-state` to the Chromium step;
   - add a backend matrix over PostgreSQL 16 and 18;
   - add the two-role setup from B to the PostgreSQL services and run the B module;
   - keep WebKit and iPhone in the cross-browser step;
   - upload reports on failure only (no screenshots of fictional data needed otherwise);
   - pin actions by commit SHA;
   - `permissions: contents: read`.
4. **Secrets:** none needed. CI uses the fake email backend and generated local keys, so no
   Postmark credentials ever reach CI.
5. **First run:** expect WebKit and iPhone surprises, since they've never run on this codebase.
   Triage them like any regression; don't skip them.
6. **Branch protection** on `main`: require CI. Optionally required reviews.

## D. Staging

- **Infrastructure:**
  - a separate database cluster or instance;
  - a separate secret store scope;
  - a separate Postmark server, sending subdomain, webhook credentials and email keys (D4e-10).
- **Bootstrap order:**
  1. Cluster roles (A).
  2. `alembic upgrade head` as the owner.
  3. Seed only real reference data through the reviewed import path. **No demo fixtures**; the
     deployed settings refuse them.
  4. `check_production_data`: 0 findings.
  5. `check_email_config --dns`: 0 failures.
- **Separation:** staging is named so the launch gate's test-name rule never matches, uses
  `ENVIRONMENT=staging`, and has its own `SECRET_KEY` and proxy secret.
- **Testing:** run the email staging test (runbook) and a manual smoke test there.
- **Access:** staging data is fictional or volunteer test accounts only, never copied from
  production.

## E. Keys, monitoring, backups and restore, together

- **One secrets inventory per environment:**
  - `SECRET_KEY`, `PROXY_SHARED_SECRET`;
  - `EMAIL_ENCRYPTION_KEYS`, `EMAIL_SUPPRESSION_KEYS`, `EMAIL_WEBHOOK_CREDENTIALS`;
  - the SMTP token;
  - the database app and owner passwords.

  For each, record: owner, rotation interval, rotation procedure (runbook) and where it's backed
  up.
- **Backups:**
  - Database backups (provider snapshots plus point-in-time recovery) are separate from
    secret-store backups, with separate access.
  - Retired key versions are kept as long as backups that may need them.
- **Restore drill on staging, before launch:**
  1. Restore a backup to a new instance.
  2. Deploy with the matching keys.
  3. Run the launch gate and the email key findings.
  4. Run reconciliation.
  5. Check the worker doesn't send stale codes.

  Record the time it takes.
- **Monitoring:** route these logs to alerting, with paging rules:
  - `email_alert`;
  - readiness 503s (launch-gate findings);
  - `maintenance_job_failed`;
  - `email_worker_iteration_failed`.

  Dashboards come from `email_delivery_snapshot` and `metrics_daily`. Add a heartbeat alert if
  no snapshot arrives for 30 minutes (worker down).
- **Audit:** record key rotations and switch pauses in the ops log.

## Order and what I'd need from you

| Step | Can be done locally first | Needs you |
|---|---|---|
| A, B (roles, definer functions, bypass tests) | Yes: migration 0015, bootstrap SQL, tests, all against local disposable databases | Approval of the role design |
| C (CI) | Workflow edits and a local secret scan | A private repository and permission to push |
| D (staging) | Checklists and bootstrap scripts | Hosting, database, secret store, Postmark staging server, DNS |
| E (keys, backups) | Inventory template and drill script | Backup tooling and storage on the chosen host |

**Recommended order:** A+B together (one batch, as they're tested together), then C (so A+B run
in CI on PostgreSQL 16 and 18), then D, then E's restore drill on staging.

## Approved direction (2026-12-01)

Approved for a future batch (not implemented in the cleanup batch):

1. Separate schema-owner/migration credentials from runtime credentials.
2. Deployed runtime credentials are least-privilege and own no application tables or security
   functions.
3. Runtime credentials can't disable triggers, alter protected functions or escalate their role.
4. Owner-defined privileged functions and their `EXECUTE` grants get a careful review.
5. Administrators are never authenticated by forgeable PostgreSQL custom settings.
6. Privileged trust changes get a defensible authorization boundary with a documented threat
   model.
7. The test clock is removed from, or made inaccessible in, deployed databases.
8. Normal application tests run with runtime-level privileges; migration tests use separate
   credentials.
9. Compatibility is verified on PostgreSQL 16.
10. Role separation is mandatory before staging accepts real accounts.

The private GitHub repository will initially belong to the owner's personal account.

Still open: hosting (database, secrets and app) for staging and production.

## Two-service architecture (approved 2026-12-01)

Two FastAPI services with separate database credentials:

- **Public** (`unibridge_app`): the API and the email worker.
- **Staff** (`unibridge_staff`): every moderator and administrator route, with passkey sign-in
  and passkey step-up (WebAuthn).

The existing staff frontend stays. A database role establishes a *service's* authority, never a
human's. The human is established separately, from a validated staff session.

Stages, with a review after A and B:

- **A.** Roles, ownership, migration 0015, grants.
- **B.** Protected trust transitions and bypass tests.
- **C.** Staff service, passkeys, sessions, routing.
- **D.** Test clock removed from deployed databases, deployed-marker protection, the full
  adversarial suite.
- **E.** CI, rotation, migration, backup and rollback procedures.

### Stages A and B: implemented (2026-12-01, uncommitted, for review)

**Roles.** `backend/db/roles.sql` runs once per cluster and contains no passwords:

| Role | Login | Purpose |
|---|---|---|
| `unibridge_owner` | no | Owns everything |
| `unibridge_migrator` | yes | Member of the owner; must `SET ROLE` to use it |
| `unibridge_app` | yes | Public API and worker |
| `unibridge_staff` | yes | Staff service |
| `unibridge_maintenance` | yes | Reviewed manual purges only |

None of them is a superuser or can create databases or roles. Runtime roles are members of
nothing.

`backend/db/database.sql` runs once per database. It gives the schema to the owner, removes
PUBLIC's access, grants CONNECT to the roles, and gives no TEMP or CREATE to runtime roles.

**Migration 0015** (`20261201_0015_staff_authority.py`):

- **Ownership.** Hands every object to `unibridge_owner`. A database migrated earlier by a login
  is upgraded in place; this is tested, and it is the path the E2E database took. `alembic/env.py`
  creates objects as the owner from then on.
- **Grants.** Applies the grants in `app/db/privileges.py`, frozen into the migration. The
  model/migration equality test now also compares owners, table and column grants, and function
  bodies, owners and ACLs.
- **New tables:**
  - `staff_grants`: the source of truth for staff authority;
  - `staff_grant_events`: append-only history of grant changes;
  - `staff_sessions`;
  - `staff_action_contexts`: one row per transaction;
  - `unibridge_deployment`: the marker, inserted as *deployed* so a database fails closed.
- **Downgrade.** Refuses on a database marked deployed, or one holding staff grants or sessions.

**Grants, summarized** (full table in `app/db/privileges.py`):

- **Public role:**
  - nothing on staff grants, sessions or contexts;
  - no `UPDATE` of `users.role`;
  - read-only on evidence, the switch history, moderation actions and the legacy domain table;
  - insert-only on audit logs and domain events.
- **Staff role:**
  - reads staff grants;
  - writes sessions and grants only through definer functions;
  - may update only `status`, `status_until` and `updated_at` on `users`.
- **Neither runtime role** can update or delete append-only history. The maintenance role can
  delete it.
- **Functions:** EXECUTE is revoked from PUBLIC on every UniBridge function and granted by name.
  Definer functions:
  - are owned by the owner;
  - use `search_path = pg_catalog, pg_temp` and schema-qualify every name.

**Authorization boundary.** A trust decision needs two things, and neither is a setting the
caller controls:

1. The connection's role is `unibridge_staff`.
2. The current transaction has an **administrator context with a fresh (5-minute) step-up**.
   Only `unibridge_staff_begin(token_hash)` creates a context, and only the staff role can call
   it. It checks:
   - the session is live (not expired or revoked);
   - the user's staff grant is active;
   - the account is active;

   and records that user and their role for this transaction only, keyed by backend and
   transaction id.

`unibridge.actor_role` and `unibridge.audit_maintenance` now authorize nothing. Tests forge both,
from both roles. In the application, `@staff_action` wraps every staff entry point (domains,
directory, IPEDS import, institution groups, moderation, role changes, the verification switch):
it switches to the staff role, establishes the actor, and refuses if the session's user isn't
the actor. Role changes go through `unibridge_set_staff_role`, which needs an administrator with
a fresh step-up. The bootstrap CLI, `create_admin`, runs as the migration identity.

**Trust-state mutations, classified:**

| Mutation | Class | Enforced by |
|---|---|---|
| Domain and link decisions (approve, reject, retire, revoke, reconsider, remove) | administrator | trust triggers + admin context |
| Verification record trusted, suspended or cleared; restores | administrator | trust triggers + admin context |
| Staff role changes | administrator | `unibridge_set_staff_role` (definer) |
| Verification switch | administrator | `verification_control_events` binding (admin) |
| Domain discovery, review start, evidence, proposals, request decisions | moderator/staff | staff role + staff context; actor binding |
| Account restrictions and suspensions; moderation actions and notes | moderator | `users_guard` + staff context; actor binding |
| A member's code-flow verification | public | app checks the code; database requires an approved domain and link and no pause |
| Membership trust cache (`verification_state`) | follows the record | deferred check: must equal the current record's state |
| Lifting an elapsed restriction | public | `users_guard` allows only that |
| Demo seeding (domains, staff accounts) | non-deployed only | seed context / seed function refuse when deployed |
| IPEDS import and rollback | administrator (operator CLI on the staff credential) | as above |
| Audit purges | maintenance | `unibridge_reject_change` allows DELETE only as `unibridge_maintenance` |
| Staff grants bootstrap | migration | `create_admin` as owner |

**Audit actors.** `unibridge_bind_actor` covers these tables:

- `audit_logs`
- `email_domain_events`
- `verification_control_events`
- `moderation_actions`
- `report_notes`
- `domain_requests.decided_by_id`
- `membership_verifications.state_changed_by_id`
- `email_domain_institutions.approved_by_id`

A staff write must name the authenticated actor and their real staff role. The public role can't
record a staff role or a deciding actor.

**Development and tests, until stage C.** `unibridge_staff_dev_session` opens a short session
with a fresh step-up for an active staff grant. The **database** refuses it when the marker says
deployed, whatever the application's settings say. As a result, a deployed database can't make
staff decisions at all until stage C issues passkey sessions. That is intended.

Shared-login environments (tests, local, E2E) set `DATABASE_ROLE=unibridge_app`: every
transaction starts as that role, and the suite runs with its privileges. Deployed processes log
in as their own role and leave `DATABASE_ROLE` unset.

**Local setup.** Once per local cluster, as a superuser, run `db/roles.sql`. The test helper then
grants the harness login membership of the roles and sets local test passwords. A login with
CREATEROLE, such as CI's or Docker's, does this automatically. The development database
`unibridge`, still at 0005, was not touched; upgrading it later requires `db/database.sql` first.

**Tests run:**

- **Backend:** 1115 passed on PostgreSQL 18.6, and 1115 passed on 16.16. That covers:
  - the existing suite, running as `unibridge_app`;
  - migrations (fresh and legacy upgrade);
  - 51 adversarial tests (`tests/test_db_privileges.py`) that log in *as* the real runtime roles
    against a migrated database marked deployed.
- **Chrome E2E:** 100 passed (desktop and global-state).

What the adversarial tests prove:

- **Public credential:**
  - can't promote, create or read staff grants, sessions or contexts;
  - can't forge trust decisions, with or without the old settings;
  - can't restore a suspended record or forge its cache;
  - can't forge code-flow trust for an unapproved domain or unpause verification;
  - can't disable triggers, replace or re-own functions, create temp objects, schemas or tables,
    or escalate in any way;
  - can't change or delete audit history.

  Ordinary member writes still work.
- **Staff credential:**
  - decides nothing without a session, with a forged token or with a stale step-up;
  - in a moderator's session, can't make administrator decisions;
  - can't name another actor;
  - can't change the database itself.

  A real administrator with a fresh step-up can decide.
- **Definer functions:** a hostile search_path doesn't reach them.

**Residual risks** (to address in later stages or accept):

- **Compromised staff credential.** Whoever holds it can call `unibridge_staff_begin` with any
  live session's token, and, until stage C, nothing stops it inserting a session through a
  development path on a *non-deployed* database. On a deployed database it can't create sessions
  (stage C adds a passkey-backed creation function). It can do what staff can do with a valid
  session, within grants, triggers and actor binding. It can't alter the schema, triggers,
  functions, grants, audit history or the deployed marker, and can't escalate. Mitigations:
  short sessions, monitoring of staff actions (stage E), and keeping the credential only in the
  staff service.
- **Compromised public credential and member trust.** It can still forge a member's *code-flow*
  verification, but only for an approved domain and link, while verification isn't paused. The
  code check happens in the application and the database can't see the code.
- **Directory tables** (universities, groups, import runs) keep broad DML for both runtime
  roles. Publication isn't a verification decision, but it should be narrowed (stage D).
- **Test clock and demo-domain rules** still read the forgeable `unibridge.deployed` setting
  (stage D). The trust decisions themselves use the owner-held marker.
- **Launch gate.** It doesn't yet check that a deployed connection *is* a runtime role, rather
  than the owner, migrator or a superuser (stage D or E).

**Pre-stage-C review (2026-12-01).** Approved as fail-closed: a deployed database refuses every
staff trust decision until stage C issues passkey-backed sessions.

Checks before committing:

- **Tests:** 1116 passed on PostgreSQL 16.16 and 18.6, including the legacy-upgrade test.
- **Permissions:** measured with `has_table_privilege` on a migrated database, as each runtime
  role:
  - no runtime role holds TRUNCATE, REFERENCES or TRIGGER on any table;
  - neither runtime role can update `users.role`;
  - the maintenance role only reads and deletes the seven append-only history tables.
- **Development path:** no deployed staff decision can pass through it. A deployed process never
  tries (`staff_context` refuses without a real session), and a deployed database refuses
  development sessions and seed contexts regardless (adversarial tests).
- **Public member flows:** the whole existing suite runs as `unibridge_app`.

Open privilege-boundary risks, to close before public launch:

1. **Directory writes.** The public role can update universities, groups, import runs and
   changes, majors and university_majors, so it could alter or publish institution records.
   Stage C narrows this.
2. **Member code-flow verification.** It can be fabricated with the public credential alone, for
   approved domains (analysis in stage C).
3. **Stolen staff credential.** Until stage C, it can act with any live session token. Stage C
   requires passkey-attested sessions and step-ups.
4. **Forgeable settings.** The test clock and the demo-domain rules still read
   `unibridge.deployed` (stage D).
5. **Launch gate.** It doesn't yet check that a deployed connection *is* a runtime role
   (stage D or E).
