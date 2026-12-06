import { describe, expect, it } from "vitest";

import { accessControlUrl, unexplainedPageErrors, WEBKIT_CANCELLED, type FailedRequestEvent, type PageErrorEvent } from "../e2e/support/cancellations";

// The E2E guard's WebKit exception (e2e/support/cancellations.ts): which uncaught page errors a
// navigation cancellation explains, and which must still fail the test.

const UNREAD = "http://localhost:3100/api/v1/conversations/unread-count";
const webkitError = (url: string, at: number): PageErrorEvent => {
  const message = `${url.replace(/^http:\//, "")} due to access control checks.`;
  return { message, at, report: `uncaught: ${message}` };
};
const failed = (url: string, at: number, errorText = WEBKIT_CANCELLED): FailedRequestEvent => ({ url, at, errorText });
const remaining = (input: Partial<Parameters<typeof unexplainedPageErrors>[0]>) =>
  unexplainedPageErrors({ browserName: "webkit", errors: [], failedRequests: [], navigations: [], ...input }).map((e) => e.message);

describe("the E2E guard's WebKit navigation-cancellation exception", () => {
  it("reads the URL WebKit names, in its form with one leading slash", () => {
    expect(accessControlUrl("/localhost:3100/api/v1/conversations/unread-count due to access control checks.")).toBe(
      "localhost:3100/api/v1/conversations/unread-count",
    );
    expect(accessControlUrl("TypeError: Load failed")).toBeNull();
  });

  it("excuses an API request cancelled by a navigation", () => {
    expect(remaining({ errors: [webkitError(UNREAD, 1_010)], failedRequests: [failed(UNREAD, 1_000)], navigations: [1_005] })).toEqual([]);
  });

  it("excuses a cancelled Next.js prefetch the same way (query string included)", () => {
    const rsc = "http://localhost:3100/students?_rsc=abc123";
    expect(remaining({ errors: [webkitError(rsc, 2_001)], failedRequests: [failed(rsc, 2_000)], navigations: [2_000] })).toEqual([]);
    // A prefetch of another page explains nothing.
    expect(remaining({ errors: [webkitError(rsc, 2_001)], failedRequests: [failed("http://localhost:3100/saved?_rsc=abc123", 2_000)], navigations: [2_000] })).toHaveLength(1);
  });

  it("reports a genuine CORS refusal (not a cancellation)", () => {
    const cors = failed(UNREAD, 1_000, "Origin http://localhost:3100 is not allowed by Access-Control-Allow-Origin.");
    expect(remaining({ errors: [webkitError(UNREAD, 1_010)], failedRequests: [cors], navigations: [1_005] })).toHaveLength(1);
  });

  it("reports a real network or server failure", () => {
    const refused = failed(UNREAD, 1_000, "Could not connect to the server.");
    expect(remaining({ errors: [webkitError(UNREAD, 1_010)], failedRequests: [refused], navigations: [1_005] })).toHaveLength(1);
    // No failed request at all (the request was answered, e.g. with a 500): nothing explains it.
    expect(remaining({ errors: [webkitError(UNREAD, 1_010)], navigations: [1_005] })).toHaveLength(1);
  });

  it("reports a cancellation that no navigation caused", () => {
    expect(remaining({ errors: [webkitError(UNREAD, 1_010)], failedRequests: [failed(UNREAD, 1_000)], navigations: [9_000] })).toHaveLength(1);
  });

  it("reports unrelated JavaScript exceptions", () => {
    const thrown = { message: "TypeError: undefined is not an object (evaluating 'a.b')", at: 1_010, report: "uncaught: TypeError" };
    expect(remaining({ errors: [thrown], failedRequests: [failed(UNREAD, 1_000)], navigations: [1_005] })).toEqual([thrown.message]);
  });

  it("doesn't let an old cancellation excuse a newer error at the same URL", () => {
    expect(
      remaining({ errors: [webkitError(UNREAD, 20_000)], failedRequests: [failed(UNREAD, 1_000)], navigations: [1_005, 20_000] }),
    ).toHaveLength(1);
  });

  it("keeps overlapping requests to one endpoint apart: one cancellation explains one error", () => {
    const twoErrors = [webkitError(UNREAD, 1_010), webkitError(UNREAD, 1_020)];
    expect(remaining({ errors: twoErrors, failedRequests: [failed(UNREAD, 1_000)], navigations: [1_005] })).toHaveLength(1);
    expect(remaining({ errors: twoErrors, failedRequests: [failed(UNREAD, 1_000), failed(UNREAD, 1_001)], navigations: [1_005] })).toEqual([]);
  });

  it("never excuses anything in Chrome or Firefox", () => {
    for (const browserName of ["chromium", "firefox"]) {
      const out = unexplainedPageErrors({
        browserName,
        errors: [webkitError(UNREAD, 1_010)],
        failedRequests: [failed(UNREAD, 1_000)],
        navigations: [1_005],
      });
      expect(out).toHaveLength(1);
    }
  });
});
