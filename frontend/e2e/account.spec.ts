import {
  apiJson,
  createMember,
  emailLink,
  field,
  PASSWORD,
  register,
  signIn,
  signOut,
  uniqueEmail,
  UT_DALLAS,
} from "./support/app";
import { expect, test } from "./support/fixtures";

test("password reset: neutral request, single-use link, old password stops working", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/auth\/(login|reset-password)$/); // wrong old password + reused link, on purpose
  const { email } = await createMember(page, { tag: "reset" });
  await signOut(page);

  for (const address of [email, uniqueEmail("nobody")]) {
    await page.goto("/forgot-password");
    await field(page, "Email").fill(address);
    await page.getByRole("button", { name: "Send reset link" }).click();
    await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
  }
  const link = await emailLink(email, "/reset-password");
  await page.goto(link);
  await expect(page).not.toHaveURL(/token=/); // removed from the address bar after hydration
  await field(page, "New password").fill("reset-new-pass-123");
  await field(page, "Confirm new password").fill("something-else-456");
  await page.getByRole("button", { name: "Update password" }).click();
  await expect(page.getByText("The passwords don't match.")).toBeVisible();
  await field(page, "Confirm new password").fill("reset-new-pass-123");
  await page.getByRole("button", { name: "Update password" }).click();
  await expect(page.getByRole("heading", { name: "Password updated" })).toBeVisible();

  // Reusing the emailed link later (a fresh page load) is rejected by the API.
  await page.goto("/login");
  await page.goto(link);
  await field(page, "New password").fill("another-pass-7890");
  await field(page, "Confirm new password").fill("another-pass-7890");
  await page.getByRole("button", { name: "Update password" }).click();
  await expect(page.getByRole("heading", { name: "This reset link has expired" })).toBeVisible();

  await signIn(page, email, PASSWORD);
  await expect(page.getByText("That email and password don't match an account.")).toBeVisible();
  await signIn(page, email, "reset-new-pass-123");
  await page.waitForURL(/\/dashboard$/);
});

test("resend verification: the newest link works and older ones stop working", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/auth\/verify-email$/); // the superseded link is rejected, on purpose
  const email = uniqueEmail("resend");
  await register(page, { name: "Robin Resend", email });
  const first = await emailLink(email, "/verify-email");
  await signIn(page, email);
  await page.waitForURL(/\/onboarding$/);
  await page.goto("/verify-email");
  await page.getByRole("button", { name: "Send a new confirmation link" }).click();
  // Says a new link was requested, never that it arrived.
  await expect(page.getByRole("status").filter({ hasText: `New link requested for ${email}` })).toBeVisible();
  await expect.poll(async () => (await emailLink(email, "/verify-email")) !== first).toBe(true);
  const second = await emailLink(email, "/verify-email");

  await page.goto(first);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await expect(page.getByRole("heading", { name: "This link is invalid or expired" })).toBeVisible();
  await page.goto(second);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await page.waitForURL(/\/onboarding$/);
  expect((await apiJson<{ email_verified: boolean }>(page, "/auth/me")).body.email_verified).toBe(true);
});

test("change sign-in email with the confirmation link", async ({ page }) => {
  const { email } = await createMember(page, { tag: "chemail" });
  const next = uniqueEmail("moved");
  await page.goto("/settings/account");
  await field(page, "New email").fill(next);
  await page.getByLabel("Current password", { exact: true }).first().fill(PASSWORD);
  await page.getByRole("button", { name: "Change email" }).click();
  await expect(page.getByText(/We sent a confirmation link to/)).toBeVisible();
  // Nothing changes until the new address confirms.
  expect((await apiJson<{ email: string }>(page, "/auth/me")).body.email).toBe(email);
  await page.goto(await emailLink(next, "/confirm-email-change"));
  await page.getByRole("button", { name: "Confirm new email" }).click();
  await expect(page.getByRole("heading", { name: "Email updated" })).toBeVisible();
  expect((await apiJson<{ email: string }>(page, "/auth/me")).body.email).toBe(next);
  await page.goto("/dashboard"); // the confirmation page uses the auth layout (no account menu)
  await signOut(page);
  await signIn(page, next);
  await page.waitForURL(/\/dashboard$/);
});

test("sessions: sign out another device, then this one", async ({ page, browser, guard }) => {
  guard.allow(/\/api\/v1\/auth\/sessions$/); // a refetch in flight when this device signs itself out
  const { email } = await createMember(page, { tag: "sessions" });
  const other = await browser.newContext({ userAgent: "Mozilla/5.0 (Windows NT 10.0) Firefox/140.0" });
  const otherPage = await other.newPage();
  await signIn(otherPage, email);
  await otherPage.waitForURL(/\/dashboard$/);

  await page.goto("/settings/account");
  const otherRow = page.locator("li", { hasText: "Firefox on Windows" });
  await otherRow.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByText("Signed out of that device.")).toBeVisible();
  await expect(otherRow).toHaveCount(0);
  expect((await otherPage.request.get("/api/v1/auth/me")).status()).toBe(401);
  await other.close();

  await page.locator("li", { hasText: "This device" }).getByRole("button", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
  expect((await page.request.get("/api/v1/auth/me")).status()).toBe(401);
});

test("delete account: password required, confirmation, then the account is gone", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/(users\/me\/delete|auth\/login)$/); // wrong password + post-deletion sign-in, on purpose
  const { email } = await createMember(page, { tag: "delete" });
  await page.goto("/settings/account");
  await field(page, "Confirm with your password").fill("wrong-password-1");
  await page.getByRole("button", { name: "Delete my account" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete account" }).click();
  await expect(page.getByText("That password isn't right.")).toBeVisible();
  await field(page, "Confirm with your password").fill(PASSWORD);
  await page.getByRole("button", { name: "Delete my account" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete account" }).click();
  await page.waitForURL(/\/$/);
  await expect(page.getByText("Your account was deleted.")).toBeVisible();
  await signIn(page, email);
  await expect(page.getByText("That email and password don't match an account.")).toBeVisible();
});

test("save and unsave a university and a profile", async ({ page }) => {
  await createMember(page, { tag: "saver" });
  const toggle = async (button: string, path: RegExp) => {
    const done = page.waitForResponse((r) => path.test(r.url()) && ["POST", "DELETE"].includes(r.request().method()));
    await page.getByRole("button", { name: button, exact: true }).click();
    expect((await done).status()).toBe(204);
  };
  await page.goto("/universities/ut-arlington");
  await toggle("Save", /\/universities\/[^/]+\/save$/);
  await expect(page.getByRole("button", { name: "Saved", exact: true })).toBeVisible();
  let saved = await apiJson<{ items: { slug: string }[] }>(page, "/saved/universities");
  expect(saved.body.items.map((u) => u.slug)).toEqual(["ut-arlington"]);
  await toggle("Saved", /\/universities\/[^/]+\/save$/);
  saved = await apiJson<{ items: { slug: string }[] }>(page, "/saved/universities");
  expect(saved.body.items).toEqual([]);

  await page.goto("/students?tab=search&q=Jordan");
  await page.getByRole("article").filter({ hasText: "Jordan (Demo)" }).getByRole("link", { name: /View profile/ }).click();
  await toggle("Save profile", /\/profiles\/[^/]+\/save$/);
  await toggle("Saved", /\/profiles\/[^/]+\/save$/);
  expect((await apiJson<{ items: unknown[] }>(page, "/saved/profiles")).body.items).toEqual([]);
});

test("skills (with catalog suggestions) and intended majors save", async ({ page }) => {
  await createMember(page, { tag: "skills", universities: [UT_DALLAS] });
  await page.goto("/profile/edit");
  const card = (title: string) =>
    page.locator('[data-slot="card"]').filter({ has: page.locator('[data-slot="card-title"]', { hasText: new RegExp(`^${title}$`) }) });
  const suggestions = page.waitForResponse((r) => /\/api\/v1\/skills\?/.test(r.url()));
  await card("Skills").getByLabel("Add a skill").fill("Pyth");
  expect((await suggestions).status()).toBe(200);
  await expect(card("Skills").locator("datalist option[value='Python']")).toHaveCount(1);
  await card("Skills").getByLabel("Add a skill").fill("Python");
  await card("Skills").getByLabel("Add a skill").press("Enter");
  await card("Skills").getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Skills saved.")).toBeVisible();

  await card("Majors you're interested in").getByRole("combobox", { name: "Add a major you're interested in" }).click();
  await page.getByPlaceholder("Major or field").fill("data science");
  await page.getByRole("option", { name: /Data Science/ }).click();
  await card("Majors you're interested in").getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Intended majors saved.")).toBeVisible();

  const profile = await apiJson<{ skills: { name: string }[]; intended_majors: { name: string }[] }>(page, "/profiles/me");
  expect(profile.body.skills.map((s) => s.name)).toEqual(["Python"]);
  expect(profile.body.intended_majors.map((m) => m.name)).toEqual(["Data Science"]);
});
