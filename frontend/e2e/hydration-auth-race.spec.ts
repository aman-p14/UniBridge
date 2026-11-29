import type { Page } from "@playwright/test";

import { createMember, register, uniqueEmail, verifyEmail } from "./support/app";
import { expect, test } from "./support/fixtures";

/**
 * Hydration reliability (D4c §8b): forces the race behind the intermittent React #418. The
 * page's own code is held back until the header has already put the member in the shared query
 * cache, so the guarded section hydrates with data the server render didn't have. Before the fix
 * this failed every time at /questions/ask; the console guard (support/fixtures) fails the test
 * on any hydration error. The delay is how the race is forced, not a wait for a result.
 */

const HOLD_MS = 2500;

/** Hold back every JS chunk containing `marker` (the page's own client code) by HOLD_MS. */
async function holdPageCode(page: Page, marker: string): Promise<() => number> {
  let held = 0;
  await page.route(/\/_next\/static\/chunks\/.*\.js$/, async (route) => {
    const response = await route.fetch();
    const body = await response.text();
    if (body.includes(marker)) {
      held += 1;
      await new Promise((resolve) => setTimeout(resolve, HOLD_MS));
    }
    await route.fulfill({ response, body });
  });
  return () => held;
}

test("/questions/ask hydrates cleanly when the member is cached before the page's code", async ({ page }) => {
  await createMember(page, { tag: "race-ask", name: "Riley Race" });
  const held = await holdPageCode(page, "Ask about a university");
  await page.goto("/questions/ask");
  await expect(page.getByRole("heading", { name: "Ask a question" })).toBeVisible();
  expect(held(), "the race was forced").toBeGreaterThan(0);
});

test("an authenticated application route (/dashboard) hydrates cleanly under the same race", async ({ page }) => {
  await createMember(page, { tag: "race-app", name: "Riley Race" });
  const held = await holdPageCode(page, "Your next steps, people to meet");
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: /^Welcome, Riley/ })).toBeVisible();
  expect(held(), "the race was forced").toBeGreaterThan(0);
});

test("onboarding hydrates cleanly under the same race", async ({ page }) => {
  const email = uniqueEmail("race-onb");
  await register(page, { name: "Riley Race", email });
  await verifyEmail(page, email);
  await page.waitForURL(/\/onboarding$/);
  const held = await holdPageCode(page, "What brings you to UniBridge");
  await page.goto("/onboarding");
  await expect(page.getByRole("heading", { name: "What brings you to UniBridge?" })).toBeVisible();
  expect(held(), "the race was forced").toBeGreaterThan(0);
});

test("a signed-out visitor at /questions/ask is sent to sign in and sees nothing private", async ({ page }) => {
  await page.goto("/questions/ask");
  await expect(page).toHaveURL(/\/login\?next=%2Fquestions%2Fask/);
  await expect(page.getByRole("heading", { name: "Ask a question" })).toHaveCount(0);
});
