import { EventEmitter } from "node:events";

import type { Page } from "@playwright/test";
import { describe, expect, it, vi } from "vitest";

import { WEBKIT_CANCELLED } from "../e2e/support/cancellations";
import { ErrorLog } from "../e2e/support/error-log";

// The shared E2E error watcher (e2e/support/error-log.ts, fed by e2e/support/browser-errors.ts):
// the main `guard` fixture and every extra window a test opens use these rules.

vi.mock("../e2e/support/diagnostics", () => ({ watchHydration: () => {} }));

const PAGE = "http://localhost:3100/students";
const UNREAD = "http://localhost:3100/api/v1/conversations/unread-count";
const accessControl = (url: string) => `${url.replace(/^http:\//, "")} due to access control checks.`;

describe("the E2E error watcher", () => {
  it("reports a genuine uncaught exception, in every browser", () => {
    for (const browser of ["chromium", "firefox", "webkit"]) {
      const log = new ErrorLog(browser);
      log.pageError("TypeError: Cannot read properties of undefined (reading 'id')", PAGE);
      expect(log.problems()).toEqual([`uncaught: TypeError: Cannot read properties of undefined (reading 'id') @ ${PAGE}`]);
    }
  });

  it("reports console errors and warnings, not other console output", () => {
    const log = new ErrorLog("chromium");
    log.console("error", "Something broke", PAGE);
    log.console("warning", "Each child in a list should have a unique key", PAGE);
    log.console("log", "hello", PAGE);
    log.console("info", "fyi", PAGE);
    expect(log.problems()).toEqual([`console.error: Something broke @ ${PAGE}`, `console.warning: Each child in a list should have a unique key @ ${PAGE}`]);
  });

  it("reports unexpected 4xx and 5xx responses", () => {
    const log = new ErrorLog("chromium");
    for (const status of [401, 403, 404, 500]) log.response(status, "GET", `http://localhost:3100/api/v1/thing-${status}`);
    log.response(200, "GET", "http://localhost:3100/api/v1/ok");
    log.response(302, "GET", "http://localhost:3100/login");
    expect(log.problems()).toEqual([
      "HTTP 401 GET http://localhost:3100/api/v1/thing-401",
      "HTTP 403 GET http://localhost:3100/api/v1/thing-403",
      "HTTP 404 GET http://localhost:3100/api/v1/thing-404",
      "HTTP 500 GET http://localhost:3100/api/v1/thing-500",
    ]);
  });

  it("accepts only the error responses declared for exactly those URLs", () => {
    const log = new ErrorLog("chromium", [/\/api\/v1\/questions\/[^/]+\/report$/]);
    // A signed-out visitor's session checks answer 401 by design.
    log.response(401, "GET", "http://localhost:3100/api/v1/auth/me");
    log.response(401, "GET", "http://localhost:3100/api/v1/staff/me");
    log.response(409, "POST", "http://localhost:3100/api/v1/questions/q1/report");
    // Neighbouring URLs are still errors.
    log.response(401, "GET", "http://localhost:3100/api/v1/auth/me/sessions");
    log.response(409, "POST", "http://localhost:3100/api/v1/questions/q1/answers");
    // A pattern allowed later covers later responses only.
    log.response(404, "GET", "http://localhost:3100/api/v1/gone");
    log.allow(/\/api\/v1\/gone$/);
    log.response(404, "GET", "http://localhost:3100/api/v1/gone");
    expect(log.problems()).toEqual([
      "HTTP 401 GET http://localhost:3100/api/v1/auth/me/sessions",
      "HTTP 409 POST http://localhost:3100/api/v1/questions/q1/answers",
      "HTTP 404 GET http://localhost:3100/api/v1/gone",
    ]);
  });

  it("excuses a WebKit navigation cancellation only with a matching cancelled request", () => {
    const log = new ErrorLog("webkit");
    log.requestFailed(UNREAD, WEBKIT_CANCELLED, `GET ${UNREAD}`, 1_000);
    log.navigated(1_005);
    log.pageError(accessControl(UNREAD), PAGE, 1_010);
    expect(log.problems()).toEqual([]);
    // No evidence for this one: reported.
    const other = "http://localhost:3100/api/v1/notifications/unread-count";
    log.pageError(accessControl(other), PAGE, 1_020);
    expect(log.problems()).toEqual([`uncaught: ${accessControl(other)} @ ${PAGE}`]);
    // Next.js prefetches keep their narrow rule (nothing on record to correlate).
    log.pageError(accessControl("http://localhost:3100/students?_rsc=abc"), PAGE, 1_030);
    expect(log.problems()).toHaveLength(1);
  });

  it("never lets one window's cancellation excuse another window's error", () => {
    const first = new ErrorLog("webkit");
    const second = new ErrorLog("webkit");
    first.requestFailed(UNREAD, WEBKIT_CANCELLED, `GET ${UNREAD}`, 1_000);
    first.navigated(1_005);
    second.navigated(1_005);
    second.pageError(accessControl(UNREAD), PAGE, 1_010);
    expect(first.problems()).toEqual([]);
    expect(second.problems()).toEqual([`uncaught: ${accessControl(UNREAD)} @ ${PAGE}`]);
  });

  it("still reports CORS refusals and connection failures", () => {
    const log = new ErrorLog("webkit");
    log.navigated(1_005);
    log.requestFailed(UNREAD, "Origin http://localhost:3100 is not allowed by Access-Control-Allow-Origin.", `GET ${UNREAD}`, 1_000);
    log.pageError(accessControl(UNREAD), PAGE, 1_010);
    const api = "http://localhost:3100/api/v1/conversations";
    log.requestFailed(api, "Could not connect to the server.", `GET ${api}`, 1_100);
    log.pageError(accessControl(api), PAGE, 1_110);
    log.pageError("TypeError: Load failed", PAGE, 1_120);
    expect(log.problems()).toHaveLength(3);
    // Chrome and Firefox never excuse them.
    for (const browser of ["chromium", "firefox"]) {
      const other = new ErrorLog(browser);
      other.requestFailed(UNREAD, WEBKIT_CANCELLED, `GET ${UNREAD}`, 1_000);
      other.navigated(1_005);
      other.pageError(accessControl(UNREAD), PAGE, 1_010);
      expect(other.problems()).toHaveLength(1);
    }
  });

  it("ignores only the known Firefox advisories", () => {
    const log = new ErrorLog("firefox");
    log.console("warning", "This site appears to use a scroll-linked positioning effect. This may not work well", PAGE);
    log.console("warning", "Scroll anchoring was disabled in a scroll container because of too many consecutive adjustments", PAGE);
    log.console("error", "Loading failed for the <script> with source “http://localhost:3100/_next/x.js”.", PAGE);
    log.console("warning", "The resource at “http://localhost:3100/f.woff2” preloaded with link preload was not used within a few seconds.", PAGE);
    log.console("error", "Firefox can’t establish a connection to the server at ws://localhost:3100/.", PAGE);
    expect(log.problems()).toEqual([`console.error: Firefox can’t establish a connection to the server at ws://localhost:3100/. @ ${PAGE}`]);
  });

  it("tolerates deliberately provoked offline errors only while the scenario lasts", () => {
    const log = new ErrorLog("chromium");
    log.console("error", "TypeError: Failed to fetch", PAGE); // before: reported
    const backOnline = log.tolerate(/ERR_INTERNET_DISCONNECTED|Failed to fetch|NetworkError/);
    log.console("error", "TypeError: Failed to fetch", PAGE);
    log.pageError("TypeError: Failed to fetch", PAGE);
    log.console("error", "Unrelated failure", PAGE); // not covered by the pattern
    log.response(500, "GET", "http://localhost:3100/api/v1/conversations"); // responses aren't tolerated
    backOnline();
    log.pageError("TypeError: Failed to fetch", PAGE); // after: reported
    expect(log.problems()).toEqual([
      `console.error: TypeError: Failed to fetch @ ${PAGE}`,
      `console.error: Unrelated failure @ ${PAGE}`,
      "HTTP 500 GET http://localhost:3100/api/v1/conversations",
      `uncaught: TypeError: Failed to fetch @ ${PAGE}`,
    ]);
  });

  it("reports each problem once however often it is asked", () => {
    const log = new ErrorLog("webkit");
    log.console("error", "Something broke", PAGE);
    log.pageError("Error: boom", PAGE);
    expect(log.problems()).toEqual(log.problems());
    expect(log.problems()).toHaveLength(2);
  });
});

/** Just enough of a Playwright page for the watcher to subscribe to. */
function fakePage(browserName = "webkit") {
  const emitter = new EventEmitter();
  const mainFrame = { name: "main" };
  const page = Object.assign(emitter, {
    url: () => PAGE,
    mainFrame: () => mainFrame,
    context: () => ({ browser: () => ({ browserType: () => ({ name: () => browserName }) }) }),
  });
  return { page: page as unknown as Page, emitter, mainFrame };
}

const EVENTS = ["console", "pageerror", "framenavigated", "requestfailed", "response"];

describe("watchBrowserErrors (Playwright adapter)", () => {
  it("records a page's events once each and leaves no listeners behind", async () => {
    const { watchBrowserErrors } = await import("../e2e/support/browser-errors");
    const { page, emitter, mainFrame } = fakePage();
    const errors = watchBrowserErrors(page, { allowed: [/\/report$/] });
    for (const event of EVENTS) expect(emitter.listenerCount(event)).toBe(1);

    emitter.emit("console", { type: () => "error", text: () => "Something broke" });
    emitter.emit("pageerror", new Error("boom"));
    emitter.emit("response", { status: () => 500, url: () => "http://localhost:3100/api/v1/x", request: () => ({ method: () => "POST" }) });
    emitter.emit("response", { status: () => 409, url: () => "http://localhost:3100/api/v1/q/report", request: () => ({ method: () => "POST" }) });
    // A WebKit cancellation on record, while this window navigated.
    emitter.emit("requestfailed", { url: () => UNREAD, method: () => "GET", failure: () => ({ errorText: WEBKIT_CANCELLED }) });
    emitter.emit("framenavigated", mainFrame);
    emitter.emit("framenavigated", { name: "iframe" });
    emitter.emit("pageerror", new Error(accessControl(UNREAD)));
    expect(errors.problems()).toEqual([`console.error: Something broke @ ${PAGE}`, "HTTP 500 POST http://localhost:3100/api/v1/x", `uncaught: boom @ ${PAGE}`]);
    expect(errors.unanswered()).toHaveLength(1);

    errors.dispose();
    for (const event of EVENTS) expect(emitter.listenerCount(event)).toBe(0);
    emitter.emit("pageerror", new Error("after dispose"));
    expect(errors.problems()).toHaveLength(3);
  });

  it("keeps two watched windows apart", async () => {
    const { watchBrowserErrors } = await import("../e2e/support/browser-errors");
    const a = fakePage();
    const b = fakePage();
    const errorsA = watchBrowserErrors(a.page);
    const errorsB = watchBrowserErrors(b.page);
    a.emitter.emit("requestfailed", { url: () => UNREAD, method: () => "GET", failure: () => ({ errorText: WEBKIT_CANCELLED }) });
    a.emitter.emit("framenavigated", a.mainFrame);
    b.emitter.emit("framenavigated", b.mainFrame);
    b.emitter.emit("pageerror", new Error(accessControl(UNREAD)));
    expect(errorsA.problems()).toEqual([]);
    expect(errorsB.problems()).toEqual([`uncaught: ${accessControl(UNREAD)} @ ${PAGE}`]);
  });
});
