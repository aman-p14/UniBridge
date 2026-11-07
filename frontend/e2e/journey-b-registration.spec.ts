import {
  API_URL,
  apiJson,
  completeOnboarding,
  emailLink,
  fillRegistration,
  PASSWORD,
  signIn,
  signOut,
  uniqueEmail,
  UT_DALLAS,
} from "./support/app";
import { expect, test } from "./support/fixtures";

test("Journey B: register, confirm by email, sign in, navigate, sign out", async ({ page }) => {
  const email = uniqueEmail("newstudent");

  // 1-3. Registration form with client-side validation first.
  await page.goto("/register");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Enter the name other members will see.")).toBeVisible();
  await expect(page.getByText("You must be 18 or older to join the pilot.")).toBeVisible();
  await expect(page.getByText("Please accept the terms and community guidelines.")).toBeVisible();
  await fillRegistration(page, { name: "Riley Registrant", email });
  const registered = page.waitForResponse((r) => r.url().endsWith("/api/v1/auth/register"));
  await page.getByRole("button", { name: "Create account" }).click();
  expect((await registered).status()).toBe(202);
  await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
  await expect(page.getByText(email)).toBeVisible();

  // 4-5. The account exists (it can sign in) and exactly one verification email was generated.
  const outbox = (await (await fetch(`${API_URL}/api/v1/dev/outbox?to=${encodeURIComponent(email)}`)).json()) as { category: string }[];
  expect(outbox.map((row) => row.category)).toEqual(["auth.verify_email"]);
  const link = await emailLink(email, "/verify-email");

  // Unverified accounts may sign in, but can't browse members yet.
  await signIn(page, email);
  await page.waitForURL(/\/onboarding$/);
  expect((await apiJson<{ email_verified: boolean }>(page, "/auth/me")).body.email_verified).toBe(false);
  expect((await apiJson<{ error: { code: string } }>(page, "/students/search")).body.error.code).toBe("email_not_verified");

  // 6. Confirm the email with the emailed link (the token is removed from the address bar).
  await page.goto(link);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await page.waitForURL(/\/onboarding$/);
  expect(page.url()).not.toContain("token=");
  await completeOnboarding(page, { goal: /Already attending university/, universities: [UT_DALLAS] });
  await page.waitForURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { level: 1, name: "Welcome, Riley" })).toBeVisible();

  const me = await apiJson<{ email: string; display_name: string; email_verified: boolean; onboarding_completed: boolean; memberships: { relationship: string; is_primary: boolean }[] }>(page, "/auth/me");
  expect(me.body).toMatchObject({ email, display_name: "Riley Registrant", email_verified: true, onboarding_completed: true });
  expect(me.body.memberships).toEqual([expect.objectContaining({ relationship: "enrolled", is_primary: true })]);

  // 7-9. Sign out and back in; the session survives navigation and hard reloads.
  await signOut(page);
  await signIn(page, email, PASSWORD);
  await page.waitForURL(/\/dashboard$/);
  for (const [route, heading] of [
    ["/students", "Students"],
    ["/profile", "My profile"],
    ["/saved", "Saved"],
    ["/notifications", "Notifications"],
    ["/settings/privacy", "Settings"],
  ] as const) {
    await page.goto(route);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  }
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
  // Header link on desktop, "Home" tab on phones.
  await page.getByRole("link", { name: /^(Dashboard|Home)$/ }).filter({ visible: true }).first().click();
  await expect(page).toHaveURL(/\/dashboard$/);

  // 10. After signing out, protected pages and API calls are refused.
  await signOut(page);
  await page.goto("/profile");
  await expect(page).toHaveURL("/login?next=%2Fprofile");
  const after = await page.request.get("/api/v1/profiles/me");
  expect(after.status()).toBe(401);
});
