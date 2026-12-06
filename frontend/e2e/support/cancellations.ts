/**
 * WebKit reports some requests that a navigation cancelled as an uncaught page error,
 * "<url> due to access control checks.", even when the page handled the rejected fetch. Nothing
 * failed. The E2E guard excuses such an error only when a specific request explains it:
 *
 * - the browser is WebKit;
 * - a request to exactly that URL failed with WebKit's cancellation ("Load request cancelled"),
 *   not a CORS refusal or a connection error, whose texts differ;
 * - the main frame navigated around that moment (the cancellation was caused by leaving the page);
 * - error and cancellation are close in time, and each cancellation explains at most one error,
 *   so an old cancellation can't excuse a newer error, and of two overlapping requests to the
 *   same endpoint, one cancellation excuses one error only.
 *
 * Everything else, including every other uncaught exception, is reported. Next.js prefetches
 * (`?_rsc=`) are excused by the guard's older rule instead: WebKit often drops a prefetch before
 * it is on record as a request, so there is nothing to correlate.
 */

export const WEBKIT_CANCELLED = "Load request cancelled";
export const CORRELATION_WINDOW_MS = 3_000;

const ACCESS_CONTROL = /(\S+) due to access control checks\.?$/;

export interface PageErrorEvent {
  message: string;
  at: number;
  /** The text the guard reports (the message with the page's URL). */
  report: string;
}

export interface FailedRequestEvent {
  url: string;
  errorText: string;
  at: number;
}

/** "http://localhost:3100/a?b" and WebKit's "/localhost:3100/a?b" name the same request. */
function normalizeUrl(url: string): string {
  return url.replace(/^[a-z][a-z0-9+.-]*:/i, "").replace(/^\/+/, "");
}

/** The URL a WebKit "due to access control checks" error names, or null for any other error. */
export function accessControlUrl(message: string): string | null {
  const match = ACCESS_CONTROL.exec(message.trim());
  return match ? normalizeUrl(match[1]!) : null;
}

/** The page errors still to report after excusing navigation cancellations (in time order). */
export function unexplainedPageErrors({
  browserName,
  errors,
  failedRequests,
  navigations,
  windowMs = CORRELATION_WINDOW_MS,
}: {
  browserName: string;
  errors: PageErrorEvent[];
  failedRequests: FailedRequestEvent[];
  /** When the main frame navigated. */
  navigations: number[];
  windowMs?: number;
}): PageErrorEvent[] {
  const ordered = [...errors].sort((a, b) => a.at - b.at);
  if (browserName !== "webkit") return ordered;
  const cancellations = failedRequests
    .filter((request) => request.errorText === WEBKIT_CANCELLED)
    .filter((request) => navigations.some((at) => Math.abs(at - request.at) <= windowMs))
    .map((request) => ({ ...request, url: normalizeUrl(request.url), used: false }));
  const remaining: PageErrorEvent[] = [];
  for (const error of ordered) {
    const url = accessControlUrl(error.message);
    const candidates =
      url === null
        ? []
        : cancellations.filter((c) => !c.used && c.url === url && Math.abs(c.at - error.at) <= windowMs);
    if (candidates.length === 0) {
      remaining.push(error);
      continue;
    }
    candidates.sort((a, b) => Math.abs(a.at - error.at) - Math.abs(b.at - error.at));
    candidates[0]!.used = true;
  }
  return remaining;
}
