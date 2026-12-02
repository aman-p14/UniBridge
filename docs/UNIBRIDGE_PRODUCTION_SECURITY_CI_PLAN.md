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

### Stages A and B: implemented (2026-12-01, commit df306d6)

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

### Stage C: staff service and passkeys (2026-12-02, commit fb7901e)

**Two services.**

- `app.main:create_app` is the public API. It no longer contains any admin or staff route:
  `/api/v1/admin/*` and `/api/v1/staff/*` return 404 or 405 from it.
- `app.staff_main:create_staff_app` (`python -m app --service staff`) serves only:
  - passkey sign-in, step-up and enrollment (`/api/v1/staff/*`);
  - the admin and domain routes (`/api/v1/admin/*`).

  It replaces the public session dependency with the staff session. A member's public session
  cookie means nothing there (401).
- Each service logs in with its own role and credential:
  - public: `unibridge_app`;
  - staff: `unibridge_staff`.

  A deployed staff service refuses to start without attestation keys, with non-https origins, a
  localhost RP ID, or `DATABASE_ROLE` set. A deployed *public* service refuses to start if it
  is given `STAFF_ATTESTATION_KEYS`.
- OpenAPI is split. `frontend/openapi.json` is public; `frontend/openapi.staff.json` is staff.
  `npm run gen:api` merges them into one types file, and fails if they overlap or differ on a
  shared schema.

**WebAuthn.**

- Server: `py_webauthn` 2.8.0, pinned. Browser: `@simplewebauthn/browser` 13.3.0, exact.
- What is required:
  - user verification;
  - origin in `STAFF_ORIGINS`;
  - an exact RP ID (`STAFF_RP_ID`);
  - ES256, EdDSA or RS256;
  - the credential must belong to the user the challenge was issued for, and must not be revoked.
- Challenges:
  - generated by the database (`gen_random_bytes(32)`);
  - bound to a purpose (`sign_in`, `step_up`, `enroll`), a user and, for step-up, the session;
  - single use (consumed in the same transaction that accepts the result);
  - valid for 5 minutes, with at most 20 open per user.
- The signature counter must increase. A non-increasing counter fails and records
  `counter_regression`; the exception is authenticators that always report 0.
- Unknown or non-staff email addresses get well-formed decoy options, so sign-in doesn't reveal
  who is staff.
- Rate limits: 30 sign-in attempts per IP and 60 ceremonies per user, per 15 minutes.

**Attestation: what a stolen staff DB credential can't do.**

1. The staff service verifies the WebAuthn response.
2. It signs the verified result with HMAC-SHA256, using `STAFF_ATTESTATION_KEYS`, which live in
   the service's secrets and are versioned. The message is the purpose, challenge, credential id,
   new counter, session token hash and CSRF hash; enrollment uses the enrollment hash and the
   public key hash instead.
3. The definer functions recompute the MAC against the owner-only `staff_attestation_keys` table:
   - `unibridge_staff_sign_in`;
   - `unibridge_staff_step_up`;
   - `unibridge_staff_credential_add`.

   No runtime role can read that table or call the MAC function. A wrong MAC is refused.

Without the key, the staff credential can't do any of the following (each is tested as the real
role):

- create a session;
- set `step_up_at`;
- add a passkey;
- reuse a challenge;
- roll back a counter;
- revive a revoked passkey.

Staff sessions, credentials, challenges and auth events are read-only to it, and changed only
through those functions.

What it can still do with a *live* session token (stolen from a cookie) is limited:

- whatever that staff member can do, within the grants, triggers and actor binding;
- administrator decisions only within 5 minutes of that member's real passkey step-up.

It can't change anyone's role, status or grant, impersonate another actor, or edit the audit
trail.

**Sessions and step-up.**

- Sessions last 8 hours. The database stores only the token hash and CSRF hash.
- Signing in counts as a step-up. Administrator decisions need a step-up within the last
  5 minutes, which a new passkey assertion renews.
- On every request, `unibridge_staff_begin` re-checks four things:
  - the session is live;
  - its passkey isn't revoked;
  - the staff grant is active;
  - the account is active.

  So revoking a role, a passkey or an account takes effect on the next request (tested
  mid-session).
- Sign-out revokes the session in the database.

**Cookies, CSRF and routing.**

- Staff cookie: `__Host-ub_staff` (`ub_staff` locally), HttpOnly, Secure, SameSite=Strict,
  path `/`.
- CSRF: the `ub_staff_csrf` cookie, echoed in the `X-Staff-CSRF-Token` header and compared in
  constant time against the hash bound to the session. The public CSRF token isn't accepted.
- Origin: state-changing requests must come from an allowed origin (the shared
  `OriginCheckMiddleware`). WebAuthn client data must name an origin in `STAFF_ORIGINS`.
- The Next.js proxy:
  - sends `/api/v1/admin/*` and `/api/v1/staff/*` to `STAFF_API_PROXY_TARGET`, and everything else
    to the public API;
  - strips the public cookies from staff requests, and the staff cookies from public ones.

  `/staff/*` pages need a signed-in member. The admin pages then ask for a staff passkey sign-in.

**Enrollment, revocation and recovery.** These are operator actions. They run as the migration
identity, and each one is recorded in `staff_auth_events`.

- `python -m app.scripts.staff_access enroll --email …` issues a one-time link
  (`/staff/enroll#token=…`):
  - valid for 24 hours;
  - only the hash is stored;
  - the token stays in the URL fragment, so it isn't logged, and the page clears it after use.

  Before sending the link, verify the person out of band, and send it over a separate channel.
- `revoke --email …` revokes every passkey, session and open enrollment for that person.
  Recovery from a lost passkey is `revoke`, then `enroll`.
- `list --email …` lists active passkeys, without showing any secrets.
- `keys` installs or rotates attestation keys from `STAFF_ATTESTATION_KEYS`. During rotation the
  old version stays installed until the service has restarted.
- A staff member can revoke their own passkeys in the app, after a fresh step-up.
- Roles still come from `create_admin` (migration identity).

**Directory grants, narrowed.**

| Table | Public role | Staff role |
|---|---|---|
| `universities` | SELECT, INSERT (suggestions only) | full DML |
| `majors`, `university_majors`, `institution_groups*` | SELECT | full DML |
| `directory_import_runs`, `directory_import_changes` | none | full DML |
| `courses` and member content | unchanged | — |

`universities_guard` enforces what the grants can't:

- **Members:** may insert only `user_submitted`, inactive, unpublished rows.
- **Staff:**
  - publishing, activating or deleting requires an administrator with a fresh step-up;
  - other edits require a staff context.

The IPEDS import opens a staff action, so on a deployed database it needs a passkey session.

**Public verification risk: A vs B.** Option B was approved and implemented in stage D1 (below).

The risk: with the public credential alone, someone could mark a member verified for an approved
domain without the emailed code, because the database never sees the code.

- **A. A dedicated verification service with its own role.** Code issuance and checking move to
  a small service (`unibridge_verify`). Only that role can write `membership_verifications` in
  the trusted states.
  - *Guarantee:* a stolen public credential can't create or upgrade trust.
  - *Limits:*
    - a compromised verification service still can, for approved domains;
    - adds a deployable, a credential and a network hop;
    - the email worker must be split along the same line.
- **B. One-time authorization with server-side proof.** The definer function
  `unibridge_issue_code` writes the code's hash to a table the public role can't read. A
  definer, `unibridge_redeem_code(verification_id, code)`, compares hashes in constant time,
  marks the code used and sets the trust state. The public role loses direct UPDATE of the
  trusted states.
  - *Guarantee:* trust requires the code that was actually emailed. A stolen public credential
    can issue a code to an address, but can't read it, so it needs to control that mailbox. That
    is the same bar as a real member.
  - *Limits:*
    - the code exists in plain text inside the public service while it's being emailed, so a
      compromised *running* public service (not merely its DB credential) could still capture
      and redeem codes;
    - brute force must be capped in the database (attempt counter).
- **Recommendation: B**, as a stage D item. It closes the database-level gap with two definer
  functions and a grant change, and no new service. A is worth it only if the public service is
  judged materially more exposed than a separate one would be.

**Tests run (Stage C).**

- **Backend:** 1173 passed on PostgreSQL 16.16 and 18.6.
  - `tests/test_staff_auth.py`, 35 tests:
    - enrollment;
    - sign-in;
    - replay;
    - counter regression;
    - expired challenges;
    - wrong origin or RP ID;
    - user verification missing;
    - another user's credential;
    - forged and tampered cookies;
    - CSRF;
    - the public API serving no staff routes;
    - step-up freshness;
    - a moderator refused domain approval;
    - role, passkey and account revocation mid-session;
    - sign-out;
    - the CLI;
    - deployed configuration checks.
  - `tests/test_db_privileges.py`, 73 tests, as the real roles. These include:
    - the public role can't touch passkey tables or directory publication;
    - the staff role can't mint sessions or step-ups, enroll passkeys without the key, change an
      admin's role or status, or forge an actor;
    - a control proving that the real key works.
- **Frontend:** lint, tsc, vitest (322 passed), next build.
- **E2E:** Chrome desktop and global-state (100 passed), plus Firefox and phone (50 passed). These
  run real passkey ceremonies through the proxy against the staff service (a software
  authenticator stands in for the platform one).

**Remaining risks after stage C.**

1. **Staff service runtime compromise.** Whoever holds both the staff DB credential and the
   attestation key can mint sessions for any enrolled staff member. Mitigations: keep the key
   only in the staff service's secret store, alert on `staff_auth_events` (stage E), rotate with
   `keys`.
2. **Stolen live staff session cookie.** Usable for up to 8 hours, and for administrator
   decisions only within 5 minutes of a real step-up. Mitigation: SameSite=Strict, HttpOnly,
   `__Host-`. Device binding isn't implemented.
3. **Member code-flow verification.** Still forgeable with the public credential for approved
   domains. Option B above is proposed for stage D. Not acceptable for public launch.
4. **Enrollment links.** A bearer secret for 24 hours. Security depends on the operator's
   out-of-band identity check and a separate channel.
5. **No attestation of authenticator make/model** (attestation `none`). Synced passkeys are
   accepted, which is a policy decision.
6. **Operator CLI holds the migration identity.** Anyone with it can enroll a passkey for any
   staff member. It must stay off application hosts.
7. **IPEDS import on a deployed database** needs a staff passkey session. There is no CLI path
   yet.
8. **Still pending from earlier stages:**
   - forgeable `unibridge.deployed` for the test clock and demo rules (stage D);
   - the launch gate's runtime-role check (stage D or E).

### Stage D: protected verification and hardening (2026-12-02, uncommitted, for review)

Migration 0017 (`20261202_0017_protected_verification.py`) covers D1 to D3. It needs the new
`unibridge_mailer` role (`db/roles.sql`) with CONNECT (`db/database.sql`), and refuses to run
without them.

**D1. Protected member verification (option B).** The public service never sees a code or a
link token. Everything below is in `app/models/verification_proof.py`.

- **Issue.** `unibridge_verification_issue` is a definer function the public role may call.
  - It creates the request and a proof row. The proof is a random 32-byte secret in
    `verification_proofs`, which no runtime role can read. The code and token are derived from
    it, and the function returns only the request id and its expiry.
  - It checks that the membership belongs to the member, and that the address's domain is
    approved and linked to that institution. An exact match is required unless the domain allows
    subdomains, and demo fixtures never count when deployed.
  - It refuses while verification is paused.
  - It binds the address as an HMAC under the secret.
  - It enforces limits the caller can't reset, because requests are read-only to every runtime
    role: 10 codes per membership per hour, and 10 per address per day.
- **Deliver.** The email is queued with placeholders. `unibridge_verification_release` is
  callable only by `unibridge_mailer` (the email worker). It returns the code and token only if
  three things all match the issued request:
  - the recipient the worker is about to send to;
  - that recipient's domain;
  - the recipient's identity hash, which the worker computes from the address itself.

  Otherwise it returns nothing. The worker fills in the placeholders just before sending, and
  never stores the code (local development's retained bodies excepted).
- **Redeem.** `unibridge_verification_redeem_code` and `_redeem_token` (public role) check the
  proof, mark the request used, and record a redemption that lasts only for the current
  transaction. The new `membership_verifications_redeemed` trigger then allows a runtime role to
  insert a record only if it is:
  - a trusted code-flow record;
  - for exactly that member, membership, institution, domain, domain record, scope and group,
    and address hash;
  - recorded with the membership's own relationship;
  - consuming the redemption, which is single use.

  Everything else is the owner's: pending-review and legacy records. The membership trust check
  now also binds the cached address, domain and scope to the current record.
- **Attempts.** Each request gets an attempt counter: a sequence in the owner-only
  `unibridge_private` schema, consumed with `nextval`. A sequence isn't rolled back, so a guess
  counts even when the caller rolls its transaction back. This closes the "guess, roll back,
  retry" attack a stolen credential could otherwise run.
  - The database caps attempts at 5 and expiry at 60 minutes. The application's settings may
    only be lower.
  - Maintenance removes counters for requests that can no longer be redeemed.
- **Row locks.** The public role keeps no UPDATE on domains and links (see D3). Confirmation's
  shared locks against a concurrent revocation are therefore taken by two lock-only definer
  functions.
- **Migration effects.** Codes issued before 0017 can't be checked any more and are
  superseded. The request table loses `code_hash`, `token_hash` and `attempts`.

**Guarantees, and their limits:**

- A stolen `unibridge_app` credential running arbitrary SQL can't do any of the following:
  - create or upgrade a trusted verification;
  - read or derive a code or token;
  - read or reset attempts;
  - extend, reuse or redeem someone else's code;
  - send a code to any other mailbox;
  - squat another address on a membership.
- The mailer credential alone can't redeem anything. It can release a code only by presenting
  the exact address, which it can't read without the email encryption keys.
- **What remains.** Whoever controls the running worker sees codes as it sends them; this is
  inherent to any delivery path. That process holds the mailer and app credentials and the
  keys, so it could intercept a code for an address it doesn't own. Keep the worker its own
  service with its own secrets.

**D2. Deployment state.** The `unibridge.deployed` setting is gone: removed from the
application, the triggers, the launch gate and the tests. Only the owner-written
`unibridge_deployment` marker counts, and a missing marker means deployed.

- **Test clock.** It needs three things:
  - the transaction-local `unibridge.test_clock = 'on'`;
  - the marker saying not deployed;
  - a database named like a test database.
- **Demo domains.** Fixtures and their evidence exemption follow the marker too. Before this
  change, a stolen public credential could set the old setting to 'off' and plant an approved
  demo domain in a deployed database.

**D3. Directory and domains.**

- **Public role:** only inserts (proposes) domains and links, and only suggests universities.
- **Staff credential:** any directory write needs an administrator's session, enforced by
  `unibridge_directory_guard` on groups, majors, university majors and import runs and changes,
  and by `universities_guard`. Publishing, activating or deleting a university also needs a
  fresh step-up.
- **Directory and domain tables:** the public role has no UPDATE or DELETE on either.

**D4. Launch gate.** `python -m app.scripts.check_production_data`, through
`app/services/launch_gate.py`, now also checks:

- **The connection:** a runtime login, not a superuser, the owner or the migrator.
- **Runtime roles:** no elevated attributes and no memberships.
- **Privileges:** every runtime table privilege exactly as `app/db/privileges.py` lists it.
- **Secrets:** owner-only secrets unreadable, and the counter schema unusable by any runtime
  role. No runtime role can create objects.
- **Functions:** every function owned by `unibridge_owner`, definer functions with a fixed
  `search_path`, and EXECUTE exactly as registered (never PUBLIC).
- **Triggers:** the security triggers present and enabled.
- **Deployment state:** the marker says deployed, the database isn't named like a test database,
  and the clock is off.
- **Staff isolation:** no staff route in the public API.
- **Existing checks:** demo data and email keys, as before.

**Deployment requirements (new):**

1. Run `db/roles.sql` on the cluster (adds `unibridge_mailer`) and `db/database.sql` per
   database, then migrate to 0017.
2. Set a password for `unibridge_mailer` from the secret store.
3. Run the email worker as its own service: `SERVICE=worker`, with `DATABASE_URL` as
   `unibridge_app` (maintenance) and `MAILER_DATABASE_URL` as `unibridge_mailer` (delivery). The
   worker needs `SECRET_KEY` and the email keys.
4. Configure the public API with `RUN_EMAIL_WORKER=false`. Deployed settings refuse:
   - the mailer URL anywhere but the worker;
   - the staff signing key outside the staff service;
   - `DATABASE_ROLE` in any service.
5. Run the launch gate with each runtime credential.

**Tests run (stage D):**

- **Backend:** 1233 passed and 1 skipped on PostgreSQL 18.6; 1234 passed on 16.16.
  - `tests/test_stage_d_attacks.py` (41 tests) logs in as the real `unibridge_app`,
    `unibridge_staff` and `unibridge_mailer` roles against a migrated database marked deployed.
    It covers:
    - forged completion, forged and consumed redemptions;
    - reading proofs, codes and counters;
    - release only to the bound address;
    - rolled-back and single-statement brute force;
    - reuse, expiry and pause;
    - issuance binding and limits;
    - forged settings, a planted demo domain and a refused downgrade;
    - directory publication and edits;
    - trigger, function, role and audit tampering;
    - two concurrent confirmations of one code;
    - the launch gate, clean and with eight kinds of tampering.

    The skipped test grants a runtime role membership of another role, which needs CREATEROLE
    on the test login. The local cluster doesn't have it; the PostgreSQL 16 container does.
  - `tests/test_d4d_test_clock_security.py` was rewritten for the marker.
  - `tests/test_d4d_concurrency.py` now runs confirmation against pause, domain revocation,
    link revocation and retirement through the protected redemption.
- **Frontend:** lint, tsc and vitest (322) passed; also next build, Chrome E2E (99 of 100 passed; one home-page load timed out during a concurrent backend run, and passed on rerun) and
  Firefox and phone (50 passed).

**Remaining risks after stage D:**

1. **Running worker compromise.** Its process sees codes and holds both credentials and the
   email keys, so it can bypass mailbox proof for addresses at approved domains. Keep it
   isolated.
2. **A stolen public credential** remains powerful inside the public service's scope: deleting
   accounts, member content, and spamming codes within the database limits. It can also burn a
   victim's attempts on a pending code if it knows the request and user ids; the victim then
   requests a new code.
3. **Staff risks from stage C** are unchanged: service compromise, stolen live session cookies,
   enrollment links, and the operator CLI.
4. **Directory edits by an administrator's session** don't need a fresh step-up, except for
   publishing, activating or deleting a university.
5. **Attempt counters are sequences** (catalog entries), bounded by the issuance limits and
   swept by maintenance.
6. **The launch gate reads catalog state only.** Network access (`pg_hba`, TLS) and the secret
   store are outside it: stage E.

