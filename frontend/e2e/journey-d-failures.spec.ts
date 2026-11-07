import type { BrowserContext, Page } from "@playwright/test";

import {
  API_URL,
  apiJson,
  createMember,
  fillRegistration,
  OFFLINE_WEB_URL,
  PASSWORD,
  register,
  signIn,
  signOut,
  uniqueEmail,
  verifyEmail,
  WEB_URL,
} from "./support/app";
import { expect, test } from "./support/fixtures";

/** Headers for a state-changing API call made with the browser's session (CSRF + Origin). */
async function unsafeHeaders(context: BrowserContext): Promise<Record<string, string>> {
  const csrf = (await context.cookies()).find((c) => c.name === "ub_csrf")?.value ?? "";
  return { "X-CSRF-Token": csrf, Origin: WEB_URL };
}

async function myMembershipId(page: Page): Promise<string> {
  const me = await apiJson<{ memberships: { id: string }[] }>(page, "/auth/me");
  return me.body.memberships[0]!.id;
}

test("wrong passwords and unknown accounts get the same friendly message", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/auth\/login$/);
  const { email } = await createMember(page, { tag: "wrongpw" });
  await signOut(page);
  for (const [address, password] of [
    [email, "not-the-password-123"],
    [uniqueEmail("nobody"), PASSWORD],
  ]) {
    await signIn(page, address!, password);
    await expect(page.getByText("That email and password don't match an account.")).toBeVisible();
    await expect(page.getByLabel("Password")).toHaveValue("");
  }
  await expect(page).toHaveURL(/\/login$/);
});

test("duplicate registration is neutral and creates no second account", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/auth\/login$/);
  const email = uniqueEmail("dupe");
  await register(page, { name: "First Owner", email, password: "first-owner-pass-1" });
  await register(page, { name: "Someone Else", email, password: "second-try-pass-2" });
  // Same response both times; the inbox owner is told someone tried to register again.
  await expect.poll(async () => {
    const rows = (await (await fetch(`${API_URL}/api/v1/dev/outbox?to=${encodeURIComponent(email)}`)).json()) as { category: string }[];
    return rows.map((r) => r.category).sort();
  }).toEqual(["auth.already_registered", "auth.verify_email"]);
  // Only the first registration's password works.
  await signIn(page, email, "second-try-pass-2");
  await expect(page.getByText("That email and password don't match an account.")).toBeVisible();
  await signIn(page, email, "first-owner-pass-1");
  await page.waitForURL(/\/onboarding$/);
  expect((await apiJson<{ display_name: string }>(page, "/auth/me")).body.display_name).toBe("First Owner");
});

test("invalid email addresses are rejected by the form and by the API", async ({ page }) => {
  await page.goto("/register");
  await fillRegistration(page, { name: "Bad Email", email: "not-an-email" });
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Enter a valid email address.")).toBeVisible();
  // Bypassing the form doesn't help: the API validates too (422 with a field error, input not echoed).
  const response = await page.request.post("/api/v1/auth/register", {
    data: { email: "bad@@example", password: PASSWORD, display_name: "X", age_confirmed: true, terms_accepted: true },
  });
  expect(response.status()).toBe(422);
  const body = await response.json();
  expect(body.error.code).toBe("validation_error");
  expect(body.error.details.map((d: { field: string }) => d.field)).toContain("body.email");
  expect(JSON.stringify(body)).not.toContain("bad@@example");
});

test("a forged session cookie lands on login without a redirect loop", async ({ page, context }) => {
  await context.addCookies([{ name: "ub_session", value: "forged-token", url: WEB_URL }]);
  const navigations: string[] = [];
  page.on("framenavigated", (frame) => {
    if (frame === page.mainFrame()) navigations.push(frame.url());
  });
  await page.goto("/dashboard");
  await expect(page).toHaveURL("/login?next=%2Fdashboard");
  await page.waitForTimeout(1500); // a loop would keep navigating
  expect(navigations.length).toBeLessThanOrEqual(3);
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
});

test("a session that ends while a page is open sends the member to sign in", async ({ page, context, guard }) => {
  guard.allow(/\/api\/v1\//); // the API answers 401 once the session is gone, by design
  await createMember(page, { tag: "expiring" });
  await page.goto("/settings/privacy");
  const toggle = page.getByRole("switch", { name: "Accept connection requests" });
  await expect(toggle).toBeVisible();
  // The session disappears (expiry, sign-out elsewhere, cleared cookie) while the page is open.
  await context.clearCookies();
  // No navigation: the next API call (saving a setting) fails with 401, and the app notices it is
  // signed out instead of leaving a signed-in page on screen.
  await toggle.click();
  await expect(page).toHaveURL(/\/login\?next=%2Fsettings%2Fprivacy$/);
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
});

test("a session revoked elsewhere (password change) is signed out on its next request", async ({ page, browser }) => {
  const { email } = await createMember(page, { tag: "revoked" });
  const other = await browser.newContext();
  const otherPage = await other.newPage();
  await signIn(otherPage, email);
  await otherPage.waitForURL(/\/dashboard$/);
  // Change the password in the first browser: every other session is revoked.
  await page.goto("/settings/account");
  await page.getByLabel("Current password", { exact: true }).nth(1).fill(PASSWORD);
  await page.getByLabel("New password", { exact: true }).fill("brand-new-pass-77");
  await page.getByLabel("Confirm new password").fill("brand-new-pass-77");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Password changed. Your other devices were signed out.")).toBeVisible();
  expect((await page.request.get("/api/v1/auth/me")).status()).toBe(200);
  await otherPage.goto("/profile");
  await expect(otherPage).toHaveURL("/login?next=%2Fprofile");
  await other.close();
});

test("unauthorized API access is refused", async ({ page, browser }) => {
  // No session at all.
  for (const path of ["/profiles/me", "/memberships", "/notifications", "/preferences"]) {
    const response = await page.request.get(`/api/v1${path}`);
    expect(response.status(), path).toBe(401);
    expect((await response.json()).error.code).toBe("not_authenticated");
  }
  await createMember(page, { tag: "owner", universities: [{ search: "dallas", name: /The University of Texas at Dallas/ }] });
  const ownerMembership = await myMembershipId(page);

  // A session without the CSRF header, or from a foreign origin, can't change anything.
  const noCsrf = await page.request.post("/api/v1/notifications/read-all", { headers: { Origin: WEB_URL } });
  expect(noCsrf.status()).toBe(403);
  expect((await noCsrf.json()).error.code).toBe("csrf_failed");
  const csrf = await unsafeHeaders(page.context());
  const foreign = await page.request.post("/api/v1/notifications/read-all", { headers: { ...csrf, Origin: "https://evil.example" } });
  expect(foreign.status()).toBe(403);
  expect((await foreign.json()).error.code).toBe("forbidden_origin");

  // Another member can't touch the owner's records (404, not 403: no existence oracle).
  const intruder = await browser.newContext();
  const intruderPage = await intruder.newPage();
  await createMember(intruderPage, { tag: "intruder" });
  const headers = await unsafeHeaders(intruder);
  for (const [method, path, data] of [
    ["PATCH", `/api/v1/memberships/${ownerMembership}`, { is_public: false }],
    ["DELETE", `/api/v1/memberships/${ownerMembership}`, undefined],
    ["POST", `/api/v1/memberships/${ownerMembership}/verify-email`, { email: "x@utdallas.edu" }],
  ] as const) {
    const response = await intruderPage.request.fetch(path, { method, headers, data });
    expect(response.status(), `${method} ${path}`).toBe(404);
  }
  // ...and the owner's membership is unchanged.
  const still = await apiJson<{ memberships: { id: string; is_public: boolean }[] }>(page, "/auth/me");
  expect(still.body.memberships).toEqual([expect.objectContaining({ id: ownerMembership })]);
  await intruder.close();
});

test("missing resources show helpful states", async ({ page, guard }) => {
  await createMember(page, { tag: "missing" });
  guard.allow(/\/api\/v1\/profiles\/00000000/);
  await page.goto("/students/00000000-0000-0000-0000-000000000000");
  await expect(page.getByText("This profile isn't available")).toBeVisible();
  await page.getByRole("link", { name: "Find other students" }).click();
  await expect(page).toHaveURL(/\/students$/);
  const unknownApi = await page.request.get("/api/v1/no-such-endpoint");
  expect(unknownApi.status()).toBe(404);
  expect((await unknownApi.json()).error.code).toBe("not_found");
});

test("empty search results explain what to do", async ({ page }) => {
  await createMember(page, { tag: "empty" });
  await page.goto("/students?tab=search&q=zzzz-nobody");
  await expect(page.getByText("No members match these filters")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page).toHaveURL(/\/students\?tab=search$/);
  await expect(page.getByText(/^\d+ members?$/)).toBeVisible();
});

test("an unavailable backend degrades to friendly errors, never a blank page", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\//); // every API call fails on this server, by design
  await expect.poll(async () => (await fetch(`${OFFLINE_WEB_URL}/terms`).catch(() => null))?.status ?? 0, { timeout: 30_000 }).toBe(200);
  await page.goto(`${OFFLINE_WEB_URL}/universities`);
  await expect(page.getByText("Universities didn't load")).toBeVisible();
  await page.goto(`${OFFLINE_WEB_URL}/universities/ut-dallas`);
  await expect(page.getByText("This university didn't load")).toBeVisible();
  await page.goto(`${OFFLINE_WEB_URL}/login`);
  await page.getByLabel("Email").fill("someone@example.com");
  await page.getByLabel("Password").fill("whatever-password-1");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(/Something went wrong on our side|couldn't reach UniBridge/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
});

test("validation failures explain the problem", async ({ page }) => {
  const email = uniqueEmail("validation");
  await register(page, { name: "Val Idation", email });
  await verifyEmail(page, email);
  await page.waitForURL(/\/onboarding$/);
  // Onboarding: a goal is required; impossible years are rejected.
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("Choose at least one option to continue.")).toBeVisible();
  await page.getByRole("button", { name: /Already attending university/ }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("combobox", { name: /Add a university/ }).click();
  await page.getByPlaceholder("University name, city or state").fill("dallas");
  await page.getByRole("option", { name: /Dallas/ }).click();
  await page.getByLabel(/Graduation year/).fill("1800");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("Enter a year between 1950 and 2100.")).toBeVisible();
  await page.getByLabel(/Graduation year/).fill("2028");
  for (let step = 0; step < 4; step += 1) await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Finish and go to my dashboard" }).click();
  await page.waitForURL(/\/dashboard$/);

  // Profile: only https links, length limits mirrored from the API.
  await page.goto("/profile/edit");
  await page.getByRole("button", { name: "Add project" }).click();
  await page.getByLabel("Project name").fill("Robot arm");
  await page.getByLabel("Link (optional)").fill("http://example.com/robot");
  await page.getByLabel("Bio").fill("x".repeat(1001));
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Use a full https:// link.")).toBeVisible();
  await expect(page.getByText("Use at most 1000 characters.")).toBeVisible();
  const stored = await apiJson<{ projects: unknown[]; bio: string | null }>(page, "/profiles/me");
  expect(stored.body).toMatchObject({ projects: [], bio: null });
});

test("database constraint violations surface as clear errors", async ({ page }) => {
  await createMember(page, { tag: "constraint", universities: [{ search: "dallas", name: /The University of Texas at Dallas/ }] });
  const university = (await (await fetch(`${API_URL}/api/v1/universities/ut-dallas`)).json()) as { id: string };
  // A second affiliation with the same university violates a unique constraint -> 409.
  const response = await page.request.post("/api/v1/memberships", {
    headers: await unsafeHeaders(page.context()),
    data: { university_id: university.id, relationship: "alumni" },
  });
  expect(response.status()).toBe(409);
  expect((await response.json()).error.code).toBe("membership_exists");
  const me = await apiJson<{ memberships: unknown[] }>(page, "/auth/me");
  expect(me.body.memberships).toHaveLength(1);
});

test("double-clicking a submit button sends one request", async ({ page }) => {
  await page.goto("/register");
  await fillRegistration(page, { name: "Double Click", email: uniqueEmail("dblclick") });
  let requests = 0;
  page.on("request", (request) => {
    if (request.url().endsWith("/api/v1/auth/register")) requests += 1;
  });
  await page.getByRole("button", { name: "Create account" }).dblclick();
  await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
  expect(requests).toBe(1);
});
