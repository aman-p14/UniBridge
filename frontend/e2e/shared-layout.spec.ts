import type { Page } from "@playwright/test";

import { apiJson, apiSend, createMember, grantStaff, OFFLINE_WEB_URL } from "./support/app";
import { expect, test } from "./support/fixtures";

// Hardening batch 4: shared layout and usability, measured in a real browser.

/** Left edge of the content box of the first centered container inside `selector`. */
function containerLeft(page: Page, selector: string) {
  return page.evaluate((sel) => {
    const root = document.querySelector(sel);
    const box = root ? Array.from(root.querySelectorAll<HTMLElement>("*")).find((el) => /\bmx-auto\b/.test(String(el.className))) : null;
    if (!box) return null;
    return Math.round(box.getBoundingClientRect().left + parseFloat(getComputedStyle(box).paddingLeft));
  }, selector);
}

test("4A · a success toast sits below the header and never blocks the account menu", async ({ page }) => {
  for (const width of [1280, 375]) {
    await page.setViewportSize({ width, height: 800 });
    // Finishing onboarding shows "You're all set. Welcome to UniBridge!".
    await createMember(page, { tag: `toast-${width}` });
    const toast = page.locator("[data-sonner-toast]").first();
    await expect(toast).toBeVisible();
    await page.waitForTimeout(600); // the enter animation
    const geometry = await page.evaluate(() => {
      const header = document.querySelector("body header")!.getBoundingClientRect();
      const t = document.querySelector("[data-sonner-toast]")!.getBoundingClientRect();
      const button = Array.from(document.querySelectorAll("button")).find((b) => /Account menu/.test(b.textContent ?? ""))!.getBoundingClientRect();
      const hit = document.elementFromPoint(button.x + button.width / 2, button.y + button.height / 2);
      const bar = document.querySelector('nav[aria-label="Primary"]');
      const barTop = bar && getComputedStyle(bar).display !== "none" ? bar.getBoundingClientRect().top : null;
      return { toastTop: t.top, toastBottom: t.bottom, headerBottom: header.bottom, hitsToast: Boolean(hit?.closest("[data-sonner-toast]")), barTop };
    });
    expect(geometry.toastTop, `toast below the header @${width}`).toBeGreaterThanOrEqual(geometry.headerBottom);
    expect(geometry.hitsToast, `account menu not covered @${width}`).toBe(false);
    if (geometry.barTop !== null) expect(geometry.toastBottom, `toast clear of the tab bar @${width}`).toBeLessThanOrEqual(geometry.barTop);
    // A real click (no force) reaches the menu while the toast is still on screen.
    await expect(toast).toBeVisible();
    await page.getByRole("button", { name: "Account menu" }).click();
    await expect(page.getByRole("menuitem", { name: "Sign out" })).toBeVisible();
    await page.keyboard.press("Escape");
    await page.context().clearCookies();
  }
});

test("4E · while the API is unreachable the header offers sign-in quickly, and says what's wrong", async ({ page, guard }) => {
  guard.allow(/.*/);
  for (const width of [1280, 375]) {
    await page.setViewportSize({ width, height: 800 });
    const started = Date.now();
    await page.goto(`${OFFLINE_WEB_URL}/universities`);
    const header = page.locator("body header");
    await expect(header.getByRole("link", { name: "Get started" })).toBeVisible({ timeout: 1000 });
    expect(Date.now() - started, `visitor controls within a second @${width}`).toBeLessThan(2000);
    // Unknown, not "signed out" or "signed in": no member controls.
    await expect(header.locator("[data-auth-state]")).toHaveAttribute("data-auth-state", /unknown|signed-out/);
    await expect(header.getByRole("button", { name: /Account menu|Notifications/ })).toHaveCount(0);
    await expect(page.getByText("We couldn't reach UniBridge's servers just now. Please try again in a moment.")).toBeVisible();
  }
});

test("4D · the footer offers sign-up only to visitors", async ({ page }) => {
  await page.goto("/questions");
  const footer = page.getByRole("contentinfo");
  await expect(footer.getByRole("link", { name: "Create an account" })).toBeVisible();
  await expect(footer.getByRole("link", { name: "Sign in" })).toBeVisible();
  await createMember(page, { tag: "footer" });
  await page.goto("/questions");
  await expect(footer.getByRole("link", { name: "Your dashboard" })).toHaveAttribute("href", "/dashboard");
  await expect(footer.getByRole("link", { name: "Your profile" })).toHaveAttribute("href", "/profile");
  await expect(footer.getByRole("link", { name: "Create an account" })).toHaveCount(0);
  await expect(footer.getByRole("link", { name: "Sign in" })).toHaveCount(0);
});

test("4C · a hidden university says what is hidden and links to the setting", async ({ page }) => {
  // A prospective member's university is hidden from their profile by default.
  await createMember(page, { tag: "hidden", universities: [{ search: "dallas", name: /The University of Texas at Dallas/ }] });
  await page.goto("/profile");
  const chip = page.getByRole("link", { name: /^Hidden from your public profile\s*: other members don't see UT Dallas on your profile/ });
  await expect(chip).toBeVisible();
  await expect(chip).toHaveAttribute("href", "/settings/affiliations");
  await expect(page.getByText("Hidden", { exact: true })).toHaveCount(0);
  await chip.click();
  await expect(page).toHaveURL(/\/settings\/affiliations$/);
  await expect(page.getByText("Hidden from profile").first()).toBeVisible();
});

test("4B · settings and moderation navigation wrap on phones: every item and the current one stay visible", async ({ page }) => {
  const { email } = await createMember(page, { tag: "subnav" });
  await grantStaff(page, email, "moderator");
  for (const [url, name] of [
    ["/settings/privacy", "Settings"],
    ["/admin/reports", "Moderation"],
  ] as const) {
    for (const width of [320, 375, 390]) {
      await page.setViewportSize({ width, height: 760 });
      await page.goto(url);
      const nav = page.getByRole("navigation", { name });
      await expect(nav.locator('[aria-current="page"]')).toBeVisible();
      const boxes = await nav.getByRole("link").evaluateAll((links) =>
        links.map((l) => {
          const r = l.getBoundingClientRect();
          return { text: l.textContent, left: r.left, right: r.right, height: r.height, current: l.getAttribute("aria-current") === "page" };
        }),
      );
      for (const box of boxes) {
        expect(box.left, `${box.text} inside @${width} on ${url}`).toBeGreaterThanOrEqual(0);
        expect(box.right, `${box.text} inside @${width} on ${url}`).toBeLessThanOrEqual(width);
        expect(box.height, `${box.text} target @${width}`).toBeGreaterThanOrEqual(40);
      }
      expect(boxes.filter((b) => b.current)).toHaveLength(1);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `no sideways scroll @${width}`).toBeLessThanOrEqual(0);
    }
  }
});

test("4F · the header lines up with page content, signed out and signed in, without wrapping its navigation", async ({ page }) => {
  const check = async (urls: string[], who: string) => {
    for (const width of [1024, 1280, 1440]) {
      await page.setViewportSize({ width, height: 800 });
      for (const url of urls) {
        await page.goto(url);
        await page.waitForLoadState("networkidle");
        const header = await containerLeft(page, "body header");
        const main = await containerLeft(page, "main");
        expect(Math.abs(header! - main!), `${who} ${url} @${width}: header ${header} vs content ${main}`).toBeLessThanOrEqual(1);
        const rows = await page
          .getByRole("navigation", { name: "Main" })
          .getByRole("link")
          .evaluateAll((links) => new Set(links.map((l) => Math.round(l.getBoundingClientRect().top))).size);
        expect(rows, `${who} nav on one row @${width}`).toBe(1);
      }
    }
  };
  await check(["/", "/questions"], "signed out");
  await createMember(page, { tag: "align" });
  await check(["/dashboard", "/profile", "/questions"], "signed in");
});

// Hardening batch 5.

test("5C · signed-in pages have a footer with policies and support, hidden in an open phone conversation", async ({ page, browser }) => {
  await createMember(page, { tag: "appfooter-a" });
  const otherContext = await browser.newContext();
  const other = await otherContext.newPage();
  await createMember(other, { tag: "appfooter-b" });
  const otherId = (await apiJson<{ id: string }>(other, "/auth/me")).body.id;
  const sent = await apiSend<{ id: string }>(page, "POST", "/connections/requests", { recipient_id: otherId, reason: "study_partner", message: "Study group?" });
  expect((await apiSend(other, "PATCH", `/connections/requests/${sent.body!.id}`, { action: "accept" })).status).toBe(200);
  const conversation = (await apiSend<{ id: string }>(page, "POST", "/conversations", { user_id: otherId })).body!.id;
  await otherContext.close();

  for (const width of [1280, 375, 320]) {
    await page.setViewportSize({ width, height: 800 });
    for (const url of ["/dashboard", "/settings/account"]) {
      await page.goto(url);
      const footer = page.getByRole("contentinfo");
      await expect(footer.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
      await expect(footer.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
      await expect(footer.getByRole("link", { name: /@/ })).toHaveAttribute("href", /^mailto:/);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `no sideways scroll @${width}`).toBeLessThanOrEqual(0);
      if (width < 1024) {
        // Scrolled to the end, the footer's links sit above the fixed tab bar. Measure the final
        // layout: while the dashboard's cards are still loading (skeletons), the page is shorter
        // and the data arriving afterwards pushes the footer down past a scroll made too early.
        await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
        const privacy = footer.getByRole("link", { name: "Privacy" });
        await privacy.scrollIntoViewIfNeeded();
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
        await expect
          .poll(() => page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight - window.scrollY))
          .toBeLessThanOrEqual(1);
        const linkBottom = (await privacy.boundingBox())!;
        const bar = (await page.getByRole("navigation", { name: "Primary" }).boundingBox())!;
        expect(linkBottom.y + linkBottom.height, `footer clear of the tab bar @${width}`).toBeLessThanOrEqual(bar.y);
      }
    }
  }
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto(`/messages/${conversation}`);
  await expect(page.getByRole("textbox", { name: /Message/ })).toBeVisible();
  await expect(page.getByRole("contentinfo")).toBeHidden();
});

test("5D · a signed-in member during an outage is told what's happening, and nothing is cleared", async ({ page, guard }) => {
  guard.allow(/.*/);
  await createMember(page, { tag: "outage" });
  const cookiesBefore = (await page.context().cookies()).map((c) => c.name).sort();
  // The offline server shares localhost's cookies, so the member's session goes with them.
  await page.goto(`${OFFLINE_WEB_URL}/questions`);
  const header = page.locator("body header");
  await expect(header.getByRole("status")).toHaveText("We can't reach UniBridge right now, so some things won't load. If you were signed in, your session hasn't been cleared. We'll keep trying.", { timeout: 2000 });
  await expect(header.getByRole("button", { name: /Account menu|Notifications/ })).toHaveCount(0);
  expect((await page.context().cookies()).map((c) => c.name).sort()).toEqual(cookiesBefore);
  // Back on a healthy server the member's own controls return.
  await page.goto("/questions");
  await expect(page.getByRole("button", { name: "Account menu" })).toBeVisible();
  await expect(header.getByRole("status")).toHaveCount(0);
});

test("5E · phone header controls are 44px and the header still fits at 320px", async ({ page }) => {
  for (const width of [320, 375, 390]) {
    await page.setViewportSize({ width, height: 700 });
    await page.goto("/questions");
    const header = page.locator("body header");
    // Below 640px the theme choice moves into the menu sheet.
    await expect(header.getByRole("button", { name: "Change theme" })).toBeHidden();
    for (const control of [header.getByRole("button", { name: "Open menu" }), header.getByRole("link", { name: "Get started" })]) {
      const box = (await control.boundingBox())!;
      expect(box.height, `44px tall @${width}`).toBeGreaterThanOrEqual(44);
      expect(box.x + box.width, `inside the screen @${width}`).toBeLessThanOrEqual(width);
    }
    expect((await header.boundingBox())!.height, `header height @${width}`).toBeLessThanOrEqual(65);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `no sideways scroll @${width}`).toBeLessThanOrEqual(0);
    await header.getByRole("button", { name: "Open menu" }).click();
    const theme = page.getByRole("dialog").getByRole("button", { name: "Change theme" });
    await expect(theme).toBeVisible();
    expect((await theme.boundingBox())!.height, `theme control 44px in the menu @${width}`).toBeGreaterThanOrEqual(44);
    await page.keyboard.press("Escape");
  }
});
