import type { Page, Request } from "@playwright/test";

import { apiJson, createMember, PASSWORD, signIn, signOut, WEB_URL } from "./support/app";
import { expect, test } from "./support/fixtures";

/**
 * Signing out ends the session in the browser too: once the server has ended it, nothing still on
 * screen asks for signed-in data (which would only be refused), the member's data is gone, and Back
 * doesn't bring it back. The guard fixture fails any test that sees an HTTP 401 on the way.
 */

/**
 * API requests the page starts between the logout response and the next sign-in (the `/auth/me`
 * check is how a visitor is recognized, so it doesn't count).
 */
function watchAfterLogout(page: Page) {
  let loggedOutAt = 0;
  let signingInAgain = false;
  const after: string[] = [];
  page.on("response", (response) => {
    if (response.url().endsWith("/api/v1/auth/logout")) loggedOutAt = Date.now();
  });
  page.on("request", (request: Request) => {
    const url = request.url();
    if (url.endsWith("/api/v1/auth/login")) signingInAgain = true;
    if (loggedOutAt && !signingInAgain && url.includes("/api/v1/") && !url.endsWith("/api/v1/auth/me")) {
      after.push(`${request.method()} ${url}`);
    }
  });
  return { after, loggedOut: () => loggedOutAt > 0 };
}

/** Keep the public home page's server response waiting: the signed-in page stays on screen meanwhile. */
async function holdHomePage(page: Page, watch: { loggedOut: () => boolean }, ms: number) {
  await page.route(/\/(\?_rsc=.*)?$/, async (route) => {
    if (watch.loggedOut()) await new Promise((resolve) => setTimeout(resolve, ms));
    await route.continue().catch(() => {});
  });
}

test("signing out from the dashboard starts no signed-in request, even with every poll due while the page is still shown", async ({ page }) => {
  await page.clock.install();
  const watch = watchAfterLogout(page);
  await createMember(page, { tag: "out-poll", name: "Avery Outpoll" });
  await holdHomePage(page, watch, 4_000);
  await page.getByRole("button", { name: "Account menu" }).click();
  // From the click on: the views are gone before anything else happens, so the only new request
  // before the logout response is the logout itself.
  const afterClick: string[] = [];
  page.on("request", (request) => {
    const url = request.url();
    if (!watch.loggedOut() && url.includes("/api/v1/") && !url.endsWith("/api/v1/auth/me")) afterClick.push(`${request.method()} ${url}`);
  });
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect.poll(watch.loggedOut).toBe(true);
  expect(afterClick).toEqual([`POST ${WEB_URL}/api/v1/auth/logout`]);
  // Every polling interval (unread messages, notifications, the inbox) is due at once.
  await page.clock.fastForward(31_000);
  await page.waitForURL(`${WEB_URL}/`);
  expect(watch.after).toEqual([]);
});

test("signing out while suggestions are still loading waits for them, then ends the session", async ({ page }) => {
  const watch = watchAfterLogout(page);
  let suggestionsAnsweredAt = 0;
  let logoutSentAt = 0;
  await page.route("**/api/v1/students/recommendations*", async (route) => {
    const response = await route.fetch();
    await new Promise((resolve) => setTimeout(resolve, 1_500));
    await route.fulfill({ response }).catch(() => {});
    suggestionsAnsweredAt = Date.now();
  });
  page.on("request", (request) => {
    if (request.url().endsWith("/api/v1/auth/logout")) logoutSentAt = Date.now();
  });
  await createMember(page, { tag: "out-load", name: "Blair Outload" });
  await signOut(page); // while the suggestions request is still on its way
  expect(logoutSentAt).toBeGreaterThan(0);
  expect(suggestionsAnsweredAt).toBeGreaterThan(0);
  expect(logoutSentAt).toBeGreaterThanOrEqual(suggestionsAnsweredAt);
  expect(watch.after).toEqual([]);
});

test("after signing out, the member's data is gone: Back leads to sign-in, and the next member sees only their own", async ({ page }) => {
  const first = await createMember(page, { tag: "out-back-a", name: "Casey Firstmember" });
  const second = await createMember(page, { tag: "out-back-b", name: "Drew Secondmember" });
  await signOut(page);
  await signIn(page, first.email);
  await page.waitForURL(/\/dashboard$/);
  // Let the client-side navigation finish before leaving the page (WebKit reports a cut-off one).
  await expect(page.getByRole("heading", { level: 1, name: "Welcome, Casey" })).toBeVisible();
  await page.goto("/profile");
  await expect(page.getByText("Casey Firstmember").first()).toBeVisible();

  const watch = watchAfterLogout(page);
  await signOut(page);
  await page.goBack();
  await expect(page).toHaveURL(/\/login\?next=%2Fprofile$/);
  await expect(page.getByText("Casey Firstmember")).toHaveCount(0);
  expect((await page.request.get("/api/v1/profiles/me")).status()).toBe(401);

  await signIn(page, second.email, PASSWORD, "/profile");
  await page.waitForURL(/\/profile$/);
  await expect(page.getByText("Drew Secondmember").first()).toBeVisible();
  await expect(page.getByText("Casey Firstmember")).toHaveCount(0);
  expect((await apiJson<{ email: string }>(page, "/auth/me")).body.email).toBe(second.email);
  expect(watch.after).toEqual([]);
});

test("a change answered long after signing out changes nothing in this browser", async ({ page }) => {
  const member = await createMember(page, { tag: "out-late", name: "Finley Outlate" });
  await page.goto("/profile/edit");
  // The server receives and accepts the change at once; the browser gets the answer only when the
  // test releases it, well after the sign-out finished.
  let release!: () => void;
  const released = new Promise<void>((resolve) => (release = resolve));
  let answered = false;
  await page.route("**/api/v1/profiles/me", async (route) => {
    if (route.request().method() !== "PATCH") return route.continue();
    const response = await route.fetch();
    await released;
    await route.fulfill({ response }).catch(() => {});
    answered = true;
  });
  await page.getByLabel("Headline").fill("Accepted while signed in");
  const sent = page.waitForRequest((request) => request.url().endsWith("/api/v1/profiles/me") && request.method() === "PATCH");
  await page.getByRole("button", { name: "Save changes" }).click();
  await sent;

  const started = Date.now();
  await signOut(page); // waits at most three seconds for the change, then signs out regardless
  expect(Date.now() - started).toBeGreaterThanOrEqual(3_000);
  await page.waitForTimeout(1_000); // the answer arrives later still
  // The save's success handler writes the profile into the cache, then asks who is signed in
  // (an `/auth/me` request from the header); nothing else asks for it in this window.
  const reactions: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/v1/")) reactions.push(`${request.method()} ${request.url()}`);
  });
  release();
  await expect.poll(() => answered).toBe(true);
  await page.waitForTimeout(1_500);
  // The late answer ran nothing: no follow-up request, no confirmation, no navigation.
  expect(reactions).toEqual([]);
  await expect(page.getByText("Profile saved.")).toHaveCount(0);
  await expect(page).toHaveURL(`${WEB_URL}/`);
  await expect(page.getByRole("button", { name: "Account menu" })).toHaveCount(0);

  // The server did accept the change (dropping the answer can't undo that), and it belongs to
  // the member who made it.
  await signIn(page, member.email, PASSWORD, "/profile/edit");
  await expect(page.getByLabel("Headline")).toHaveValue("Accepted while signed in");
});

test("signing out loads the home page once, so leaving right after interrupts nothing", async ({ page }) => {
  // The sign-out's navigation fetches the home page once. A second, overlapping request (a refresh
  // used to re-fetch the page being left) would still be streaming when the visitor moves on, and
  // WebKit reports the cut-off load as an error; any such request is held open to make that certain.
  let loggedOut = false;
  const homeLoads: string[] = [];
  page.on("response", (response) => {
    if (response.url().endsWith("/api/v1/auth/logout")) loggedOut = true;
  });
  await page.route(/\/\?_rsc=/, async (route) => {
    const request = route.request();
    if (loggedOut && !request.headers()["next-router-prefetch"]) {
      homeLoads.push(request.url());
      if (homeLoads.length > 1) await new Promise((resolve) => setTimeout(resolve, 2_000));
    }
    await route.continue().catch(() => {});
  });
  await createMember(page, { tag: "out-leave", name: "Gray Outleave" });
  await signOut(page);
  await page.goto("/profile"); // at once, as a visitor might
  await expect(page).toHaveURL(/\/login\?next=%2Fprofile$/);
  await expect(page.getByText("Gray Outleave")).toHaveCount(0);
  expect(homeLoads).toHaveLength(1);
});

test("if signing out fails, the member stays signed in and is told so", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/auth\/logout$/); // refused on purpose below
  await createMember(page, { tag: "out-fail", name: "Emery Outfail" });
  await page.route("**/api/v1/auth/logout", (route) => route.fulfill({ status: 503, contentType: "application/json", body: '{"error":{"code":"unavailable","message":"Try again."}}' }));
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page.getByText("Something went wrong on our side. Please try again in a moment.")).toBeVisible();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { level: 1, name: "Welcome, Emery" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Account menu" })).toBeVisible();
  expect((await apiJson<{ display_name: string }>(page, "/auth/me")).body.display_name).toBe("Emery Outfail");
});
