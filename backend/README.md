# UniBridge API

FastAPI + PostgreSQL backend for UniBridge.

## Requirements

- Python **3.12+** (developed on 3.13)
- PostgreSQL **15+** (developed on 18). The first migration creates the `pg_trgm` extension.

## Setup

```bash
cd backend

# 1. Virtual environment + dependencies (exact, tested versions)
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt  # runtime only: pip install -r requirements.txt

# 2. Database (local PostgreSQL): a role with CREATEDB, plus dev and test databases
psql -d postgres -c "CREATE ROLE unibridge LOGIN PASSWORD 'unibridge' CREATEDB;"
createdb -O unibridge unibridge
createdb -O unibridge unibridge_test

# 3. Configuration
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as SECRET_KEY in .env

# 4. Schema + reference data (+ clearly labelled demo accounts for local development)
alembic upgrade head
python -m app.scripts.seed --demo
```

## Run

```bash
python -m app --reload        # http://localhost:8000 (API docs at /docs outside production)
python -m app --host 0.0.0.0 --port 8000 --workers 2   # production-style (behind the proxy)
```

Always start the API with `python -m app` (`app/__main__.py`), not `uvicorn` directly: it sets a
75 s keep-alive, longer than the Next.js proxy's 5 s idle-socket timeout, so the proxy always
closes idle connections first. With uvicorn's default (also 5 s) the two race and a proxied
request occasionally fails with `ECONNRESET` (HTTP 500 in the browser; 1 in 560 in a deliberately
adversarial test, 0 in 1,120 with 75 s). Apply the same rule behind any other keep-alive proxy.

With `RUN_EMAIL_WORKER=true` (the default), outgoing email is processed in the API process; the
console backend logs only a masked recipient and the subject (read the email from
`GET /api/v1/dev/outbox`). In production, run the worker separately with
`python -m app.workers.email_worker`.

## Staff accounts (moderators and admins)

There is no admin sign-up. Staff roles are granted to an **existing, email-verified** account from
a trusted shell with database access (the command never creates accounts or handles passwords):

```bash
python -m app.scripts.create_admin --email someone@example.com                  # admin
python -m app.scripts.create_admin --email someone@example.com --role moderator
python -m app.scripts.create_admin --email someone@example.com --role user      # revoke
python -m app.scripts.create_admin --list                                       # current staff
```

It asks for confirmation (`--yes` skips it), refuses to demote the last admin, and records a
`change_role` moderation action plus an audit entry. Once an admin exists, roles can also be
changed in the app (`/admin/users/<id>`, admin only, password re-check). Staff use `/admin`.

## Direct messaging

`app/api/v1/messages.py` (`/conversations*`) over `app/services/messaging.py`. Only members of a
live connection can send; blocks, suspensions, moderation and deleted accounts all answer the
generic `unavailable`; history stays readable after a removal or block. Messages are ordered by a
per-conversation `seq`, retries are idempotent (`client_message_id`), and sends serialize with
blocks and removals (pair lock + `FOR KEY SHARE` on the connection). Rules and their reasons:
`docs/architecture.md` D41–D46; endpoints: `docs/api.md`. Message text never reaches logs: the
engine runs with `hide_parameters=True`.

## University Q&A

`app/api/v1/questions.py` (`/questions*`, `/answers*`, `/saved/questions`,
`/profiles/{id}/contributions`) over `app/services/questions.py`. Reading is public; writing needs
a verified, unrestricted account. Blocks hide posts between the pair; hidden and deleted posts
answer 404 (authors still see their own hidden posts). One helpful vote per member and answer
(`answer_votes`), one accepted answer per question (partial unique index, swapped under the
question's row lock). Staff hide, remove and restore posts through
`POST /admin/content/{question|answer}/{id}/actions` or report decisions; every step is audited.
Rules: `docs/architecture.md` D47–D52; endpoints: `docs/api.md`; schema: migration `0005`.

## Data retention

`app/services/retention.py` implements `docs/architecture.md` §12: report evidence is reduced to
non-content metadata 12 months after the report closed (kept while the member has another open
report), and the text of questions and answers deleted 30+ days ago is replaced (kept while
reported). The worker runs it every 10 minutes **as a dry run** (counts in the log) until
`RETENTION_PURGE_ENABLED=true`; `python -m app.scripts.retention` shows what is due, `--apply`
purges after confirmation. Each purge writes an ids-only `retention.*` audit entry.

## Production

`ENVIRONMENT=production` refuses to start with insecure settings (`tests/test_config.py`): a
short or default `SECRET_KEY`, no `PROXY_SHARED_SECRET`, `ALLOWED_HOSTS=*`, wildcard CORS,
insecure cookies, dev endpoints, kept email bodies, email that isn't SMTP over TLS, a `.local`
sender, a non-https `FRONTEND_URL` or the placeholder `SUPPORT_EMAIL`. API docs are off in
production unless `ENABLE_API_DOCS=true`. Full procedure: `../UNIBRIDGE_DEPLOYMENT_READINESS.md`.

## Test & lint

```bash
pytest -q                            # uses TEST_DATABASE_URL (default: unibridge_test)
ruff check app tests && ruff format --check app tests
```

`requirements*.txt` pin the exact versions tested together. Version ranges live in
`pyproject.toml`; regenerate the pins when those ranges change.
