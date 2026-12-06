import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end suite (`npm run e2e`). Starts its own servers on separate ports, so it never
 * touches the development database or a dev server you have running:
 *   * API  on E2E_API_PORT (8001) with database "unibridge_e2e", reset at the start of every run
 *     (see e2e/start-api.sh);
 *   * web  on E2E_WEB_PORT (3100), a production build (see e2e/start-web.sh);
 *   * web  on E2E_WEB_PORT + 1, wired to a dead API, for failure tests.
 * Uses your installed Google Chrome by default; set E2E_BROWSER_CHANNEL=chromium after
 * `npx playwright install chromium` to use Playwright's bundled browser instead.
 */
const API_PORT = Number(process.env.E2E_API_PORT ?? 8001);
const STAFF_API_PORT = Number(process.env.E2E_STAFF_API_PORT ?? 8003);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3100);
const channel = process.env.E2E_BROWSER_CHANNEL ?? "chrome";
// Every run starts its own servers on a freshly reset E2E database (e2e/start-api.sh), so no run
// sees what an earlier one left. E2E_REUSE_SERVERS=1 reuses running servers (and their data).
const REUSE_SERVERS = process.env.E2E_REUSE_SERVERS === "1";
const RUN_LABEL = process.env.E2E_RUN_LABEL;
// Failure traces per project (and per run label in CI): Playwright empties only the folders of the
// projects it runs, so a WebKit run can't wipe what an earlier Firefox run kept.
const OUTPUT = RUN_LABEL ? `./test-results/${RUN_LABEL}` : "./test-results";
const outputFor = (project: string) => `${OUTPUT}/${project}`;
const GLOBAL_STATE_SPECS =[/verification-switch\.spec\.ts/];
const CROSS_BROWSER_SPECS = [/sign-out\.spec\.ts/, /picker-focus\.spec\.ts/, /platform\.spec\.ts/, /qa\.spec\.ts/, /journey-b-registration\.spec\.ts/, /security\.spec\.ts/, /email-domains\.spec\.ts/, /member-verification\.spec\.ts/, /alumni-lifecycle\.spec\.ts/];

export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  // CI runs Playwright twice; a per-run label keeps the first run's traces and report.
  outputDir: OUTPUT,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  workers: Number(process.env.E2E_WORKERS ?? 2),
  // One retry in CI for transient network resets; Playwright still reports such tests as flaky.
  retries: process.env.CI ? 1 : 0,
  forbidOnly: Boolean(process.env.CI),
  reporter: [["list"], ["html", { open: "never", outputFolder: RUN_LABEL ? `playwright-report/${RUN_LABEL}` : "playwright-report" }]],
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "desktop",
      outputDir: outputFor("desktop"),
      testIgnore: GLOBAL_STATE_SPECS,
      use: { ...devices["Desktop Chrome"], channel: channel === "chromium" ? undefined : channel },
    },
    // Specs that change platform-wide state (the D4c verification switch) run alone, after the
    // rest of the desktop suite, so they can't disturb tests running in parallel.
    {
      name: "desktop-global-state",
      outputDir: outputFor("desktop-global-state"),
      testMatch: GLOBAL_STATE_SPECS,
      dependencies: ["desktop"],
      use: { ...devices["Desktop Chrome"], channel: channel === "chromium" ? undefined : channel },
    },
    // Opt-in cross-browser smoke: the core journeys in Playwright's Firefox build and a Chromium
    // phone emulation (`npm run e2e:cross`, after `npx playwright install firefox`), and in
    // its WebKit build, desktop and iPhone (`npm run e2e:webkit`; Playwright's current WebKit needs
    // macOS 15+, its macOS 14 build fails with "Unknown setting: PushAPIEnabled"). These are
    // browser engines and viewport emulation, not real devices or the Safari app.
    ...(process.env.E2E_CROSS_BROWSER
      ? [
          { name: "firefox", outputDir: outputFor("firefox"), testMatch: CROSS_BROWSER_SPECS, use: { ...devices["Desktop Firefox"] } },
          {
            name: "phone",
            outputDir: outputFor("phone"),
            testMatch: CROSS_BROWSER_SPECS,
            use: { ...devices["Pixel 7"], channel: channel === "chromium" ? undefined : channel },
          },
          { name: "webkit", outputDir: outputFor("webkit"), testMatch: CROSS_BROWSER_SPECS, use: { ...devices["Desktop Safari"] } },
          { name: "iphone", outputDir: outputFor("iphone"), testMatch: CROSS_BROWSER_SPECS, use: { ...devices["iPhone 13"] } },
        ]
      : []),
  ],
  webServer: [
    {
      name: "api",
      command: "bash e2e/start-api.sh",
      url: `http://localhost:${API_PORT}/api/v1/health`,
      reuseExistingServer: REUSE_SERVERS,
      timeout: 120_000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
      stdout: "pipe",
    },
    {
      // Stage C: the staff service (admin and staff routes), behind the same web origin.
      name: "staff-api",
      command: "bash e2e/start-staff-api.sh",
      url: `http://localhost:${STAFF_API_PORT}/health`,
      reuseExistingServer: REUSE_SERVERS,
      timeout: 180_000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
      stdout: "pipe",
    },
    {
      name: "web",
      command: "bash e2e/start-web.sh",
      url: `http://localhost:${WEB_PORT}/terms`,
      reuseExistingServer: REUSE_SERVERS,
      timeout: 300_000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
    },
  ],
});
