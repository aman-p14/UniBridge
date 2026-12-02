import type { Page } from "@playwright/test";

import { apiJson, apiSend, createMember, grantRole, grantStaff, UT_DALLAS } from "./support/app";
import { expect, test } from "./support/fixtures";

/** Interactive elements without an accessible name (simplified accessible-name computation). */
async function unnamedControls(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const out: string[] = [];
    const selector = '[role="combobox"],[role="switch"],[role="checkbox"],[role="radio"],button,input:not([type="hidden"]),textarea,select,a[href]';
    for (const el of document.querySelectorAll<HTMLElement>(selector)) {
      if (el.getClientRects().length === 0) continue; // hidden (e.g. preserved pages)
      // Not exposed to assistive technology (e.g. Radix's native <select>/<input> form mirrors).
      if (el.closest('[aria-hidden="true"], [hidden], [inert]')) continue;
      const role = el.getAttribute("role");
      const isField = ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || role === "combobox";
      const byIds = (el.getAttribute("aria-labelledby") ?? "")
        .split(/\s+/)
        .map((id) => (id ? document.getElementById(id)?.textContent ?? "" : ""))
        .join("");
      const forLabel = el.id ? Array.from(document.querySelectorAll(`label[for="${CSS.escape(el.id)}"]`)).map((l) => l.textContent).join("") : "";
      const name = [el.getAttribute("aria-label"), byIds, forLabel, el.closest("label")?.textContent, isField ? "" : el.textContent, el.getAttribute("title")]
        .join("")
        .trim();
      if (!name) out.push(`${el.tagName.toLowerCase()}${role ? `[role=${role}]` : ""}${el.id ? `#${el.id}` : ""}`);
    }
    return out;
  });
}

async function duplicateIds(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const counts = new Map<string, number>();
    for (const el of document.querySelectorAll("[id]")) counts.set(el.id, (counts.get(el.id) ?? 0) + 1);
    return [...counts].filter(([, n]) => n > 1).map(([id]) => id);
  });
}

test("every signed-in page loads cleanly at desktop, tablet and phone widths", async ({ page }) => {
  test.setTimeout(180_000);
  await createMember(page, { tag: "sweep", goal: /Already attending university/, universities: [UT_DALLAS] });
  const search = await apiJson<{ items: { user: { id: string; display_name: string } }[] }>(page, "/students/search?q=Maya");
  const maya = search.body.items.find((c) => c.user.display_name === "Maya (Demo)");
  expect(maya, "demo student to open").toBeTruthy();
  const questions = await apiJson<{ items: { id: string }[] }>(page, "/questions?limit=1");
  expect(questions.body.items.length, "a question to open").toBeGreaterThan(0);

  const routes = [
    "/dashboard",
    "/students",
    "/students?tab=search",
    `/students/${maya!.user.id}`,
    "/connections",
    "/connections?tab=received",
    "/connections?tab=sent",
    "/messages",
    "/profile",
    "/profile/edit",
    "/saved",
    "/notifications",
    "/settings/account",
    "/settings/affiliations",
    "/settings/privacy",
    "/settings/notifications",
    "/settings/blocked",
    "/questions/ask",
    "/admin", // a member sees the permission-denied state
    "/verify-university", // without a token: explains the link can't be used
    // Public pages, loaded in full while signed in (personalized parts hydrate after load).
    "/universities",
    "/universities/ut-dallas",
    "/universities/ut-arlington",
    "/questions",
    `/questions/${questions.body.items[0]!.id}`,
    "/",
  ];
  for (const width of [1280, 768, 375]) {
    await page.setViewportSize({ width, height: 900 });
    for (const route of routes) {
      await page.goto(route);
      await page.waitForLoadState("networkidle");
      const heading = page.locator("h1").first();
      // /verify-university's page heading is screen-reader-only (its title is in the card).
      if (route === "/verify-university") await expect(heading, route).toBeAttached();
      else await expect(heading, route).toBeVisible();
      expect(await duplicateIds(page), `duplicate ids on ${route}`).toEqual([]);
      expect(await unnamedControls(page), `unnamed controls on ${route} @${width}px`).toEqual([]);
      if (width < 1280) {
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `horizontal overflow on ${route} @${width}px`).toBeLessThanOrEqual(1);
      }
    }
  }
  // /settings redirects to its first section; /onboarding sends finished members on.
  await page.goto("/settings");
  await expect(page).toHaveURL(/\/settings\/account$/);
  await page.goto("/onboarding");
  await expect(page).toHaveURL(/\/dashboard$/);
});

test("staff pages load cleanly at desktop, tablet and phone widths", async ({ page }) => {
  test.setTimeout(180_000);
  const { email } = await createMember(page, { tag: "staffsweep", goal: /Already attending university/, universities: [UT_DALLAS] });
  await grantStaff(page, email, "moderator");
  // Something to look at: a report about a demo student (filed by this disposable account).
  const search = await apiJson<{ items: { user: { id: string; display_name: string } }[] }>(page, "/students/search?q=Jordan");
  const jordan = search.body.items.find((c) => c.user.display_name === "Jordan (Demo)");
  expect(jordan, "demo student to report").toBeTruthy();
  const filed = await apiSend<{ id: string }>(page, "POST", "/reports", { target_type: "user", target_id: jordan!.user.id, reason: "spam" });
  expect([201, 409]).toContain(filed.status); // 409: already reported in an earlier run
  const reports = await apiJson<{ items: { id: string }[] }>(page, `/admin/reports?target_user_id=${jordan!.user.id}&limit=1`);
  const reportId = reports.body.items[0]!.id;

  // A fictional email-domain candidate (RFC 2606 reserved name) for the domain detail page.
  const candidate = await apiSend<{ id: string }>(page, "POST", "/admin/email-domains", {
    domain: `sweep-${Date.now().toString(36)}.example.net`,
  });
  expect(candidate.status).toBe(201);

  const routes = [
    "/admin",
    "/admin/reports",
    `/admin/reports/${reportId}`,
    "/admin/users",
    `/admin/users/${jordan!.user.id}`,
    "/admin/activity",
    "/admin/domains",
    `/admin/domains/${candidate.body!.id}`,
    "/admin/domains/requests",
    "/admin/domains/reviews",
    "/admin/domains/groups",
  ];
  for (const width of [1280, 768, 375]) {
    await page.setViewportSize({ width, height: 900 });
    for (const route of routes) {
      await page.goto(route);
      await page.waitForLoadState("networkidle");
      await expect(page.getByRole("heading", { level: 1, name: "Moderation" }), route).toBeVisible();
      await expect(page.getByText("You don't have access to moderation"), route).toHaveCount(0);
      expect(await duplicateIds(page), `duplicate ids on ${route}`).toEqual([]);
      expect(await unnamedControls(page), `unnamed controls on ${route} @${width}px`).toEqual([]);
      if (width < 1280) {
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `horizontal overflow on ${route} @${width}px`).toBeLessThanOrEqual(1);
      }
    }
  }
  grantRole(email, "user");
});

