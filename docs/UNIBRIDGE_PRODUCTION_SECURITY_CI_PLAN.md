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
