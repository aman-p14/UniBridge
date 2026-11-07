# UniBridge Deployment Readiness

**Date:** 2026-10-22 · **Status: nothing has been deployed.** No hosting, database, email or monitoring service has been provisioned or connected. This document says what a deployment needs and how to run it safely. Every value shown is a placeholder: no credentials exist yet.

**Companion documents:**
- `UNIBRIDGE_MASTER_AUDIT_REPORT.md`: what was verified;
- `UNIBRIDGE_PRIVATE_BETA_CHECKLIST.md`: what must happen before students are invited;
- `UNIBRIDGE_LOCAL_SETUP.md`: the local runbook.

---

## 1. Hosting components

```text
Browser ──https──▶ Web: Next.js 16 (Node 24) ──https──▶ API: FastAPI (Python 3.12+, `python -m app`)
                     proxy.ts forwards /api/v1/*            │  in-process email worker + maintenance
                     + client IP + shared secret            ▼
                                                PostgreSQL 15+ (developed on 18) with pg_trgm
                                                            │
                                                SMTP provider (TLS) ◀── email outbox (encrypted)
```

| Component | Requirement | Notes |
| --- | --- | --- |
| **Web** | Node 24 (`frontend/.nvmrc`); `npm ci && npm run build && npm start`, or a Next.js host such as Vercel | Browsers talk **only** to this origin. Cookies are first-party; no third-party cookies, CORS or WebSockets in the browser |
| **API** | Python ≥ 3.12, `pip install -r requirements.txt`, started with **`python -m app --host 0.0.0.0 --port 8000 --workers N`** | Never start it with plain `uvicorn`: `python -m app` sets the 75 s keep-alive the proxy needs (§10). Reachable from the web tier; it doesn't have to be public |
| **Database** | PostgreSQL 15+ (managed, with automated backups and point-in-time recovery); the `pg_trgm` extension | Migration `0001` runs `CREATE EXTENSION IF NOT EXISTS pg_trgm`: either the migration role may create it, or create it once as an administrator first |
| **Email** | An SMTP provider with TLS (STARTTLS on 587 or implicit TLS on 465) and a verified sending domain (SPF, DKIM, DMARC) | Needed for registration, password reset, email change, university verification and notifications |
| **Background work** | The email worker and maintenance run inside each API process (`RUN_EMAIL_WORKER=true`), or as a separate process (`python -m app.workers.email_worker`, with `RUN_EMAIL_WORKER=false` on the API) | Several copies are safe: rows are claimed with `FOR UPDATE SKIP LOCKED` and a 5-minute lease; maintenance jobs are idempotent |
| **TLS** | HTTPS on the web origin (and on the API if it's reachable over a network) | Production cookies use the `__Host-` prefix and `Secure`; both servers send HSTS in production |

Not needed: Redis, queues, search engines, object storage (there are no uploads) or WebSockets. Rate limits, sessions, the outbox and search all live in PostgreSQL.

## 2. Production configuration

The API **refuses to start** in production when any of these is wrong. These are the D39 checks, extended in this audit and covered by `backend/tests/test_config.py`:

| Setting | Must be |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `SECRET_KEY` | Random, ≥ 32 characters, not the development default |
| `PROXY_SHARED_SECRET` | Random, ≥ 32 characters; equal to the web's `API_PROXY_SECRET` |
| `ALLOWED_HOSTS` | The API host name(s) as the web tier calls them (no `*`) |
| `CORS_ORIGINS` | The web origin(s), e.g. `https://app.example.org` (no wildcards) |
| `FRONTEND_URL` | The `https://` web address; every emailed link is built from it |
| `EMAIL_BACKEND` | `smtp`, with `SMTP_STARTTLS=true` or `SMTP_SSL=true` |
| `EMAIL_FROM` | An address at your verified sending domain |
| `SUPPORT_EMAIL` | A real, monitored inbox: suspended members and moderation emails show it |
| `ENABLE_DEV_ENDPOINTS`, `EMAIL_RETAIN_SENT_BODIES`, `COOKIE_SECURE=false` | Not set |

Defaults that change automatically in production:
- interactive API docs are off unless `ENABLE_API_DOCS=true`;
- cookies are `Secure` with the `__Host-` prefix;
- sent email bodies are scrubbed;
- `Strict-Transport-Security` is sent by both servers.

**Settings the API can't check (verify them by hand):**
- **The web tier's `API_PROXY_SECRET`.** If it's missing, every visitor is rate-limited as the web server's single IP address. Ten registrations an hour for the whole site would then lock out legitimate users.
- **The client IP the web tier forwards.** `proxy.ts` takes the first `X-Forwarded-For` hop. That is correct where the edge overwrites the header (Vercel and most managed hosts). Behind a proxy that *appends* to it, clients could spoof their address and slip past the rate limits.
- **`API_PROXY_TARGET` and `API_INTERNAL_URL`** must point at the API, and must be set before `npm run build`.
- **`RECOMMENDATIONS_REQUIRE_VERIFIED`** should stay `true` (the default) in production.

## 3. Environment variables

**API** (complete list in `backend/app/core/config.py`; example in `backend/.env.example`):

```bash
ENVIRONMENT=production
LOG_LEVEL=INFO
LOG_JSON=true
DATABASE_URL=postgresql+asyncpg://<user>:<password>@<host>:5432/<db>   # TLS: add ?ssl=require
DB_POOL_SIZE=10            # per process; keep (POOL_SIZE + DB_MAX_OVERFLOW) × processes below the server's max_connections
DB_MAX_OVERFLOW=10
SECRET_KEY=<random 48+ chars>
PROXY_SHARED_SECRET=<random 48+ chars>
FRONTEND_URL=https://<web host>
CORS_ORIGINS=https://<web host>
ALLOWED_HOSTS=<api host>
EMAIL_BACKEND=smtp
EMAIL_FROM="UniBridge <no-reply@<your domain>>"
SMTP_HOST=<provider host>
SMTP_PORT=587
SMTP_USERNAME=<provider user>
SMTP_PASSWORD=<provider secret>
SMTP_STARTTLS=true
SUPPORT_EMAIL=support@<your domain>
RUN_EMAIL_WORKER=true      # or false + a separate `python -m app.workers.email_worker`
RETENTION_PURGE_ENABLED=false   # see §9 before enabling
```

**Web** (`frontend/.env.example`; set before the build):

```bash
API_PROXY_TARGET=https://<api host>       # where /api/v1/* is forwarded
API_INTERNAL_URL=https://<api host>       # server-side fetches of public data (no cookies)
NEXT_PUBLIC_SITE_URL=https://<web host>
API_PROXY_SECRET=<same value as PROXY_SHARED_SECRET>
```

## 4. Secrets

- Generate each secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Use different values for `SECRET_KEY` and `PROXY_SHARED_SECRET`, and different values per environment.
- Store them only in the host's secret manager. Never in the repository, `.env.example`, build logs or tickets. `.gitignore` excludes `.env` and `.env.*` (except the examples); this audit found no secrets among the files a commit would include.
- **What each secret protects:**
  - `SECRET_KEY` keys token hashing, the HMACs for institutional email addresses and sanctioned identifiers, and the outbox encryption.
  - `PROXY_SHARED_SECRET` makes the client-IP header trustworthy.
  - The database and SMTP passwords protect those services.
- **Rotation:**
  - `PROXY_SHARED_SECRET`: set the new value on both tiers and redeploy the web tier and the API together. Requests in between are rate-limited by peer address only.
  - `SECRET_KEY`: rotating it invalidates pending email links and pending outbox content, and changes the HMACs used to recognise sanctioned members and verified addresses. Treat it as a planned migration, not routine rotation, and document a procedure before beta.
  - Database and SMTP passwords: rotate at the provider, update the secret, restart.

## 5. Database provisioning

1. Create a managed PostgreSQL 15+ instance with automated daily backups, point-in-time recovery, encryption at rest and TLS.
2. Create a database and an application role that owns its schema. Create `pg_trgm` once if the role can't: `CREATE EXTENSION IF NOT EXISTS pg_trgm;`.
3. Size connections: `(DB_POOL_SIZE + DB_MAX_OVERFLOW) × API processes` (plus any separate worker) must stay below `max_connections`. Measured: one process peaks at 20 connections under 200 concurrent requests and settles back to 10.
4. Load the catalog, never demo accounts: `python -m app.scripts.seed` **without** `--demo`. The seed refuses `--demo` in production. **Note:** the seeded universities, majors and courses (10 Texas universities) are themselves marked `demo_seed` and shown as "Demo data, not yet verified against official sources". Before real students use the site, verify the entries for the beta universities against official sources and record `data_source`/`source_url` (beta checklist).
5. Create the first admin from a trusted shell, after that person registers and confirms their email: `python -m app.scripts.create_admin --email <address>`.

## 6. Migration deployment

The migrations are linear (`0001` → `0005`), hand-written and reviewed. 0002–0005 only add columns, tables, constraints, indexes and triggers, or rename two answer columns. 0004 and 0005 check existing rows first and stop, changing nothing, if any would violate the new rules.

For each release:
1. **Back up first:** take an on-demand snapshot (or note the point-in-time recovery timestamp).
2. Run `alembic upgrade head` from a one-off job with the production `DATABASE_URL`, **before** the new API version starts. Each migration runs in a transaction.
3. Check: `alembic current` prints the new head; `/api/v1/health` reports `ok`.
4. Deploy the API, then the web tier. The web tier depends on the API contract in `frontend/openapi.json`, so the API ships first.

Never run `alembic downgrade` against production data without a fresh backup. Downgrades refuse to run while they would lose data (for example, 0005 while helpful votes exist).

## 7. Production email

1. Choose an SMTP provider and verify the sending domain: SPF, DKIM, and a DMARC policy.
2. Set `EMAIL_BACKEND=smtp`, the host and port, the credentials, and `SMTP_STARTTLS=true` (port 587) or `SMTP_SSL=true` (port 465), plus `EMAIL_FROM` and `SUPPORT_EMAIL`.
3. **Test before inviting anyone:** register with a real inbox you control at Gmail and at Outlook, then confirm that verification, password reset and university-verification emails arrive outside spam and their links open the production site.
4. **Behaviour:**
   - Emails go through the encrypted outbox.
   - Failures retry with backoff up to `EMAIL_MAX_ATTEMPTS` (6), then are marked failed.
   - The recipient never appears in error text.
   - Addresses and content are scrubbed once a message is sent or failed, and rows are deleted after 14 days.
   - These behaviours are tested in `tests/test_email_worker.py`.
5. **Monitor `email_failed` log events.** A run of them means delivery is down, and nobody can register or reset a password.

## 8. Backup and restore

- **Backups:** the provider's automated daily backups plus point-in-time recovery, with at least 7 days retained. Before every migration, take an on-demand snapshot. A weekly logical backup is optional: `pg_dump --format=custom --no-owner "$DATABASE_URL" > unibridge-<date>.dump`.
- **Restore drill (do one before the beta):**
  1. Restore the latest backup into a new, separate database: `pg_restore --no-owner -d <scratch db> unibridge-<date>.dump`, or the provider's "restore to new instance".
  2. Point a staging API at it.
  3. Check `alembic current`, `/api/v1/health`, sign-in with a test account, and row counts against production.
  4. Record how long it took. That is your real recovery time.
- **Privacy:** backups contain personal data. Restrict access, encrypt them, and document the erasure horizon. An account deleted today survives in backups until they expire (`docs/architecture.md` §12).

## 9. Data retention

| Job | What it does | When |
| --- | --- | --- |
| Maintenance (always on) | Deletes expired sessions (and revoked ones after 7 days), expired tokens, old rate-limit windows, and finished outbox rows after 14 days | Every 10 minutes in each worker |
| Retention (`app/services/retention.py`) | Report evidence 12 months after the report closed (kept while the member has another open report). Text of questions and answers deleted by their authors 30+ days ago (kept while reported) | Every 10 minutes, **as a dry run** that only logs counts until `RETENTION_PURGE_ENABLED=true` |

To enable it:
1. Run `python -m app.scripts.retention` against production. It's a dry run that prints counts and changes nothing.
2. Have the counts reviewed by whoever owns privacy.
3. Optionally run `--apply` once, by hand.
4. Then set `RETENTION_PURGE_ENABLED=true`.

Each purge writes an ids-only `retention.*` audit entry. Purges can't be undone except by restoring a backup.

## 10. Health checks, logging and monitoring

- **Health checks:**
  - `GET /health` is liveness: no database, use it for restarts.
  - `GET /api/v1/health` is readiness: `200 {"status":"ok","database":"ok"}`, or `503 {"status":"degraded","database":"down"}`. Use it for load-balancer routing.
  - Web: `GET /terms` (a static page) or `/`.
- **Keep-alive:** the API keeps idle connections for 75 s, longer than the proxy's 5 s, which removes a race that caused random 500s (1 in 560 requests in testing). Any other proxy in front of the API needs an idle timeout **shorter** than 75 s.
- **Logs:**
  - With `LOG_JSON=true`, the API logs one JSON line per request (method, path without query string, status, duration, user id, request id), plus events.
  - SQL parameters are hidden; message text, emails and tokens are never logged.
  - Every error response carries a `request_id` that matches the log line, including unexpected 500s since this audit.
  - Keep logs at least 30 days, with restricted access: user ids and request paths are personal data.
- **Monitoring (not built; set up before beta):**
  - error tracking or alerting on `unhandled_error`, `email_failed`, `maintenance_job_failed` and `email_worker_iteration_failed` log events;
  - uptime checks on both health URLs;
  - database CPU, connection and storage alerts;
  - an alert when `/api/v1/health` returns 503.

## 11. Rollback

| Situation | Action |
| --- | --- |
| Bad web release | Redeploy the previous web build (instant on Vercel). The API contract is unchanged |
| Bad API release, no migration | Redeploy the previous API version |
| Bad API release with a migration | Redeploy the previous API version. Every migration so far is additive, so older code keeps working with the new schema (0005 renamed two columns: an API older than 0005 can't run on it, so roll back to the 0005 release, not before). Use `alembic downgrade` only with a fresh backup, and only if the downgrade guard allows it |
| Data damage | Point-in-time restore into a **new** instance, verify it (§8), then switch `DATABASE_URL`. Never overwrite the damaged database before the copy is verified |
| Leaked secret | Rotate it (§4). For a leaked `SECRET_KEY`, also revoke all sessions (`DELETE FROM user_sessions`, which signs everyone out) and accept that pending email links stop working |

## 12. Known operational limitations

1. **No error tracking, alerting or uptime monitoring** is set up (§10). Until it is, failures are only visible in logs.
2. **Single region and a single database.** No read replicas or failover beyond what the managed provider offers.
3. **Messaging uses polling:** every 4 s in an open thread, 15 s in the inbox, 30 s for badges. That's fine for a small beta, but load grows with concurrent open tabs. Real-time delivery isn't built.
4. **Rate limits are stored in PostgreSQL** (an UNLOGGED table). They reset if the database crashes, and they key on the address the web tier forwards (§2).
5. **The Content-Security-Policy allows inline scripts** (`'unsafe-inline'`), which Next.js hydration needs without nonces. XSS protection rests on React's escaping, with no raw-HTML rendering anywhere in the app (verified in this audit).
6. **Not built:**
   - automatic hiding after several reports;
   - nightly metrics snapshots (`metrics_daily`);
   - admin tools for universities and catalog data;
   - email reveal for admins.
7. **Retention purges are off until enabled** (§9).
8. **No staging environment exists.** One with production-like settings should be created for the restore drill and the release checks.
9. **Legal pages (terms, privacy, guidelines) are marked drafts** and haven't had a legal review.
