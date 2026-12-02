#!/usr/bin/env bash
# Next.js servers for the Playwright suite (started by playwright.config.ts):
#   * E2E_WEB_PORT (default 3100): production build talking to the E2E API;
#   * E2E_WEB_PORT + 1: the same build wired to a closed port, for "backend unavailable" tests.
# Both run in this process group, which Playwright stops when the run ends.
set -euo pipefail

cd "$(dirname "$0")/.."
WEB_PORT="${E2E_WEB_PORT:-3100}"
API="http://localhost:${E2E_API_PORT:-8001}"

if [[ "${E2E_SKIP_BUILD:-0}" != "1" ]]; then
  npx next build
fi

STAFF_API="http://localhost:${E2E_STAFF_API_PORT:-8003}"

API_PROXY_TARGET="http://127.0.0.1:9" STAFF_API_PROXY_TARGET="http://127.0.0.1:9" API_INTERNAL_URL="http://127.0.0.1:9" \
  npx next start --port "$((WEB_PORT + 1))" &

API_PROXY_TARGET="$API" STAFF_API_PROXY_TARGET="$STAFF_API" API_INTERNAL_URL="$API" exec npx next start --port "$WEB_PORT"
