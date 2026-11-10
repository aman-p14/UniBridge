import { DEMO, DEMO_PASSWORD, OFFLINE_WEB_URL, signIn } from "./support/app";
import { expect, test } from "./support/fixtures";

// The homepage search is the hero's primary control, so its edge cases are covered in a real browser.

test("Enter straight after typing searches for what was typed", async ({ page }) => {
  await page.goto("/");
  const box = page.getByRole("combobox", { name: "Search universities" });
  await box.fill("Houston");
  await box.press("Enter"); // no pause: the suggestions' debounce hasn't fired yet
  await expect(page).toHaveURL(/\/universities\?q=Houston$/);
});

test("search results are announced, and the list holds only options", async ({ page }) => {
  await page.goto("/");
  const box = page.getByRole("combobox", { name: "Search universities" });
  await box.fill("dallas");
  const status = page.getByRole("status").filter({ hasText: /found|match/ });
  await expect(status).toHaveText(/^\d+ universit(y|ies) found\. Use the up and down arrow keys to choose one\.$/);
  await expect(box).toHaveAttribute("aria-expanded", "true");
  const listbox = page.getByRole("listbox", { name: "Universities" });
  expect(await listbox.locator(":scope > *").evaluateAll((items) => items.every((item) => item.getAttribute("role") === "option"))).toBe(true);

  await box.fill("zzzz-no-such-place");
  await expect(page.getByRole("status").filter({ hasText: /match/ })).toHaveText("No universities match “zzzz-no-such-place”. Try a city or a shorter name.");
  await expect(box).toHaveAttribute("aria-expanded", "false");
});

test("when the API is unreachable, search says so instead of claiming no match", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\//); // every API call fails on this server, by design
  await page.goto(`${OFFLINE_WEB_URL}/`);
  await page.getByRole("combobox", { name: "Search universities" }).fill("Dallas");
  await expect(page.getByRole("status").filter({ hasText: /available|match/ })).toHaveText(
    "Search isn't available right now. Try again in a moment.",
    { timeout: 15_000 },
  );
  await expect(page.getByText(/No universities match/)).toHaveCount(0);
});

test("the account menu is named by its own text, and still opens", async ({ page }) => {
  await signIn(page, DEMO.maya, DEMO_PASSWORD);
  await page.waitForURL(/\/dashboard$/);
  const button = page.getByRole("button", { name: "Account menu" });
  await expect(button).not.toHaveAttribute("aria-label");
  await button.click();
  await expect(page.getByRole("menuitem", { name: "Sign out" })).toBeVisible();
});
