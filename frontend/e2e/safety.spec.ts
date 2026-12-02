import type { Browser, BrowserContext, Page } from "@playwright/test";

import { apiJson, apiSend, createMember, field, grantRole, grantStaff, PASSWORD, signIn, UT_DALLAS } from "./support/app";
import { expect, isCancelledPrefetch, test } from "./support/fixtures";
import { watchHydration, withUrl } from "./support/diagnostics";

type Member = { context: BrowserContext; page: Page; id: string; email: string; name: string; errors: string[] };

/** A fresh, isolated member in their own browser context. `allowed` = deliberate 4xx responses. */
async function member(browser: Browser, tag: string, name: string, allowed: RegExp[] = []): Promise<Member> {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors: string[] = [];
  watchHydration(page);
  page.on("pageerror", (error) => {
    if (!isCancelledPrefetch(error.message)) errors.push(withUrl(page, error.message));
  });
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(withUrl(page, m.text()));
  });
  page.on("response", (r) => {
    const url = r.url();
    if (r.status() >= 400 && !/\/api\/v1\/(auth|staff)\/me$/.test(url) && !allowed.some((p) => p.test(url))) {
      errors.push(`HTTP ${r.status()} ${r.request().method()} ${url}`);
    }
  });
  const { email } = await createMember(page, { tag, name, universities: [UT_DALLAS] });
  const id = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  return { context, page, id, email, name, errors };
}

const suffix = () => Date.now().toString(36);

async function searchFor(page: Page, name: string) {
  await page.goto(`/students?tab=search&q=${encodeURIComponent(name)}`);
  await expect(page.getByText(/^\d+ members?$|No members match these filters/).first()).toBeVisible();
}

async function recommendedIds(page: Page): Promise<string[]> {
  const recs = await apiJson<{ items: { user: { id: string } }[] }>(page, "/students/recommendations?limit=50");
  return recs.body.items.map((card) => card.user.id);
}

test("Journey A: blocking hides both members from each other and ends their connection, until unblocked", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const a = await member(browser, "block-a", `Avery Shield ${suffix()}`);
  const b = await member(browser, "block-b", `Blake Shield ${suffix()}`, [/\/api\/v1\/profiles\/[^/]+$/]);
  await a.context.close(); // drive A through the guarded `page`
  await signIn(page, a.email);
  await page.waitForURL(/\/dashboard$/);

  // A finds B and they connect.
  await searchFor(page, b.name);
  await page.getByRole("article").filter({ hasText: b.name }).getByRole("button", { name: `Connect with ${b.name}` }).click();
  await page.getByRole("dialog").getByRole("combobox", { name: "Reason" }).click();
  await page.getByRole("option", { name: "Study partner" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Send request" }).click();
  await expect(page.getByText(`Request sent to ${b.name}.`)).toBeVisible();
  await b.page.goto("/connections?tab=received");
  await b.page.getByRole("button", { name: `Accept ${a.name}'s request` }).click();
  await expect(b.page.getByText(`You're now connected with ${a.name}.`)).toBeVisible();
  expect(await recommendedIds(b.page)).not.toContain(a.id); // connected: no longer "recommended"

  // A blocks B from B's profile (after reading what it does).
  await page.goto(`/students/${b.id}`);
  await page.getByRole("button", { name: `More actions for ${b.name}` }).click();
  await page.getByRole("menuitem", { name: `Block ${b.name}` }).click();
  const confirm = page.getByRole("alertdialog", { name: `Block ${b.name}?` });
  await expect(confirm.getByText(`${b.name} isn't notified.`, { exact: false })).toBeVisible();
  await confirm.getByRole("button", { name: "Block", exact: true }).click();
  await page.waitForURL(/\/settings\/blocked$/);
  await expect(page.getByText(`You blocked ${b.name}.`)).toBeVisible();
  // (Scoped to the page: the "You blocked …" toast is a list item too.)
  await expect(page.getByRole("main").getByRole("listitem").filter({ hasText: b.name })).toBeVisible();

  // Gone both ways: search, recommendations, profiles, the connection, requests.
  await searchFor(page, b.name);
  await expect(page.getByRole("article").filter({ hasText: b.name })).toHaveCount(0);
  await searchFor(b.page, a.name);
  await expect(b.page.getByRole("article").filter({ hasText: a.name })).toHaveCount(0);
  expect(await recommendedIds(page)).not.toContain(b.id);
  expect(await recommendedIds(b.page)).not.toContain(a.id);
  await b.page.goto(`/students/${a.id}`);
  await expect(b.page.getByText("This profile isn't available")).toBeVisible();
  for (const viewer of [page, b.page]) {
    expect((await apiJson<{ total: number }>(viewer, "/connections")).body.total).toBe(0);
  }
  const retry = await apiSend(b.page, "POST", "/connections/requests", { recipient_id: a.id, reason: "networking" });
  expect(retry.status).toBe(404); // same answer as for a private or missing profile
  // B can't tell: nothing about a block anywhere. The notifications between them were cleared
  // (B's "connection request", A's "accepted"), and B's own block list is empty.
  for (const viewer of [page, b.page]) {
    expect((await apiJson<{ items: unknown[] }>(viewer, "/notifications")).body.items).toEqual([]);
  }
  expect((await apiJson<{ total: number }>(b.page, "/blocks")).body.total).toBe(0);

  // A unblocks; normal privacy rules apply again (the connection isn't restored).
  await page.goto("/settings/blocked");
  await page.getByRole("button", { name: `Unblock ${b.name}` }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Unblock" }).click();
  await expect(page.getByText(`You unblocked ${b.name}.`)).toBeVisible();
  await expect(page.getByText("You haven't blocked anyone")).toBeVisible();
  await b.page.goto(`/students/${a.id}`);
  await expect(b.page.getByRole("heading", { level: 1, name: new RegExp(a.name) })).toBeVisible();
  await searchFor(page, b.name);
  await expect(page.getByRole("article").filter({ hasText: b.name })).toBeVisible();
  expect((await apiJson<{ total: number }>(page, "/connections")).body.total).toBe(0);

  expect(b.errors).toEqual([]);
  await b.context.close();
});

test("Journeys B and C: a report reaches a moderator, who suspends the account; an admin audits and restores it", async ({ page, browser, guard }) => {
  test.setTimeout(180_000);
  guard.allow(/\/api\/v1\/admin\//); // the reporter is refused staff endpoints, on purpose
  const reporterName = `Riley Reporter ${suffix()}`;
  const { email: reporterEmail } = await createMember(page, { tag: "reporter", name: reporterName });
  const target = await member(browser, "reported", `Taylor Reported ${suffix()}`, [/\/api\/v1\/auth\/login$/]);

  // B. The reporter files a report from the profile and gets a neutral confirmation.
  await page.goto(`/students/${target.id}`);
  await page.getByRole("button", { name: `More actions for ${target.name}` }).click();
  await page.getByRole("menuitem", { name: `Report ${target.name}` }).click();
  const dialog = page.getByRole("dialog", { name: `Report ${target.name}` });
  await dialog.getByRole("button", { name: "Send report" }).click();
  await expect(dialog.getByText("Choose what's wrong.")).toBeVisible();
  await dialog.getByRole("combobox", { name: "What's wrong?" }).click();
  await page.getByRole("option", { name: "Harassment or bullying" }).click();
  await dialog.getByLabel("Details (optional)").fill("Sent me insulting messages after I declined.");
  const sent = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/reports"));
  await page.getByRole("dialog").getByRole("button", { name: "Send report" }).click();
  expect((await sent).status()).toBe(201);
  await expect(page.getByRole("heading", { name: "Thanks, we received your report" })).toBeVisible();
  await page.getByRole("button", { name: "Done" }).click();
  const receipt = await apiJson<{ items: { type: string; title: string }[] }>(page, "/notifications");
  expect(receipt.body.items[0]).toMatchObject({ type: "report_received", title: "We received your report" });
  // Members can't reach staff screens or report data.
  await page.goto("/admin/reports");
  await expect(page.getByText("You don't have access to moderation")).toBeVisible();
  expect((await apiJson(page, "/admin/reports")).status).toBe(401); // no staff session (stage C)
  // The reported member learns nothing.
  const targetFeed = await apiJson<{ items: unknown[] }>(target.page, "/notifications");
  expect(JSON.stringify(targetFeed.body)).not.toContain(reporterName);
  expect(targetFeed.body.items).toEqual([]);

  // C. A moderator (granted through the provisioning CLI) reviews it.
  const moderator = await member(browser, "moderator", `Morgan Reviewer ${suffix()}`) // staff-sounding names are refused at sign-up;
  await grantStaff(moderator.page, moderator.email, "moderator");
  const mod = moderator.page;
  await mod.goto(`/admin/reports?status=any&target_user_id=${target.id}`);
  await expect(mod.getByText("Showing reports about one account.")).toBeVisible();
  await mod.getByRole("link", { name: "Harassment or bullying", exact: true }).click();
  await expect(mod.getByText("Sent me insulting messages after I declined.")).toBeVisible();
  await expect(mod.getByRole("link", { name: reporterName })).toBeVisible();
  await mod.getByRole("button", { name: "Start review" }).click();
  await expect(mod.getByText("Marked as in review.")).toBeVisible();
  await mod.getByLabel("Add a note").fill("Reporter shared consistent details; first report on this account.");
  await mod.getByRole("button", { name: "Add note" }).click();
  await expect(mod.getByText("Note added.")).toBeVisible();
  await expect(mod.getByText("Reporter shared consistent details; first report on this account.")).toBeVisible();

  // Moderators can't disable accounts or suspend for long; a 3-day suspension is allowed.
  await mod.getByRole("combobox", { name: "Decision" }).click();
  await expect(mod.getByRole("option", { name: /Disable the account/ })).toHaveCount(0);
  await mod.getByRole("option", { name: "Suspend for a number of days" }).click();
  await field(mod, "Days").fill("3");
  await field(mod, "Reason (staff only)").fill("Harassment confirmed by the report and history.");
  await mod.getByRole("button", { name: "Review decision" }).click();
  const confirm = mod.getByRole("alertdialog", { name: `Suspend ${target.name} for 3 days?` });
  await confirm.getByRole("button", { name: "Suspend" }).click();
  await expect(mod.getByText("Decision saved. The report is closed.")).toBeVisible();
  await expect(mod.getByText("Resolved: action taken").first()).toBeVisible();

  // The suspended member's open session stops working, and signing in explains why.
  await target.page.goto("/dashboard");
  await target.page.waitForURL(/\/login/);
  await signIn(target.page, target.email);
  await expect(target.page.getByText(/Your account is suspended until .* To ask for a review, email/)).toBeVisible();

  // An admin sees the action in the audit log, then restores the account.
  const admin = await member(browser, "admin", `Alex Keeper ${suffix()}`);
  await grantStaff(admin.page, admin.email, "admin");
  await admin.page.goto("/admin/activity");
  await admin.page.getByRole("tab", { name: "Audit log" }).click();
  await expect(admin.page.getByText("user.suspend").first()).toBeVisible();
  await admin.page.goto(`/admin/users/${target.id}`);
  await expect(admin.page.getByText(/Suspended until/).first()).toBeVisible();
  await admin.page.getByRole("combobox", { name: "Action" }).click();
  await admin.page.getByRole("option", { name: "Reinstate: lift the current restriction" }).click();
  await field(admin.page, "Reason (staff only)").fill("Appeal reviewed: suspension lifted early.");
  await admin.page.getByRole("button", { name: "Review action" }).click();
  await admin.page.getByRole("alertdialog").getByRole("button", { name: "Reinstate" }).click();
  await expect(admin.page.getByText("Action saved.")).toBeVisible();
  const history = await apiJson<{ items: { action: string; moderator: { role: string } }[] }>(
    admin.page,
    `/admin/moderation/actions?target_user_id=${target.id}`,
  );
  expect(history.body.items.map((a) => a.action)).toEqual(["reinstate_user", "resolve_report", "suspend_user"]);

  // Restored: the member signs in and can use member features again.
  await signIn(target.page, target.email, PASSWORD);
  await target.page.waitForURL(/\/dashboard$/);
  expect((await apiJson(target.page, "/students/search?q=a")).status).toBe(200);

  expect(moderator.errors).toEqual([]);
  expect(admin.errors).toEqual([]);
  for (const m of [target, moderator, admin]) await m.context.close();
  void reporterEmail;
});

test("Journey D: members, visitors, forged sessions and moderators can't get past the staff checks", async ({ page, browser, guard }) => {
  test.setTimeout(120_000);
  guard.allow(/\/api\/v1\/admin\//);
  // Unauthenticated.
  expect((await page.request.get("/api/v1/admin/reports")).status()).toBe(401);
  await page.goto("/admin");
  await expect(page).toHaveURL(/\/login\?next=%2Fadmin$/);
  // Forged session cookie.
  const forged = await browser.newContext();
  await forged.addCookies([{ name: "ub_session", value: "forged-token", url: "http://localhost:3100" }]);
  expect((await forged.request.get("http://localhost:3100/api/v1/admin/reports")).status()).toBe(401);
  await forged.close();

  // A member: the page says no, and so does every endpoint (reads and writes). Stage C: the staff
  // service answers 401, since a member has no staff session.
  const { email } = await createMember(page, { tag: "nosy" });
  await page.goto("/admin");
  await expect(page.getByText("You don't have access to moderation")).toBeVisible();
  const me = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  for (const path of ["/admin/overview", "/admin/reports", "/admin/users", "/admin/audit-logs", `/admin/users/${me}`]) {
    expect((await apiJson(page, path)).status, path).toBe(401);
  }
  expect((await apiSend(page, "PATCH", `/admin/users/${me}/role`, { role: "admin" })).status).toBe(401);
  expect((await apiSend(page, "POST", `/admin/users/${me}/actions`, { action: "reinstate", reason: "Let me in." })).status).toBe(401);

  // A moderator (passkey and all) can't make themselves (or anyone) admin, nor read the full log.
  await grantStaff(page, email, "moderator");
  await expect(page.getByText("Recent moderation actions")).toBeVisible();
  expect((await apiSend(page, "PATCH", `/admin/users/${me}/role`, { role: "admin" })).status).toBe(403);
  expect((await apiJson(page, "/admin/audit-logs")).status).toBe(403);
  expect((await apiJson<{ role: string }>(page, "/auth/me")).body.role).toBe("moderator");
  grantRole(email, "user"); // leave the disposable account as a plain member
});
