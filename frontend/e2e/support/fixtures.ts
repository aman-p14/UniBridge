import { expect, test as base } from "@playwright/test";

import { type FailedRequestEvent, type PageErrorEvent, unexplainedPageErrors } from "./cancellations";
import { flushHydrationEvidence, watchHydration, withUrl } from "./diagnostics";

/**
 * Every test fails on unexpected browser problems: uncaught exceptions, console errors or
 * warnings (hydration mismatches show up here), and HTTP responses >= 400. Tests that provoke
 * an error on purpose declare it first with `guard.allow(/pattern/)`. Each recorded error carries the
 * page URL, and hydration errors also attach the page HTML and a screenshot (`./diagnostics`).
 */
export interface Guard {
  allow: (pattern: RegExp) => void;
}

/**
 * Firefox-only console advisories that aren't errors (Chrome has no equivalent): popovers that
 * follow the page while it scrolls (Radix/floating-ui), its scroll-anchoring heuristic, script
 * loads aborted because the test navigated away, and the web font preload "not used within a few
 * seconds" when a page sits unpainted in a background window during multi-window tests. A script
 * or font that really fails to load still fails the test through the HTTP response check below.
 */
const FIREFOX_ADVISORIES = [
  "scroll-linked positioning effect",
  "Scroll anchoring was disabled in a scroll container",
  "Loading failed for the <script> with source",
  "preloaded with link preload was not used within a few seconds",
];

/**
 * WebKit reports a route prefetch cancelled by navigation (Next.js `?_rsc=` requests) as an
 * uncaught "... due to access control checks". Nothing failed: a prefetch that really fails still
 * fails the test through the HTTP response check below. (Other requests: ./cancellations.)
 */
const WEBKIT_CANCELLED_PREFETCH = /_rsc=\S* due to access control checks/;

export function isCancelledPrefetch(message: string): boolean {
  return WEBKIT_CANCELLED_PREFETCH.test(message);
}

export const test = base.extend<{ guard: Guard }>({
  guard: [
    async ({ page, browserName }, use, testInfo) => {
      // Signed-out visitors' `/auth/me` check answers 401 by design (useMe treats it as "nobody").
      // Stage C: likewise the staff gate's `/staff/me` before a passkey sign-in.
      const allowed: RegExp[] = [/\/api\/v1\/auth\/me$/, /\/api\/v1\/staff\/me$/];
      const problems: string[] = [];
      watchHydration(page);
      page.on("console", (message) => {
        if (message.type() !== "error" && message.type() !== "warning") return;
        const text = message.text();
        // Chrome's "Failed to load resource" lines are covered by the response check below.
        if (text.startsWith("Failed to load resource")) return;
        if (FIREFOX_ADVISORIES.some((advisory) => text.includes(advisory))) return;
        problems.push(withUrl(page, `console.${message.type()}: ${text.slice(0, 300)}`));
      });
      // Uncaught errors are judged after the test: WebKit reports some requests cancelled by a
      // navigation as uncaught errors, excused only when that cancellation is on record
      // (./cancellations). Next.js prefetches keep the rule above: WebKit often drops them before
      // they are on record as requests. Every other uncaught error fails the test.
      const pageErrors: PageErrorEvent[] = [];
      const failedRequests: FailedRequestEvent[] = [];
      const navigations: number[] = [];
      page.on("pageerror", (error) => {
        if (isCancelledPrefetch(error.message)) return;
        pageErrors.push({ message: error.message, at: Date.now(), report: withUrl(page, `uncaught: ${error.message.slice(0, 300)}`) });
      });
      page.on("framenavigated", (frame) => {
        if (frame === page.mainFrame()) navigations.push(Date.now());
      });
      // Requests that ended without a response, such as ones cancelled by a navigation: evidence
      // for the judgement above, and attached to a failing attempt with what the page was.
      const unanswered: string[] = [];
      page.on("requestfailed", (request) => {
        const errorText = request.failure()?.errorText ?? "failed";
        failedRequests.push({ url: request.url(), errorText, at: Date.now() });
        unanswered.push(`${new Date().toISOString()} ${request.method()} ${request.url()}: ${errorText} (page ${page.url()})`);
      });
      page.on("response", (response) => {
        const url = response.url();
        if (response.status() >= 400 && !allowed.some((pattern) => pattern.test(url))) {
          problems.push(`HTTP ${response.status()} ${response.request().method()} ${url}`);
        }
      });
      await use({ allow: (pattern) => allowed.push(pattern) });
      await flushHydrationEvidence();
      for (const error of unexplainedPageErrors({ browserName, errors: pageErrors, failedRequests, navigations })) {
        problems.push(error.report);
      }
      if (unanswered.length > 0 && (problems.length > 0 || testInfo.status !== testInfo.expectedStatus)) {
        await testInfo.attach("requests-without-response.txt", { body: unanswered.join("\n"), contentType: "text/plain" });
      }
      expect(problems, "unexpected browser errors during the test").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };
