import { test, type Page } from "@playwright/test";

/*
 * Evidence for intermittent hydration errors (hardening batch 2). React's minified #418 doesn't say
 * where it happened, and it wouldn't reproduce on demand, so when it recurs the report must carry:
 * the page URL on every recorded browser error, and, for hydration errors, the page HTML and a
 * screenshot attached to the test. Since D4c also the server's HTML for the same URL, so the
 * server and client markup can be compared (the client DOM alone is what React rebuilt).
 */

export const HYDRATION_ERROR = /hydrat|Minified React error #4(18|19|21|22|23|25)\b/i;

const watched = new WeakSet<Page>();
const pending: Promise<unknown>[] = [];
let captured = 0;

function currentUrl(page: Page): string {
  try {
    return page.url();
  } catch {
    return "(closed page)";
  }
}

/** "<message> @ <url>": where a browser error happened. */
export function withUrl(page: Page, text: string): string {
  return `${text} @ ${currentUrl(page)}`;
}

async function attachEvidence(page: Page, text: string) {
  const n = ++captured;
  const url = currentUrl(page);
  try {
    const info = test.info();
    await info.attach(`hydration-${n}.txt`, { body: `${text}\n\nURL: ${url}\nAt: ${new Date().toISOString()}`, contentType: "text/plain" });
    await info.attach(`hydration-${n}.html`, { body: await page.content(), contentType: "text/html" });
    // D4c: the HTML the server sends for the same URL (with this page's cookies). page.content()
    // is the DOM after React recovered, so without this the two sides can't be compared.
    try {
      const server = await page.request.get(url, { headers: { Accept: "text/html" } });
      await info.attach(`hydration-${n}.server.html`, { body: await server.text(), contentType: "text/html" });
    } catch {
      // Best effort: the error and the client DOM are still recorded.
    }
    await info.attach(`hydration-${n}.png`, { body: await page.screenshot({ fullPage: true }), contentType: "image/png" });
  } catch {
    // The page may already be navigating or closed; the message and URL are still recorded.
  }
}

/** Attach HTML and a screenshot whenever this page logs a hydration error. Safe to call twice. */
export function watchHydration(page: Page): void {
  if (watched.has(page)) return;
  watched.add(page);
  const check = (text: string) => {
    if (HYDRATION_ERROR.test(text)) pending.push(attachEvidence(page, text));
  };
  page.on("console", (message) => check(message.text()));
  page.on("pageerror", (error) => check(error.message));
}

/** Wait for evidence still being captured, so it lands in the report before the test ends. */
export async function flushHydrationEvidence(): Promise<void> {
  await Promise.allSettled(pending.splice(0));
}
