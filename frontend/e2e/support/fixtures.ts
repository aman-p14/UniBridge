import { expect, test as base } from "@playwright/test";

import { watchBrowserErrors } from "./browser-errors";
import { flushHydrationEvidence } from "./diagnostics";

/**
 * Every test fails on unexpected browser problems in its page: uncaught exceptions, console errors
 * or warnings (hydration mismatches show up here), and HTTP responses >= 400 (rules:
 * ./error-log). Tests that provoke an error on purpose declare it first with
 * `guard.allow(/pattern/)`. Each recorded error carries the page URL, and hydration errors also
 * attach the page HTML and a screenshot (./diagnostics). Other windows a test opens are watched
 * the same way with `watchBrowserErrors` (./browser-errors).
 */
export interface Guard {
  allow: (pattern: RegExp) => void;
}

export const test = base.extend<{ guard: Guard }>({
  guard: [
    async ({ page, browserName }, use, testInfo) => {
      const errors = watchBrowserErrors(page, { browserName });
      await use({ allow: (pattern) => errors.allow(pattern) });
      await flushHydrationEvidence();
      errors.dispose();
      const problems = errors.problems();
      // Requests that ended without a response, such as ones cancelled by a navigation: attached
      // to a failing attempt with what the page was.
      const unanswered = errors.unanswered();
      if (unanswered.length > 0 && (problems.length > 0 || testInfo.status !== testInfo.expectedStatus)) {
        await testInfo.attach("requests-without-response.txt", { body: unanswered.join("\n"), contentType: "text/plain" });
      }
      expect(problems, "unexpected browser errors during the test").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };
