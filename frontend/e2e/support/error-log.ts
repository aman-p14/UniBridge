import { type FailedRequestEvent, type PageErrorEvent, unexplainedPageErrors } from "./cancellations";

/**
 * What counts as an unexpected browser problem in one browser window: uncaught exceptions, console
 * errors and warnings (hydration mismatches show up here), and HTTP responses >= 400. Kept free of
 * Playwright so the rules can be unit tested; `./browser-errors` feeds it a page's events.
 *
 * Each window gets its own log: one window's cancelled requests can't excuse another's errors.
 */

/**
 * Firefox-only console advisories that aren't errors (Chrome has no equivalent): popovers that
 * follow the page while it scrolls (Radix/floating-ui), its scroll-anchoring heuristic, script
 * loads aborted because the test navigated away, and the web font preload "not used within a few
 * seconds" when a page sits unpainted in a background window during multi-window tests. A script
 * or font that really fails to load still fails the test through the HTTP response check.
 */
export const FIREFOX_ADVISORIES = [
  "scroll-linked positioning effect",
  "Scroll anchoring was disabled in a scroll container",
  "Loading failed for the <script> with source",
  "preloaded with link preload was not used within a few seconds",
];

/**
 * WebKit reports a route prefetch cancelled by navigation (Next.js `?_rsc=` requests) as an
 * uncaught "... due to access control checks". Nothing failed: a prefetch that really fails still
 * fails the test through the HTTP response check. WebKit often drops a prefetch before it is on
 * record as a request, so there is nothing to correlate (other requests: ./cancellations).
 */
const WEBKIT_CANCELLED_PREFETCH = /_rsc=\S* due to access control checks/;

export function isCancelledPrefetch(message: string): boolean {
  return WEBKIT_CANCELLED_PREFETCH.test(message);
}

/** Signed-out visitors' `/auth/me` check answers 401 by design (useMe treats it as "nobody"); likewise the staff gate's `/staff/me` before a passkey sign-in. */
export const SIGNED_OUT_CHECKS: readonly RegExp[] = [/\/api\/v1\/auth\/me$/, /\/api\/v1\/staff\/me$/];

export class ErrorLog {
  private readonly allowed: RegExp[];
  private readonly tolerated = new Set<RegExp>();
  private readonly reported: string[] = [];
  private readonly pageErrors: PageErrorEvent[] = [];
  private readonly failedRequests: FailedRequestEvent[] = [];
  private readonly navigations: number[] = [];
  private readonly unansweredRequests: string[] = [];

  /** `allowed`: URLs whose 4xx/5xx responses a test provokes on purpose (beside SIGNED_OUT_CHECKS). */
  constructor(
    private readonly browserName: string,
    allowed: readonly RegExp[] = [],
  ) {
    this.allowed = [...SIGNED_OUT_CHECKS, ...allowed];
  }

  /** From now on, error responses from URLs matching `pattern` are expected. */
  allow(pattern: RegExp): void {
    this.allowed.push(pattern);
  }

  /**
   * While a scenario provokes them on purpose (say, the window going offline), console messages
   * and uncaught errors matching `pattern` are expected. Only until the returned function is
   * called: the same message before or after still fails the test. Responses are unaffected.
   */
  tolerate(pattern: RegExp): () => void {
    const entry = new RegExp(pattern.source, pattern.flags.replace(/[gy]/g, "")); // stateless test()
    this.tolerated.add(entry);
    return () => {
      this.tolerated.delete(entry);
    };
  }

  private isTolerated(text: string): boolean {
    return [...this.tolerated].some((pattern) => pattern.test(text));
  }

  /** A console message; `where` is the page URL at the time. */
  console(type: string, text: string, where: string): void {
    if (type !== "error" && type !== "warning") return;
    // Chrome's "Failed to load resource" lines are covered by the response check.
    if (text.startsWith("Failed to load resource")) return;
    if (FIREFOX_ADVISORIES.some((advisory) => text.includes(advisory))) return;
    if (this.isTolerated(text)) return;
    this.reported.push(`console.${type}: ${text.slice(0, 300)} @ ${where}`);
  }

  /** An uncaught error. Judged in `problems()`: WebKit's navigation cancellations need evidence. */
  pageError(message: string, where: string, at = Date.now()): void {
    if (isCancelledPrefetch(message)) return;
    if (this.isTolerated(message)) return;
    this.pageErrors.push({ message, at, report: `uncaught: ${message.slice(0, 300)} @ ${where}` });
  }

  /** The window's main frame navigated. */
  navigated(at = Date.now()): void {
    this.navigations.push(at);
  }

  /** A request that ended without a response (evidence for WebKit's cancellations). */
  requestFailed(url: string, errorText: string, detail: string, at = Date.now()): void {
    this.failedRequests.push({ url, errorText, at });
    this.unansweredRequests.push(`${new Date(at).toISOString()} ${detail}: ${errorText}`);
  }

  response(status: number, method: string, url: string): void {
    if (status >= 400 && !this.allowed.some((pattern) => pattern.test(url))) {
      this.reported.push(`HTTP ${status} ${method} ${url}`);
    }
  }

  /** Everything unexpected so far, each once (safe to call repeatedly). */
  problems(): string[] {
    const unexplained = unexplainedPageErrors({
      browserName: this.browserName,
      errors: this.pageErrors,
      failedRequests: this.failedRequests,
      navigations: this.navigations,
    });
    return [...this.reported, ...unexplained.map((error) => error.report)];
  }

  /** Requests that ended without a response, for the report of a failing test. */
  unanswered(): string[] {
    return [...this.unansweredRequests];
  }
}
