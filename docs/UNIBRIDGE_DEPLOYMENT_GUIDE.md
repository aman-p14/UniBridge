# UniBridge Deployment Guide

**Status (2026-12-07): nothing is deployed.** No hosting, database, email or monitoring account
exists. This guide is the procedure for the first staging deployment and, after staging has passed
its checklist, for production. Every value shown is a placeholder.

Supersedes the earlier deployment-readiness note (local archive; written for a single API process,
before the staff service, database roles and passkeys).

**Companion documents:**
- `UNIBRIDGE_OPERATIONS_RUNBOOK.md`: monitoring, backups and restore, incidents, secret rotation.
- `UNIBRIDGE_EMAIL_OPERATIONS_RUNBOOK.md`: email delivery, suppression, provider events.
- `UNIBRIDGE_PRODUCTION_READINESS_REPORT.md`: what was verified, open issues, checklists, costs.
- `UNIBRIDGE_DIRECTORY_IMPORT.md`: the official directory import, step by step.
- `UNIBRIDGE_STAGING_SETUP.md`: the owner's step-by-step staging checklist.

---

## 1. Architecture

```text
                    ┌───────────────────────────── private network ─────────────────────────────┐
Browser ──https──▶  │ unibridge-web (Next.js, public)                                           │
                    │   /api/v1/admin/*, /api/v1/staff/*  ──▶ unibridge-staff-api (FastAPI)       │
                    │   every other /api/v1/*             ──▶ unibridge-api       (FastAPI)       │
                    │   server-rendered public pages      ──▶ unibridge-api                       │
                    │                                                                           │
                    │ unibridge-email-worker ──SMTP/TLS──▶ email provider (Postmark) ─▶ inboxes  │
                    │ email provider ──webhook (via unibridge-web)──▶ unibridge-api             │
                    │                                                                           │
                    │ unibridge-db (PostgreSQL 16+), one least-privilege role per process:        │
                    │   unibridge_app (public API, worker maintenance), unibridge_staff (staff),  │
                    │   unibridge_mailer (worker delivery), unibridge_migrator (operator only)   │
                    └───────────────────────────────────────────────────────────────────────────┘
Operator shell (trusted laptop) ──▶ unibridge-db as unibridge_migrator: migrations, staff grants,
                                    staff passkey enrollment links, launch gate
```

| Process | Start command | Database role | Public? |
| --- | --- | --- | --- |
| Web | `npm start` (in `frontend/`, after `npm ci && npm run build`) | none | **Yes**, the only public service |
| Public API | `python -m app --host 0.0.0.0 --port $PORT --workers N` | `unibridge_app` | No |
| Staff API | `python -m app --service staff --host 0.0.0.0 --port $PORT` | `unibridge_staff` | No |
| Email worker | `python -m app.workers.email_worker` | `unibridge_app` + `unibridge_mailer` | No (no traffic) |
| Operator CLI | `python -m app.scripts.<tool>` from a trusted shell | `unibridge_migrator` | Never on an app host |

Rules the code enforces (it refuses to start otherwise, `backend/app/core/config.py` and
`frontend/lib/deploy-config.ts`):
- the public API never runs the email worker (`RUN_EMAIL_WORKER=false`);
- only the staff API holds `STAFF_ATTESTATION_KEYS`; only the worker holds `MAILER_DATABASE_URL`;
- `DATABASE_ROLE` is never set (it's for shared local logins);
- the web tier has every API target, the proxy secret and an `https://` site address.

Always start the APIs with `python -m app`, never plain `uvicorn`: it sets the 75-second
keep-alive the Next.js proxy needs and ignores `X-Forwarded-For` (the client address comes only
from the web tier, signed with the shared secret).

Not needed: Redis, queues, object storage, WebSockets, Kubernetes. Sessions, rate limits, the
email outbox and search all live in PostgreSQL.

## 2. Recommended hosting: Render

Render runs all four processes from this repository with native runtimes (no containers), keeps
the APIs off the public internet as private services, and offers managed PostgreSQL with
point-in-time recovery. `render.yaml` at the repository root is a **Blueprint template**: it
creates nothing until someone applies it in the dashboard (which creates paid resources).

| Resource | Plan in `render.yaml` | Price (render.com/pricing, read 2026-12-07) |
| --- | --- | --- |
| unibridge-web (web service) | `0.5c-512mb` | $7/month |
| unibridge-api (private service) | `0.5c-512mb`, 1 process, `PASSWORD_HASH_CONCURRENCY=2` (measured 272 MiB peak; readiness report §6). Scale to `1c-2g` with 2 workers when CPU or memory runs high | $7/month |
| unibridge-staff-api (private service) | `0.5c-512mb` | $7/month |
| unibridge-email-worker (background worker) | `0.5c-512mb` | $7/month |
| unibridge-db (PostgreSQL) | `0.5c-1g` | $19/month + $0.30/GB storage |
| Workspace | Hobby ($0): 3-day point-in-time recovery, 7-day log retention; Pro ($25/month): 7-day recovery, team seats | |

Staging can use the same layout on the smallest database plan (`0.1c-256mb`); its services can be suspended between rehearsals. Costs of three configurations: readiness report §8.

Alternatives considered: a single VPS (cheapest, but you run PostgreSQL backups, TLS and OS
patching yourself); Vercel for the web tier plus a separate API host (two vendors, and the APIs
would then need public endpoints). Neither is simpler for this codebase.

## 3. One-time setup per environment

Do all of this for **staging** first. Use different secrets, database and email stream for
production.

### 3.1 Generate secrets

From a trusted machine with the repository checked out (backend virtualenv installed):

```bash
cd backend
python -m app.scripts.generate_secrets > ~/unibridge-staging.secrets.env
```

It prints every secret the deployment needs, each validated by the application's own parsers,
with a comment naming the processes that need it. Copy the values into the host's secret store
(and a password manager for the database passwords), then delete the file. Never commit it.

### 3.2 Create the services (Render)

1. Render dashboard → **New → Blueprint** → this repository, branch `main`. Review the preview:
   four services and one database, all with auto-deploy **off**.
2. Enter each `sync: false` value when asked. The database URLs aren't known yet: enter a
   placeholder you will replace in §3.4 (the services won't start until then, which is expected).
3. Add your domain to `unibridge-web` (**Settings → Custom Domains**) and create the DNS record
   Render shows (a `CNAME` to the `onrender.com` host, or `ALIAS`/`A` at the apex). Render issues
   the TLS certificate.

### 3.3 Bootstrap the database (roles, schema, migrations)

The database is private-network only. For this step, add your current public IP address to the
database's **Access Control** list, and remove it afterwards.

```bash
# The provider's administrator connection string (Render: the database's "External URL").
export ADMIN_URL='postgresql://<admin user>:<admin password>@<external host>:5432/<db>?sslmode=require'

# 1. Roles (once per cluster; idempotent). No passwords are set by the file.
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f backend/db/roles.sql

# 2. Passwords for the login roles, from the generated secrets (psql prompts; nothing is echoed).
for role in unibridge_migrator unibridge_app unibridge_staff unibridge_mailer unibridge_maintenance; do
  psql "$ADMIN_URL" -c "\\password $role"
done

# 3. Per-database setup: schema ownership and privileges.
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f backend/db/database.sql

# 4. Migrations, as the migrator (from backend/, with its virtualenv).
cd backend
export MIGRATION_DATABASE_URL='postgresql+asyncpg://unibridge_migrator:<password>@<external host>:5432/<db>?ssl=require'
export DATABASE_URL="$MIGRATION_DATABASE_URL" ENVIRONMENT=development
alembic upgrade head
alembic current          # prints the newest revision, marked (head)
```

`roles.sql` refuses a role that already holds SUPERUSER, REPLICATION or BYPASSRLS. A managed
administrator (CREATEROLE, not superuser) is enough. Migrations mark the database **deployed**,
which switches on the production-only database rules.

### 3.4 Connection URLs for each service

Each process connects as its own role, over the private network (Render: the database's
"Internal URL" host), with TLS where the provider supports it:

| Service | Variable | Role |
| --- | --- | --- |
| unibridge-api | `DATABASE_URL` | `unibridge_app` |
| unibridge-staff-api | `DATABASE_URL` | `unibridge_staff` |
| unibridge-email-worker | `DATABASE_URL` | `unibridge_app` |
| unibridge-email-worker | `MAILER_DATABASE_URL` | `unibridge_mailer` |

Format: `postgresql+asyncpg://<role>:<password>@<internal host>:5432/<db>`.

Connection budget: `(DB_POOL_SIZE + DB_MAX_OVERFLOW) × processes` must stay under the database's
limit (100 on Render's small plans). With the defaults (10 + 10): public API (1 process) 20, staff
API 20, worker (two pools) 40 → 80. **Set `DB_MAX_OVERFLOW=5`** on the worker and staff API (their
load is light) to keep headroom for the operator and for scaling the public API: 20 + 15 + 30 = 65.

### 3.5 Reference data and the launch gate

```bash
# From backend/, as the migrator (reference lists only; demo data is refused when deployed):
DATABASE_URL="$MIGRATION_DATABASE_URL" python -m app.scripts.seed --taxonomy-only
```

Then run the **launch gate** with each runtime credential: it checks what that role can and
can't do, so it must run as each service. On Render, open each service's **Shell** tab (it has
that service's environment and role) and run:

```bash
python -m app.scripts.check_production_data
```

on unibridge-api, unibridge-staff-api and unibridge-email-worker. It must print
`No demo or fictional data found.` and exit 0 on all three.

### 3.6 Start the services and check health

Deploy (manual deploy) in this order: public API, staff API, worker, web. Then:

```bash
curl -fsS https://<site>/robots.txt                  # web is up (production robots rules)
curl -fsS https://<site>/api/v1/health               # {"status":"ok","database":"ok"}
```

`/api/v1/health` returns 503 if the database is unreachable **or** holds demo/fictional data, so
a deployment with sample data never becomes ready. Each API also answers `/health` (liveness, no
database) on its private address.

### 3.7 The first administrator

Staff sign in with a passkey only; nobody can become staff from the web.

1. The administrator registers on the site with their own email and confirms it.
2. From the operator shell (migrator credential, §3.3):
   ```bash
   cd backend
   export DATABASE_URL="$MIGRATION_DATABASE_URL"
   python -m app.scripts.staff_access keys            # once: installs STAFF_ATTESTATION_KEYS' key
   python -m app.scripts.create_admin --email <their email>
   python -m app.scripts.staff_access enroll --email <their email>   # prints a 24-hour link, once
   ```
   `staff_access keys` needs `STAFF_ATTESTATION_KEYS` in the shell's environment, the same value
   as the staff API's.
3. Confirm the person's identity out of band (call a known number, or in person), then send the
   link over a **different** channel than email.
4. They open the link, create a passkey (Touch ID, Windows Hello, a security key), then sign in
   at `https://<site>/admin`.
5. Add a second administrator the same way. The last administrator can never be demoted, and a
   lost passkey with no second admin needs the operator shell to recover.

### 3.8 Email (Postmark recommended)

Postmark is recommended: transactional-only sending (good inbox placement for verification codes),
SMTP and webhooks the code already supports (`EMAIL_PROVIDER=postmark`). Free developer plan:
100 emails/month (enough for staging). Basic: $15/month for 10,000 emails (postmarkapp.com/pricing,
read 2026-12-07).

1. Create a Postmark **server** per environment and a **transactional message stream**.
2. Add the sending domain and publish the DNS records Postmark shows:
   - **DKIM**: the `TXT` record at `<selector>._domainkey.<domain>`;
   - **Return-Path**: a `CNAME` (e.g. `pm-bounces.<domain>` → `pm.mtasv.net`) for SPF alignment;
   - **DMARC**: `TXT` at `_dmarc.<domain>`, start with `v=DMARC1; p=none; rua=mailto:<monitored inbox>`
     and move to `p=quarantine` once reports are clean.
3. API, staff API and worker: `EMAIL_BACKEND=smtp`, `SMTP_HOST=smtp.postmarkapp.com`,
   `SMTP_PORT=587`, `SMTP_STARTTLS=true`, `SMTP_USERNAME`/`SMTP_PASSWORD` = the server API token,
   `EMAIL_FROM="UniBridge <no-reply@<domain>>"`, `EMAIL_PROVIDER=postmark`,
   `EMAIL_PROVIDER_SERVER_ID=<server id>`, `EMAIL_MESSAGE_STREAM=<stream id>`.
4. Webhooks (bounces, spam complaints): in Postmark, add a webhook to
   `https://<site>/api/v1/email/events/postmark` with HTTP basic auth equal to
   `EMAIL_WEBHOOK_CREDENTIALS` (`user:password`). Set `EMAIL_WEBHOOK_ALLOWED_NETWORKS` to
   Postmark's published webhook IP ranges.
5. Check the configuration without sending: `python -m app.scripts.check_email_config`. Then follow
   the live tests in `UNIBRIDGE_EMAIL_OPERATIONS_RUNBOOK.md` (Gmail and Outlook inboxes, a bounce,
   a complaint) before inviting anyone.

### 3.9 The university directory

The deployed directory starts empty; only official data is published, and only after staff
review. The full procedure (source, checksums, staff-tool import, sample check, review, publish,
rollback) and the results of the local rehearsal are in `UNIBRIDGE_DIRECTORY_IMPORT.md`.
Imports on a deployed database are done in the staff tools (Admin → Directory → Imports): the
command-line importer is refused there by design.

School email domains are approved one by one by an administrator, with institution-authored
evidence. Verification stays unavailable at a school until its domain and the domain's link to
the institution are approved. The pilot packet and the exact steps: `UNIBRIDGE_PILOT_DOMAIN_UTA.md`.

### 3.10 Proxy and client address (verify in staging)

Rate limits key on the visitor's address, which the web tier forwards with the shared secret. How
the host's edge sets `X-Forwarded-For` decides whether a visitor can forge it, so test it on
staging before launch. Sign-in allows 30 attempts per address per 15 minutes; send 31 failed
attempts, each with a different forged address and a different (non-existent) email:

```bash
for i in $(seq 1 31); do
  curl -s -o /dev/null -w "%{http_code}\n" https://<staging site>/api/v1/auth/login \
    -H "Origin: https://<staging site>" -H "Content-Type: application/json" \
    -H "X-Forwarded-For: 203.0.113.$i" \
    -d "{\"email\":\"nobody-$i@example.com\",\"password\":\"not-the-password-$i\"}"
done | sort | uniq -c
```

- **30 × 401, then 1 × 429:** the real address is used. Leave `TRUSTED_PROXY_HOPS` unset.
- **31 × 401:** the forged addresses are trusted. Set `TRUSTED_PROXY_HOPS=1` on the web service,
  redeploy, wait 15 minutes and repeat until you get the 429.

Your own address can't sign in on staging for 15 minutes afterwards.

## 4. Environment variable reference

### Web (`unibridge-web`), set before the build

| Variable | Required | Value |
| --- | --- | --- |
| `ENVIRONMENT` | yes | `production` or `staging` (turns on the checks below) |
| `API_PROXY_TARGET` | yes | `http://<public API private host>:<port>` |
| `STAFF_API_PROXY_TARGET` | yes | `http://<staff API private host>:<port>` (must differ) |
| `API_INTERNAL_URL` | yes | same as `API_PROXY_TARGET` |
| `NEXT_PUBLIC_SITE_URL` | yes | `https://<site>` |
| `NEXT_PUBLIC_SUPPORT_EMAIL` | yes | a monitored inbox |
| `API_PROXY_SECRET` | yes | = the APIs' `PROXY_SHARED_SECRET` (32+ chars) |
| `TRUSTED_PROXY_HOPS` | after §3.10 | proxies that append to `X-Forwarded-For` |
| `NODE_VERSION` | Render | `24` |

### APIs and worker

Required in staging/production (the process refuses to start without them):

| Variable | Public API | Staff API | Worker | Notes |
| --- | --- | --- | --- | --- |
| `ENVIRONMENT` | ✓ | ✓ | ✓ | `production` / `staging` |
| `SERVICE` | `public` | `staff` | `worker` | |
| `DATABASE_URL` | app role | staff role | app role | §3.4 |
| `MAILER_DATABASE_URL` | – | – | mailer role | worker only |
| `SECRET_KEY` | ✓ | ✓ | ✓ | same value everywhere |
| `PROXY_SHARED_SECRET` | ✓ | ✓ | ✓ | = web `API_PROXY_SECRET` |
| `EMAIL_ENCRYPTION_KEYS`, `EMAIL_SUPPRESSION_KEYS` | ✓ | ✓ | ✓ | same values everywhere |
| `STAFF_ATTESTATION_KEYS` | – | ✓ | – | staff only |
| `STAFF_ORIGINS`, `STAFF_RP_ID` | – | ✓ | – | `https://<site>`; `<site domain>` |
| `EMAIL_BACKEND=smtp` + `SMTP_STARTTLS=true` (or `SMTP_SSL`) | ✓ | ✓ | ✓ | |
| `EMAIL_FROM`, `SUPPORT_EMAIL` | ✓ | ✓ | ✓ | real domain and inbox |
| `EMAIL_PROVIDER=postmark` + `EMAIL_PROVIDER_SERVER_ID` + `EMAIL_WEBHOOK_CREDENTIALS` | ✓ | | ✓ | with Postmark |
| `FRONTEND_URL` | ✓ | ✓ | ✓ | `https://<site>`; every emailed link uses it |
| `CORS_ORIGINS` | ✓ | ✓ | ✓ | `https://<site>`, no wildcards |
| `ALLOWED_HOSTS` | ✓ | ✓ | ✓ | the service's private host name (no `*`) |
| `RUN_EMAIL_WORKER=false` | ✓ | ✓ | | |

Must **not** be set in staging/production: `ENABLE_DEV_ENDPOINTS`, `EMAIL_RETAIN_SENT_BODIES`,
`COOKIE_SECURE=false`, `DATABASE_ROLE`, `STAFF_ATTESTATION_KEYS` (outside the staff API),
`MAILER_DATABASE_URL` (outside the worker).

Optional tuning (defaults in brackets): `LOG_LEVEL` [INFO], `LOG_JSON` [true], `DB_POOL_SIZE` [10],
`DB_MAX_OVERFLOW` [10], `PASSWORD_HASH_CONCURRENCY` [4], `SMTP_TIMEOUT_SECONDS` [15],
`EMAIL_MAX_ATTEMPTS` [6], `EMAIL_WORKER_POLL_SECONDS` [2], `EMAIL_MESSAGE_STREAM` [outbound],
`EMAIL_WEBHOOK_ALLOWED_NETWORKS`, `SESSION_IDLE_DAYS` [14], `SESSION_ABSOLUTE_DAYS` [30],
`STAFF_SESSION_HOURS` [8], `RETENTION_PURGE_ENABLED` [false, see the runbook],
`RECOMMENDATIONS_REQUIRE_VERIFIED` [true; keep it], `VERIFICATION_FORCE_PAUSED` [false],
`MAX_REQUEST_BODY_BYTES` [65536], `ENABLE_API_DOCS` [off when deployed]. The complete list with
every default is `backend/app/core/config.py`.

## 5. Releasing a new version

1. **CI green** on the commit (all five required checks on `main`).
2. **Staging first:** deploy the same commit to staging, run the staging checklist (readiness
   report §9).
3. **Back up:** note the point-in-time recovery timestamp, or take a logical backup
   (runbook §3).
4. **Migrate** (only if the release adds a migration) from the operator shell, as in §3.3 step 4:
   `alembic upgrade head`, then `alembic current`. Migrations are additive and each runs in a
   transaction; the previous API version keeps working on the new schema.
5. **Deploy** public API → staff API → worker → web (the web tier depends on the API contract).
6. **Smoke test** (§3.6 health, then sign in, open a university, send a message between two test
   accounts, open `/admin` as staff).
7. **Rollback** if anything fails: redeploy the previous version of the failing service from its
   deploy history. Database changes are never rolled back by hand; see runbook §5.

Never enable auto-deploy or a `preDeployCommand` that holds the migration credential.
