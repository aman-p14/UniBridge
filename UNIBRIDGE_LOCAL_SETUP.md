# UniBridge: Local Setup Runbook

How to start, test and stop UniBridge on a development machine (macOS). Every command below was run on 2026-10-20 against this repository.

UniBridge runs as three local processes:

```text
Browser ──► Next.js  http://localhost:3000   (frontend/)
              │  proxy.ts forwards /api/v1/* (same-origin cookies)
              ▼
            FastAPI  http://localhost:8000   (backend/; also runs the email worker)
              ▼
            PostgreSQL localhost:5432        (database "unibridge")
```

---

## 1. Required software

| Software | Version | Check | Notes |
| --- | --- | --- | --- |
| Python | 3.12+ (tested 3.13.16) | `python3 --version` | Backend virtualenv lives in `backend/.venv` |
| PostgreSQL | 15+ (tested 18.6, Homebrew `postgresql@18`) | `pg_isready -h localhost` | The first migration creates the `pg_trgm` extension |
| Node.js | 22+ (tested 24.22.0, see `frontend/.nvmrc`) | `node --version` | On this machine Node lives in `~/.local/node/bin`, which is **not on the default PATH** (§13) |
| npm | 11+ (tested 11.19.1) | `npm --version` | |
| Google Chrome | any recent | — | Only for the browser test suite (§11); or install Playwright's Chromium instead |

Pinned library versions: `backend/requirements*.txt` and `frontend/package-lock.json`.

## 2. Environment variables

### Backend: `backend/.env`

Create it once from the template, then edit `SECRET_KEY`:

```bash
cd ~/Documents/UniBridge/backend
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as SECRET_KEY
```

| Variable | Local value | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `production` refuses insecure settings at startup |
| `DATABASE_URL` | `postgresql+asyncpg://unibridge:<password>@localhost:5432/unibridge` | Development database |
| `TEST_DATABASE_URL` | `…/unibridge_test` | Used by `pytest` |
| `SECRET_KEY` | random, 32+ characters | Signs and encrypts tokens and email bodies at rest |
| `FRONTEND_URL` | `http://localhost:3000` | The **only** origin used in emailed links |
| `CORS_ORIGINS` | `http://localhost:3000` | Allowed browser origins (comma-separated) |
| `ENABLE_DEV_ENDPOINTS` | `true` | Exposes `GET /api/v1/dev/outbox` (read sent emails). Only honoured in development and test |
| `EMAIL_BACKEND` | `console` | Nothing is sent; the API terminal logs a masked recipient and subject only (read the email from the dev outbox) |
| `RUN_EMAIL_WORKER` | `true` | Runs the outbox worker inside the API process |
| `RECOMMENDATIONS_REQUIRE_VERIFIED` | `false` | Lets the self-reported demo students appear in recommendations |
| `LOG_LEVEL`, `LOG_JSON` | `INFO`, `false` | Readable logs |
| `ALLOWED_HOSTS`, `PROXY_SHARED_SECRET`, `COOKIE_SECURE` | unset locally | Required in production (see `.env.example`) |

Never commit `.env`; it is git-ignored.

### Frontend: `frontend/.env.local` (optional)

The defaults already point at the local API. Copy only if you need different values:

```bash
cd ~/Documents/UniBridge/frontend && cp .env.example .env.local
```

| Variable | Default | Purpose |
| --- | --- | --- |
| `API_PROXY_TARGET` | `http://localhost:8000` | Where `proxy.ts` forwards `/api/v1/*` |
| `API_INTERNAL_URL` | `http://localhost:8000` | Server-side fetches for public pages |
| `NEXT_PUBLIC_SITE_URL` | `http://localhost:3000` | Metadata base URL (the only variable exposed to the browser) |
| `API_PROXY_SECRET` | unset | Must equal the API's `PROXY_SHARED_SECRET`; production only |

## 3. Start PostgreSQL

```bash
brew services start postgresql@18      # once; it then starts at login
pg_isready -h localhost -p 5432        # -> "accepting connections"
```

## 4. Create the role and databases (first time only)

```bash
psql -d postgres -c "CREATE ROLE unibridge LOGIN PASSWORD 'unibridge' CREATEDB;"
createdb -O unibridge unibridge        # development
createdb -O unibridge unibridge_test   # pytest (also created automatically if missing)
```

Use your own password if you prefer; it must match the URLs in `backend/.env`. The browser test suite creates its own `unibridge_e2e` database automatically (§11).

## 5. Install dependencies and run migrations

```bash
cd ~/Documents/UniBridge/backend
python3 -m venv .venv                  # first time only
source .venv/bin/activate
pip install -r requirements-dev.txt    # first time / after requirements change
alembic upgrade head                   # schema
alembic current                        # -> 0009 (head)
# Set up before connections, safety, messaging or Q&A shipped? Run `alembic upgrade head` once:
# 0002-0005 add columns, tables, constraints, indexes and triggers and rename two answer columns
# (no rows are changed). 0004 and 0005 first check existing rows and stop with an explanation,
# changing nothing, if any would violate the new rules.
# Upgrading an existing database from 0005 (D2)? 0006-0009 keep every domain and verification but
# mark them unreviewed, so verification badges disappear until you re-run the seed once:
#   python -m app.scripts.seed          # approves the demo domains as marked fixtures
# A pre-D2 verification is trusted again only if it passes the D2 checks (unexpired, unique, ...);
# otherwise verify that address again.
```

```bash
cd ~/Documents/UniBridge/frontend
export PATH="$HOME/.local/node/bin:$PATH"
npm ci                                 # first time / after package-lock changes
```

## 6. Seed data

```bash
cd ~/Documents/UniBridge/backend && source .venv/bin/activate
python -m app.scripts.seed --demo
```

Safe to re-run: existing rows are skipped. It loads 10 universities, 29 majors, 25 courses, 30 interests and 35 skills, all labelled "Demo data, not yet verified against official sources" in the UI. `--demo` also creates 4 demo accounts, labelled "Demo account", with self-reported memberships. `--demo` is refused in production.

| Demo account | University | Password |
| --- | --- | --- |
| `demo.maya@example.com` | UT Dallas, Computer Science | `demo-password-123` |
| `demo.jordan@example.com` | UT Dallas, Software Engineering | `demo-password-123` |
| `demo.priya@example.com` | UT Arlington, Computer Science | `demo-password-123` |
| `demo.sam@example.com` | UT Arlington, alumni | `demo-password-123` |

## 6b. Staff accounts for moderation (optional)

Moderation lives at `/admin`. Nobody is staff by default and there is no admin sign-up. To try it
locally, register a normal account in the app, confirm its email, then from `backend/`:

```bash
source .venv/bin/activate
python -m app.scripts.create_admin --email you@example.com                 # administrator
python -m app.scripts.create_admin --email helper@example.com --role moderator
python -m app.scripts.create_admin --email helper@example.com --role user  # revoke later
python -m app.scripts.create_admin --list
```

The command only changes the role of an existing verified account, asks for confirmation, never
prints credentials, and is recorded in the audit log. Reload the browser afterwards; the account
menu then shows **Moderation**.

## 7. Start the backend (terminal 1)

```bash
cd ~/Documents/UniBridge/backend && source .venv/bin/activate
python -m app --reload                 # http://localhost:8000, API docs at /docs
```

Start the API with `python -m app` (not `uvicorn` directly). It applies a 75 s keep-alive: with uvicorn's default of 5 s, the API and the Next.js proxy (whose idle sockets also close after 5 s) race to close idle connections, and a proxied request then occasionally fails with `ECONNRESET` (1 in 560 in a deliberately adversarial test, 0 in 1,120 with 75 s), which shows up as a random "Something went wrong on our side".

Check it:

```bash
curl -s http://localhost:8000/api/v1/health   # {"status":"ok","database":"ok"}
```

The startup log should show `email_worker_started_in_process` and `Application startup complete.` Lines from the logger `uvicorn.error` are ordinary INFO lines.

## 8. Start the frontend (terminal 2)

```bash
cd ~/Documents/UniBridge/frontend
export PATH="$HOME/.local/node/bin:$PATH"
npm run dev                            # http://localhost:3000
```

Open <http://localhost:3000>. For a production-like run: `npm run build && npm start`.

## 9. Email in development

Nothing is sent. Every email (verification links, reset links, institutional codes, security notices)
is queued encrypted, and:

- terminal 1 logs `email_console_delivery` with a masked recipient and the subject only. Since D4e,
  bodies (codes and links) never go to logs;
- the email itself is readable from the API port. The web proxy deliberately refuses
  `/api/v1/dev/*`, so use port 8000:

```bash
curl -s "http://localhost:8000/api/v1/dev/outbox?to=you@example.com&limit=5" | python3 -m json.tool
```

Links point at `FRONTEND_URL`. Single-use tokens are in the URL fragment (`/verify-email#token=…`); open the full link in the browser.

## 10. Automated tests

```bash
# Backend: 437 tests against unibridge_test (never the development DB) + lint/format + migration drift
cd ~/Documents/UniBridge/backend && source .venv/bin/activate
python -m pytest
ruff check app tests && ruff format --check app tests
alembic check                          # "No new upgrade operations detected."

# Frontend: lint, types, unit tests (Vitest), production build
cd ~/Documents/UniBridge/frontend && export PATH="$HOME/.local/node/bin:$PATH"
npm run lint
npx next typegen && npm run typecheck  # typegen creates route types (PageProps) for new routes
npm test
npm run build
```

## 11. Browser end-to-end tests (Playwright)

```bash
cd ~/Documents/UniBridge/frontend && export PATH="$HOME/.local/node/bin:$PATH"
npm run e2e                            # about 4 minutes plus the build (63 tests, Chrome)
E2E_SKIP_BUILD=1 npm run e2e           # reuse the last `next build`
npx playwright show-report             # HTML report (playwright-report/)

# Cross-browser smoke: the platform, Q&A, registration and security journeys
npx playwright install firefox         # once
npm run e2e:cross                      # Firefox (desktop) + phone emulation (Pixel 7 in Chrome)
npm run e2e:webkit                     # WebKit desktop + iPhone emulation: needs macOS 15+ for
                                       # Playwright's current WebKit (`npx playwright install webkit`)
```

These are browser engines and viewport emulation, not real devices or the Safari app; real Safari,
iPhone and Android checks are in the manual test plan (BRW-01–03).

The suite (`frontend/e2e/`, config `frontend/playwright.config.ts`) starts **its own** servers and never touches your development setup:

| Process | Port | Details |
| --- | --- | --- |
| API | 8001 | `e2e/start-api.sh`: database `unibridge_e2e`, created, migrated and seeded on demand. It refuses to run against `unibridge`. Dev endpoints on (to read emails), rate limits **off** (every test registers accounts from one IP) |
| Web | 3100 | `e2e/start-web.sh`: production build pointed at port 8001 |
| Web (offline) | 3101 | Same build pointed at a closed port, for "backend unavailable" tests |

The suite uses your installed Google Chrome. To use Playwright's bundled browser instead: `npx playwright install chromium`, then `E2E_BROWSER_CHANNEL=chromium npm run e2e`. Override ports or the database with `E2E_API_PORT`, `E2E_WEB_PORT`, `E2E_DATABASE_URL`. `E2E_API_LOG_LEVEL=INFO` shows full API logs. Tests use disposable accounts (`e2e.*@example.com`) and only read the demo accounts. `unibridge_e2e` grows over runs and can be dropped at any time (`dropdb -h localhost -U unibridge unibridge_e2e`).

## 11b. Data retention (dry run)

```bash
cd ~/Documents/UniBridge/backend && source .venv/bin/activate
python -m app.scripts.retention        # prints how many rows are due; changes nothing
```

Retention (`docs/architecture.md` §12) deletes report evidence 12 months after a report closed and
the text of questions and answers deleted 30+ days ago. The worker only logs counts until
`RETENTION_PURGE_ENABLED=true`. Never use `--apply` or enable it on a database with real people's
data without approval; to try it, use a scratch copy (manual test plan RET-02).

## 12. Stopping services safely

- **Backend and frontend:** press `Ctrl-C` in each terminal. Uvicorn finishes in-flight requests, cancels the email worker, and closes database connections (`Application shutdown complete.`).
- **Stray processes:** look before you kill anything:
  ```bash
  lsof -nP -iTCP:3000 -iTCP:8000 -sTCP:LISTEN     # who holds the ports?
  ```
  Then stop that PID with `kill <pid>` (a plain SIGTERM, which shuts down gracefully).
- **PostgreSQL:** usually leave it running. To stop it: `brew services stop postgresql@18`.
- **The E2E suite** stops its own servers at the end of a run.

## 13. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `command not found: node` / `npm` | Node isn't on the PATH | `export PATH="$HOME/.local/node/bin:$PATH"` (add it to `~/.zshrc` to make it permanent) |
| API: `connection refused` / `/api/v1/health` returns 503 | PostgreSQL isn't running | `brew services start postgresql@18`; `pg_isready -h localhost` |
| API: `password authentication failed for user "unibridge"` | Password in `backend/.env` doesn't match the role | Fix `DATABASE_URL`, or `ALTER ROLE unibridge PASSWORD '…'` |
| API: `relation "users" does not exist` | Migrations not applied | `alembic upgrade head` |
| API: `column connection_requests.removed_at does not exist` (search, profiles and Connections fail) | Database still at `0001` | `alembic upgrade head` (adds migration `0002`) |
| Reporting or `/admin` fails with `relation "report_notes" does not exist` or a CHECK violation | Database older than `0003` | `alembic upgrade head` |
| `alembic upgrade head` stops with "Migration 0004 found rows that violate the new messaging constraints" | Hand-made conversation or message rows that break a messaging rule (nothing was changed) | Review the rows it names; the API never creates such rows |
| `alembic upgrade head` stops with "Migration 0005 found rows that violate the new Q&A constraints" | Hand-made rows: several answers marked helpful on one question, a marked answer without a time or one that is hidden or deleted, or duplicate unread "answered" notifications (nothing was changed) | Review the rows it names; the API never creates such rows |
| `/questions` or a university's Q&A section fails with `column answers.is_accepted does not exist` or `relation "answer_votes" does not exist` | Database older than `0005` | `alembic upgrade head` |
| No **Post question** / **Post answer** form, or "Your account can't post answers right now" | Signed out, email not confirmed, or the account is restricted | Sign in, confirm the email, or reinstate the test account (§6b) |
| No **Helpful** or **Accept this answer** button | It's your own answer (no self-votes), or you didn't ask the question (only the asker accepts) | Use a second test account |
| A question or answer disappeared | Its author deleted it, a moderator hid or removed it, or one of you blocked the other | Staff can restore it from the report page; authors still see their own hidden posts |
| "You just asked this" when posting | The same title from you within 10 minutes (double submit protection) | Open the existing question from the link, or change the title |
| No **Message** button on a student | You aren't connected (pending isn't enough), the connection was removed, or one of you blocked the other | Connect first (test plan §10). Earlier messages stay readable in **Messages** |
| A conversation says "You're no longer connected" or "This conversation is unavailable" | The connection was removed, or the other member blocked you, was suspended, hidden or deleted their account (deliberately one wording) | Reconnecting reopens the same conversation |
| `/admin` says "You don't have access to moderation" | The account isn't staff (or is restricted) | Grant a role with `create_admin` (§6b), then reload |
| Signing in says "Your account is suspended until …" | A moderator suspended the account (test data) | Reinstate it from `/admin/users/<id>` as staff, or wait for the end date |
| No **Connect** button on a student | The member paused requests, a cool-down is running (7 days after a cancel, 30 after a decline or removal), or the profile isn't visible to you | The card or profile says which, except for hidden profiles (by design). See test plan §10 |
| Directory is empty | No seed data | `python -m app.scripts.seed --demo` |
| Every page says "Something went wrong on our side" / "Universities didn't load" | API not running on `API_PROXY_TARGET` | Start terminal 1; check `curl localhost:8000/health` |
| *Occasional* "Something went wrong on our side"; the web terminal shows `Failed to proxy … read ECONNRESET` | API started with plain `uvicorn` (5 s keep-alive races with the proxy) | Restart it with `python -m app --reload` (§7) |
| `403 forbidden_origin` on every form | Browsing from a host not in `CORS_ORIGINS` (e.g. `127.0.0.1:3000` instead of `localhost:3000`) | Use `http://localhost:3000`, or add the origin to `CORS_ORIGINS` and restart the API |
| `429 rate_limited` while testing | Limits are shared by everyone on localhost: 10 registrations per hour, 10 logins per 15 minutes per email, 3 reset emails per hour per email, 3 university codes per day per address | Wait for the window, or for a local-only session set `RATE_LIMIT_ENABLED=false` in `backend/.env` and restart the API (never outside local testing) |
| Verification link says "invalid or expired" | Used already, expired (48 h), or superseded by a newer link | Request a new link (dashboard banner or Settings → Account) |
| "Verify your email to see members" | Account email not confirmed | Open the link from the dev outbox; people search needs a confirmed email |
| No recommendations | Nobody else is discoverable, or `RECOMMENDATIONS_REQUIRE_VERIFIED=true` with only self-reported demo students | Keep `false` locally; turn on "Show me in student search" for test accounts |
| Port 3000 or 8000 already in use | Another dev server | `lsof -nP -iTCP:3000 -sTCP:LISTEN`, then stop that process, or use `npm run dev -- -p 3001` (and add that origin to `CORS_ORIGINS`/`FRONTEND_URL`) |
| `npm run e2e`: "… is already used, make sure that nothing is running on the port" | A previous run's server is still up | `lsof -nP -iTCP:3100 -iTCP:3101 -iTCP:8001 -sTCP:LISTEN`, then stop it |
| `npm run e2e`: browser not found | Google Chrome not installed | `npx playwright install chromium` and `E2E_BROWSER_CHANNEL=chromium` |
| Typecheck: `Cannot find name 'PageProps'` after adding a route | Route types not generated yet | `npx next typegen` (or run `npm run dev`/`build` once) |
