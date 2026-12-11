# UniBridge

[![CI](https://github.com/aman-p14/UniBridge/actions/workflows/ci.yml/badge.svg)](https://github.com/aman-p14/UniBridge/actions/workflows/ci.yml)

**Discover your university. Find your people.**

UniBridge is a full-stack web app that connects prospective students with the students and
alumni of the universities they're considering:

- **Prospective students** explore a university directory, read and ask questions about a
  school, and find current students willing to help.
- **Enrolled students and alumni** build a profile around their courses, major and interests,
  connect with each other and answer questions from people applying.
- **Trust is built in.** A member can verify an affiliation through a one-time code sent to an
  academic email address. It only counts at a domain staff have reviewed with evidence. The
  badge says exactly what was checked ("Verified utdallas.edu email"), and PostgreSQL itself
  enforces who can grant or change that trust.

Built with **FastAPI**, **PostgreSQL**, **Next.js** and **TypeScript**.

> **Status:** implemented and tested locally, with continuous integration on every push. It is
> not deployed and has no real users yet; the screenshots below use fictional demo accounts.

<table>
  <tr>
    <td width="33%"><img src=".github/screenshots/home.webp" alt="Home page: search and a directory of universities"></td>
    <td width="33%"><img src=".github/screenshots/student-profile.webp" alt="A student profile with a verified university email badge, courses and connection actions"></td>
    <td width="33%"><img src=".github/screenshots/university-qa.webp" alt="A question about a university with an accepted answer from a current student"></td>
  </tr>
  <tr>
    <td align="center">University discovery</td>
    <td align="center">Profiles and verified affiliations</td>
    <td align="center">Student-answered Q&amp;A</td>
  </tr>
</table>

## Features

- **University directory**: search and browse schools, majors and courses. The importer loads
  the official IPEDS institution data, and demo data is always labeled as demo in the UI.
- **Profiles and affiliations**: prospective, applied, admitted, enrolled or alumni (with
  transfer students marked), plus major, courses, interests and skills.
- **Academic-email verification**: a one-time code or link sent to a university address, only at
  a domain whose link to that institution staff have approved. Verification can be paused or
  revoked, and expires on a schedule (alumni keep a labeled past verification).
- **Matching and discovery**: student recommendations weighted by shared major, courses,
  interests and academic journey.
- **Connections and direct messaging**:
  - only connected members can message each other;
  - blocking, reporting and account restrictions apply everywhere.
- **University Q&A**: questions, answers, accepted answers, helpful votes and saved items,
  moderated like the rest of the site.
- **Staff tools** (moderators and administrators, signed in with passkeys):
  - reports and moderation actions;
  - email-domain review with evidence;
  - verification controls;
  - directory imports, review and publication.

## Stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, shadcn/ui, TanStack Query, React Hook Form + Zod |
| Backend | Python 3.12+, FastAPI, SQLAlchemy 2 (async), Alembic, Pydantic v2 |
| Database | PostgreSQL 16 or newer (tested on 16 and 18) |
| Auth | Session cookies with CSRF protection; WebAuthn passkeys for staff |
| Tests | pytest, Vitest + Testing Library, Playwright (Chromium, Firefox, WebKit, phone emulation) |
| CI | GitHub Actions: lint, type check, unit and integration tests, build, dependency audit |

## How it fits together

```text
Browser ──► Next.js (frontend/)     proxy.ts routes /api/v1/* by path
              ├──► Public API       FastAPI, DB role unibridge_app
              └──► Staff API        FastAPI, DB role unibridge_staff (/admin, /staff)
Email worker   ──► SMTP provider    delivery as unibridge_mailer, maintenance as unibridge_app
PostgreSQL     ◄── all of the above, each with its own least-privilege role
```

The frontend never talks to the database. The browser only ever calls its own origin, and the
Next.js proxy forwards each request to the right API. Public and staff cookies never cross
between the two services.

## Security design

The database itself enforces the important rules, not just the application code, so a leaked
application credential can't simply rewrite who is trusted.

- **Separate roles.** A non-login role, `unibridge_owner`, owns the schema; migrations run as
  `unibridge_migrator`. Each process connects with a role that has only the privileges it needs
  (`app/db/privileges.py`).
- **Trust decisions need an authenticated administrator.** Approving domains, restoring
  verifications and changing staff roles all pass database triggers. Those triggers require an
  administrator's staff session with a passkey check in the last five minutes.
- **Staff sign in with passkeys** (WebAuthn, via `py_webauthn`).
  - The database accepts a session, step-up or new passkey only with a signature from the staff
    service, so a stolen staff database password alone can't create sessions.
  - Enrollment and recovery are one-time links issued from a trusted shell (see Staff
    accounts, below).
- **Member verification is checked by the database.**
  - The code and link token are derived from a secret no application role can read, and only
    the email worker's role can receive them, for the exact address they were issued to.
  - Attempts are counted in a way that a rolled-back transaction can't undo.
  - A trusted verification can only be recorded in the same transaction that redeemed the code.
- **Deployment state is owner-controlled.** Whether a database is deployed is decided by a row
  only the owner can write. No session setting can switch on test-only behavior in production.
- **A launch gate**, `python -m app.scripts.check_production_data`, compares the live database
  with what the code expects: roles, privileges, function grants, triggers, demo data and keys.
  Any difference fails it.

`backend/tests/test_db_privileges.py` and `backend/tests/test_stage_d_attacks.py` log in as each
real database role and try to get around these rules.

## Repository layout

```text
backend/
  app/            FastAPI apps (main.py public, staff_main.py staff), services, models, workers
  alembic/        migrations (0001-0020)
  db/             roles.sql and database.sql: one-time PostgreSQL setup
  tests/          pytest suite, including the database attack tests
frontend/
  app/            Next.js routes
  components/     UI, grouped by feature
  lib/api/        typed API client generated from the OpenAPI specs
  e2e/            Playwright tests
.github/workflows/ci.yml
```

## Running it locally

You need Python 3.12+, Node.js 22+ and PostgreSQL 16+.

### 1. Database roles (once per PostgreSQL install)

The app expects its database roles to exist. Create them as a PostgreSQL superuser. These
passwords are for local use only.

```bash
psql -d postgres -f backend/db/roles.sql
psql -d postgres -c "CREATE ROLE unibridge LOGIN PASSWORD 'unibridge' CREATEDB;"
psql -d postgres -c "GRANT unibridge_owner, unibridge_app, unibridge_staff, unibridge_mailer,
  unibridge_maintenance, unibridge_migrator TO unibridge;"
createdb -O unibridge unibridge_dev
psql -d unibridge_dev -f backend/db/database.sql
```

### 2. Backend

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env    # then set SECRET_KEY:
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

In `backend/.env`, point `DATABASE_URL` at `unibridge_dev`. Add
`DATABASE_ROLE=unibridge_app`, so that local requests run with the same privileges as
production. Then:

```bash
alembic upgrade head
# A local database is not a deployed one (migrations mark every database deployed until told
# otherwise):
psql -d unibridge_dev -c "SET ROLE unibridge_owner; UPDATE unibridge_deployment SET deployed = false;"
python -m app.scripts.seed --demo     # demo universities and four demo accounts (local only)
python -m app --reload                # public API on http://localhost:8000, docs at /docs
```

Optional: the staff API, for the moderation tools. Generate a signing key and add it to
`backend/.env` as `STAFF_ATTESTATION_KEYS=v1:<key>`. Install it in the database once, then start
the service in a second terminal (the frontend proxies `/admin` and `/staff` API calls to port
8002):

```bash
python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip('='))"
python -m app.scripts.staff_access keys
SERVICE=staff DATABASE_ROLE=unibridge_staff python -m app --port 8002
```

### 3. Frontend

```bash
cd frontend
npm ci
npm run dev                           # http://localhost:3000
```

Nothing is emailed in development. Messages, including verification codes, can be read at
`http://localhost:8000/api/v1/dev/outbox`.

Demo accounts (local only): `demo.maya@example.com`, `demo.jordan@example.com`,
`demo.priya@example.com` and `demo.sam@example.com`, all with password `demo-password-123`.

### Staff accounts

There is no admin sign-up. To make an existing, email-verified account staff, then issue it a
one-time passkey link:

```bash
python -m app.scripts.create_admin --email you@example.com              # administrator
python -m app.scripts.staff_access enroll --email you@example.com       # passkey setup link
```

## Tests

```bash
# Backend: lint, format, then the suite against a disposable unibridge_test database
cd backend
ruff check . && ruff format --check .
TEST_DATABASE_URL=postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_test \
  python -m pytest -q

# Frontend
cd frontend
npm run lint && npx tsc --noEmit -p . && npx vitest run && npx next build
npx playwright test --project=desktop    # end-to-end; starts its own API and database
```

The backend suite builds a fresh schema and runs as the restricted application role. The IPEDS
import tests use 29 rows copied unchanged from the public NCES directory file
(`backend/tests/fixtures/ipeds/hd2023.csv`). Migration
tests check that a migrated database matches the models exactly, including grants, function
bodies and triggers. CI runs the backend suite on PostgreSQL 16 and 18.

## Production deployment (planned, not done)

Everything above runs locally and in CI. Nothing is hosted yet. The intended deployment runs
four processes:

- the public API (`SERVICE=public`, `RUN_EMAIL_WORKER=false`);
- the staff API (`SERVICE=staff`, with its own credential and signing key);
- the email worker (`SERVICE=worker`, `python -m app.workers.email_worker`, with
  `DATABASE_URL` and `MAILER_DATABASE_URL`);
- the Next.js frontend.

In production, settings validation refuses to start a process with insecure or misplaced
configuration. Run the launch gate against each database credential before going live.

## License

Copyright © 2026 Aman Patel. All rights reserved. The source is public for review only; no
license is granted to use, copy, modify or distribute it.
