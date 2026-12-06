import type { ConsoleMessage, Frame, Page, Request, Response } from "@playwright/test";

import { watchHydration } from "./diagnostics";
import { ErrorLog } from "./error-log";

/** Unexpected browser problems in one window (rules: ./error-log). */
export interface BrowserErrors {
  /** From now on, error responses from URLs matching `pattern` are expected. */
  allow(pattern: RegExp): void;
  /** Expect console messages and uncaught errors matching `pattern` until the returned function is called. */
  tolerate(pattern: RegExp): () => void;
  /** Everything unexpected so far; the test should expect this to be `[]`. */
  problems(): string[];
  /** Requests that ended without a response (attach them when a test fails). */
  unanswered(): string[];
  /** Stop listening to the page. */
  dispose(): void;
}

function currentUrl(page: Page): string {
  try {
    return page.url();
  } catch {
    return "(closed page)";
  }
}

/**
 * Watch one page (the guarded test page, or another window a test opens) for unexpected browser
 * problems. Hydration errors also attach the page HTML and a screenshot (./diagnostics).
 * `allowed`: URLs whose 4xx/5xx responses the test provokes on purpose.
 */
export function watchBrowserErrors(page: Page, { allowed = [], browserName }: { allowed?: readonly RegExp[]; browserName?: string } = {}): BrowserErrors {
  const log = new ErrorLog(browserName ?? page.context().browser()?.browserType().name() ?? "unknown", allowed);
  watchHydration(page);
  const onConsole = (message: ConsoleMessage) => log.console(message.type(), message.text(), currentUrl(page));
  const onPageError = (error: Error) => log.pageError(error.message, currentUrl(page));
  const onNavigated = (frame: Frame) => {
    if (frame === page.mainFrame()) log.navigated();
  };
  const onRequestFailed = (request: Request) => {
    const url = request.url();
    log.requestFailed(url, request.failure()?.errorText ?? "failed", `${request.method()} ${url} (page ${currentUrl(page)})`);
  };
  const onResponse = (response: Response) => log.response(response.status(), response.request().method(), response.url());
  page.on("console", onConsole);
  page.on("pageerror", onPageError);
  page.on("framenavigated", onNavigated);
  page.on("requestfailed", onRequestFailed);
  page.on("response", onResponse);
  return {
    allow: (pattern) => log.allow(pattern),
    tolerate: (pattern) => log.tolerate(pattern),
    problems: () => log.problems(),
    unanswered: () => log.unanswered(),
    dispose: () => {
      page.off("console", onConsole);
      page.off("pageerror", onPageError);
      page.off("framenavigated", onNavigated);
      page.off("requestfailed", onRequestFailed);
      page.off("response", onResponse);
    },
  };
}
