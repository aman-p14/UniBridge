#!/usr/bin/env bash
# The staff service for the Playwright suite (security plan, stage C), on the E2E database, after
# e2e/start-api.sh has created and migrated it. It runs as the unibridge_staff database role and
# authenticates staff with passkeys (the browsers use a test-only software passkey). The
# attestation key below is fictional and test-only; it's installed in the E2E database through the
# real CLI, as an operator would install the deployment's key.
set -euo pipefail

cd "$(dirname "$0")/../../backend"
PY=.venv/bin/python
API="http://localhost:${E2E_API_PORT:-8001}"
WEB_ORIGIN="http://localhost:${E2E_WEB_PORT:-3100}"

for _ in $(seq 1 120); do  # the public API migrates the database first
  curl -fsS "$API/api/v1/health" >/dev/null 2>&1 && break
  sleep 1
done

export DATABASE_URL="${E2E_DATABASE_URL:-postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_e2e}"
export ENVIRONMENT=development \
  SERVICE=staff \
  DATABASE_ROLE=unibridge_staff \
  RATE_LIMIT_ENABLED=false \
  RUN_EMAIL_WORKER=false \
  EMAIL_BACKEND=console \
  LOG_JSON=false \
  LOG_LEVEL="${E2E_API_LOG_LEVEL:-WARNING}" \
  FRONTEND_URL="$WEB_ORIGIN" \
  CORS_ORIGINS="$WEB_ORIGIN" \
  STAFF_RP_ID=localhost \
  STAFF_ORIGINS="$WEB_ORIGIN" \
  STAFF_ATTESTATION_KEYS="v1:ZTJlLW9ubHktZmljdGlvbmFsLXN0YWZmLWF0dGVzdGF0aW9uLWtleQ"

# Installed as the migration identity (here the harness login, a member of unibridge_owner).
env -u DATABASE_ROLE "$PY" -m app.scripts.staff_access keys
exec "$PY" -m app --service staff --host 127.0.0.1 --port "${E2E_STAFF_API_PORT:-8003}"
