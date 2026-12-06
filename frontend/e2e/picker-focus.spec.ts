import { register, uniqueEmail, verifyEmail } from "./support/app";
import { expect, test } from "./support/fixtures";

// A picker closes after a short animation, and only then does focus go back to its button. Opening
// the next picker during that animation must not have it closed again by that late focus return
// (an intermittent Journey A failure: the major picker shut as the search was typed).
test("a picker opened while the previous one is still closing stays open, searches and selects", async ({ page }) => {
  const email = uniqueEmail("picker-race");
  await register(page, { name: "Robin Picker", email });
  await verifyEmail(page, email);
  await page.waitForURL(/\/onboarding$/);
  await page.getByRole("button", { name: /Exploring universities/ }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Your universities" })).toBeVisible();

  await page.getByRole("combobox", { name: /Add a university/ }).click();
  await page.getByPlaceholder("University name, city or state").fill("dallas");
  const university = page.getByRole("option", { name: /The University of Texas at Dallas/ });
  await expect(university).toBeVisible();
  // The moment the university list leaves the page (before its focus return runs), click the
  // major picker that the chosen university adds: the exact order that used to close it.
  await page.evaluate(() => {
    const observer = new MutationObserver((records) => {
      const gone = records.some((record) =>
        [...record.removedNodes].some((node) => node instanceof Element && node.querySelector("[placeholder='University name, city or state']")),
      );
      if (!gone) return;
      observer.disconnect();
      document.querySelector<HTMLButtonElement>("[role='group'] button[role='combobox'][id$='-major']")?.click();
    });
    observer.observe(document.body, { childList: true, subtree: true });
  });
  await university.click();

  const card = page.getByRole("group", { name: /The University of Texas at Dallas/ });
  const major = card.getByRole("combobox", { name: /major/i });
  await expect(major).toHaveAttribute("aria-expanded", "true");
  const searched = page.waitForResponse(
    (response) => response.url().includes("/api/v1/majors?") && new URL(response.url()).searchParams.get("q") === "computer sci",
  );
  await page.getByPlaceholder("Major or field").fill("computer sci");
  expect((await searched).ok()).toBe(true);
  await expect(major).toHaveAttribute("aria-expanded", "true");
  await page.getByRole("option", { name: /Computer Science/ }).click();
  await expect(major).toHaveText(/Computer Science/);
  await expect(major).toHaveAttribute("aria-expanded", "false");
});
