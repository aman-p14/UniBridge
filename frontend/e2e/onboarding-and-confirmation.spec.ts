import type { Page } from "@playwright/test";

import { apiJson, apiSend, createMember, emailLink, register, signIn, uniqueEmail, verifyEmail } from "./support/app";
import { expect, test } from "./support/fixtures";

// Phase 5: onboarding progress (refresh, Finish later, completion, sign-out, account switching),
// the email-confirmation experience, and the first-user dashboard. Disposable accounts only.

const DRAFT_KEY = "ub_onboarding_draft";
const savedDraft = (page: Page) =>
  page.evaluate((key) => {
    const raw = sessionStorage.getItem(key);
    return raw ? (JSON.parse(raw) as { userId: string; step: number }) : null;
  }, DRAFT_KEY);

/** Register, confirm and land on step 2 with UT Dallas added. */
async function startOnboarding(page: Page, tag: string) {
  const email = uniqueEmail(tag);
  await register(page, { name: `E2E ${tag}`, email });
  await verifyEmail(page, email);
  await page.waitForURL(/\/onboarding$/);
  await page.getByRole("button", { name: /Exploring universities/ }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Your universities" })).toBeVisible();
  await page.getByRole("combobox", { name: /Add a university/ }).click();
  await page.getByPlaceholder("University name, city or state").fill("dallas");
  await page.getByRole("option", { name: /The University of Texas at Dallas/ }).click();
  await expect(page.getByRole("group", { name: /The University of Texas at Dallas/ })).toBeVisible();
  return email;
}

test("onboarding keeps its progress through a refresh, and Finish later comes back to it without a loop", async ({ page }) => {
  await startOnboarding(page, "p5refresh");
  // Keyboard: Tab from the picker reaches the university's own fields (it used to skip them).
  await page.getByRole("combobox", { name: /Add a university/ }).focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Remove The University of Texas at Dallas" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("combobox", { name: "Your relationship" })).toBeFocused();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Academic information" })).toBeVisible();

  // Refresh: same step, same answers.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Academic information" })).toBeVisible();
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page.getByRole("group", { name: /The University of Texas at Dallas/ })).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();

  // Finish later: public pages work, with a way back; app pages return to the same step.
  await page.getByRole("link", { name: "Finish later" }).click();
  await expect(page).toHaveURL(/\/universities$/);
  await expect(page.getByText("Finish setting up your profile to use your dashboard")).toBeVisible();
  await page.waitForTimeout(1500);
  await expect(page).toHaveURL(/\/universities$/); // stays put: no redirect back
  await page.getByRole("link", { name: "Continue setting up" }).click();
  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByRole("heading", { name: "Academic information" })).toBeVisible();
  await page.getByRole("link", { name: "Finish later" }).click();
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByRole("heading", { name: "Academic information" })).toBeVisible();
  await page.waitForTimeout(1500);
  await expect(page).toHaveURL(/\/onboarding$/); // and stays there

  // Completion clears the saved answers.
  for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Finish and go to my dashboard" }).click();
  await page.waitForURL(/\/dashboard$/);
  expect(await savedDraft(page)).toBeNull();
});

test("signing out of onboarding forgets the saved answers", async ({ page }) => {
  await startOnboarding(page, "p5signout");
  expect(await savedDraft(page)).not.toBeNull();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.waitForURL(/\/$/);
  expect(await savedDraft(page)).toBeNull();
});

test("a different account on the same tab never sees another member's answers", async ({ page, guard }) => {
  // Ending the session under an open page: its next profile read is refused, as it would be for real.
  guard.allow(/\/api\/v1\/profiles\/me$/);
  // Second account first: registered and confirmed, onboarding not started.
  const other = uniqueEmail("p5other");
  await register(page, { name: "E2E Other", email: other });
  await verifyEmail(page, other);
  await page.waitForURL(/\/onboarding$/);
  await page.context().clearCookies();

  await startOnboarding(page, "p5first");
  const first = await savedDraft(page);
  expect(first?.step).toBe(1);
  // The session ends without signing out (an expired session, a shared computer), then someone else signs in.
  await page.context().clearCookies();
  await signIn(page, other);
  await page.waitForURL(/\/onboarding$/);
  await expect(page.getByRole("heading", { name: "What brings you to UniBridge?" })).toBeVisible();
  const now = await savedDraft(page);
  expect(now?.userId).not.toBe(first?.userId);
  expect(now?.step).toBe(0);
});

test("email confirmation says what happened and every link state recovers", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/auth\/verify-email$/); // superseded and spent links are rejected, on purpose
  const email = uniqueEmail("p5confirm");
  await register(page, { name: "E2E Confirm", email });
  await expect(page.getByText(/asked our email service to send a confirmation link/)).toBeVisible();
  await expect(page.getByText(/We sent a confirmation link/)).toHaveCount(0);
  const first = await emailLink(email, "/verify-email");

  // Resending needs a session: sign in, then request a new link.
  await page.getByRole("link", { name: "Sign in to request a new link" }).click();
  await expect(page).toHaveURL(/\/login\?next=%2Fverify-email$/);
  await signIn(page, email, undefined, "/verify-email");
  await page.waitForURL(/\/verify-email$/);
  await expect(page.getByRole("heading", { name: "Confirm your email" })).toBeVisible();
  await page.getByRole("button", { name: "Send a new confirmation link" }).click();
  await expect(page.getByRole("status").filter({ hasText: `New link requested for ${email}` })).toBeVisible();
  await expect.poll(async () => (await emailLink(email, "/verify-email")) !== first).toBe(true);
  const second = await emailLink(email, "/verify-email");

  // The superseded link: invalid or expired, with a way to get a new one.
  await page.goto(first);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await expect(page.getByRole("heading", { name: "This link is invalid or expired" })).toBeVisible();
  // The newest link confirms; opening it again afterwards says it's done.
  await page.goto(second);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await page.waitForURL(/\/onboarding$/);
  await page.goto(second);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await expect(page.getByRole("heading", { name: "Your email is already confirmed" })).toBeVisible();
});

test("the first-user dashboard shows real next steps and what's waiting", async ({ page, browser }) => {
  await createMember(page, { tag: "p5dash" });
  const me = (await apiJson<{ id: string }>(page, "/auth/me")).body;
  const nextSteps = page.getByRole("region", { name: "Next steps" });
  await expect(nextSteps.getByText("Add your university", { exact: true })).toBeVisible();
  await expect(nextSteps.getByRole("link", { name: "Add a university" })).toHaveAttribute("href", "/settings/affiliations");
  await expect(page.getByRole("region", { name: "Waiting on you" })).toHaveCount(0); // nothing waiting, nothing shown

  // Someone sends a real request: it appears, with who it's from.
  const sender = await browser.newContext();
  const senderPage = await sender.newPage();
  const { name } = await createMember(senderPage, { tag: "p5sender" });
  const sent = await apiSend(senderPage, "POST", "/connections/requests", { recipient_id: me.id, reason: "ask_question", message: "Hi! Could I ask about UT Dallas?" });
  expect(sent.status).toBe(201);
  await sender.close();
  await page.reload();
  const waiting = page.getByRole("region", { name: "Waiting on you" });
  await expect(waiting.getByText("1 connection request")).toBeVisible();
  await expect(waiting.getByText(`newest from ${name}`)).toBeVisible();
  await expect(waiting.getByRole("link", { name: "Review requests" })).toHaveAttribute("href", "/connections?tab=received");
});
