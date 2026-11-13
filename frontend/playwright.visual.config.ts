import { defineConfig, devices } from "@playwright/test";

/**
 * Visual-review screenshots (`npm run visual:seed`, then `npm run visual:shots`). Never part of the
 * test suites: it has its own directory, its own ports and its own database, so screenshots for
 * design review show realistic fictional content instead of the security and edge-case data that
 * the E2E suite writes on purpose (XSS payloads, long titles, unique suffixes).
 *
 *   * API on 8002, database "unibridge_visual_review" (created, migrated and seeded by
 *     e2e/start-api.sh, which refuses the development database);
 *   * web on 3200, the same production build the E2E suite uses.
 *
 * Every member it creates is fictional, uses an @visual-review.example address and is flagged as a
 * demo account, so the UI labels them "Demo" exactly as it labels the seeded demo members.
 */
export const VISUAL_API_PORT = 8002;
export const VISUAL_WEB_PORT = 3200;
export const VISUAL_DATABASE = "unibridge_visual_review";
// Local default, as in e2e/start-api.sh (the local development role, not a secret). Override with
// VISUAL_REVIEW_DATABASE_URL; the seed still refuses any database not named unibridge_visual_review.
const DATABASE_URL =
  process.env.VISUAL_REVIEW_DATABASE_URL ?? `postgresql+asyncpg://unibridge:unibridge@localhost:5432/${VISUAL_DATABASE}`;
const ENV = `E2E_API_PORT=${VISUAL_API_PORT} E2E_WEB_PORT=${VISUAL_WEB_PORT} E2E_DATABASE_URL=${DATABASE_URL}`;
const channel = process.env.E2E_BROWSER_CHANNEL ?? "chrome";

// The shared E2E helpers (e2e/support/app.ts) read these ports.
process.env.E2E_API_PORT = String(VISUAL_API_PORT);
process.env.E2E_WEB_PORT = String(VISUAL_WEB_PORT);
process.env.VISUAL_REVIEW_DATABASE_URL = DATABASE_URL;

export default defineConfig({
  testDir: "./visual-review",
  outputDir: "./test-results/visual-review",
  timeout: 900_000,
  expect: { timeout: 15_000 },
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${VISUAL_WEB_PORT}`,
    ...devices["Desktop Chrome"],
    channel: channel === "chromium" ? undefined : channel,
  },
  webServer: [
    {
      name: "visual-api",
      command: `${ENV} bash e2e/start-api.sh`,
      url: `http://localhost:${VISUAL_API_PORT}/api/v1/health`,
      reuseExistingServer: true,
      timeout: 180_000,
    },
    {
      name: "visual-web",
      command: `${ENV} E2E_SKIP_BUILD=1 bash e2e/start-web.sh`,
      url: `http://localhost:${VISUAL_WEB_PORT}`,
      reuseExistingServer: true,
      timeout: 180_000,
    },
  ],
});
