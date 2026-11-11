import { randomUUID } from "node:crypto";

import type { Browser, Page } from "@playwright/test";

import { apiJson, apiSend, createMember, UT_DALLAS } from "./support/app";
import { expect, test } from "./support/fixtures";

/**
 * Messaging UI quality with real content: layout at desktop and phone widths in light and dark
 * themes (no overflow, composer on screen), accessible names, measured text contrast, keyboard
 * use, and the loading, error, not-found and empty states.
 */

const suffix = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 5);

async function pair(page: Page, browser: Browser, tag: string) {
  const aName = `Avery ${tag} ${suffix()}`;
  await createMember(page, { tag: `${tag}-a`, name: aName, universities: [UT_DALLAS] });
  const aId = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  const context = await browser.newContext();
  const bPage = await context.newPage();
  const bName = `Blake ${tag} ${suffix()}`;
  await createMember(bPage, { tag: `${tag}-b`, name: bName, universities: [UT_DALLAS] });
  const bId = (await apiJson<{ id: string }>(bPage, "/auth/me")).body.id;
  const request = await apiSend<{ id: string }>(page, "POST", "/connections/requests", { recipient_id: bId, reason: "study_partner" });
  await apiSend(bPage, "PATCH", `/connections/requests/${request.body!.id}`, { action: "accept" });
  const conversation = (await apiSend<{ id: string }>(page, "POST", "/conversations", { user_id: bId })).body!.id;
  const send = (who: Page, body: string) => apiSend(who, "POST", `/conversations/${conversation}/messages`, { body, client_message_id: randomUUID() });
  return { aName, bName, aId, bId, bPage, context, conversation, send };
}

/** Interactive elements without an accessible name (same rule as signed-in-pages.spec). */
async function unnamedControls(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const out: string[] = [];
    const selector = '[role="combobox"],[role="switch"],[role="checkbox"],[role="radio"],button,input:not([type="hidden"]),textarea,select,a[href]';
    for (const el of document.querySelectorAll<HTMLElement>(selector)) {
      if (el.getClientRects().length === 0) continue;
      if (el.closest('[aria-hidden="true"], [hidden], [inert]')) continue;
      const role = el.getAttribute("role");
      const isField = ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || role === "combobox";
      const forLabel = el.id ? Array.from(document.querySelectorAll(`label[for="${CSS.escape(el.id)}"]`)).map((l) => l.textContent).join("") : "";
      const name = [el.getAttribute("aria-label"), forLabel, el.closest("label")?.textContent, isField ? "" : el.textContent, el.getAttribute("title")].join("").trim();
      if (!name) out.push(`${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ""}`);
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

/**
 * WCAG contrast of an element's text against what's actually behind it: colors resolved by the
 * browser (canvas converts oklch), translucent backgrounds composited up the tree, and the
 * element's own opacity (and its ancestors') applied to the text.
 */
async function contrast(page: Page, selector: string): Promise<number> {
  return page.locator(selector).first().evaluate((target) => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
    const rgba = (color: string): [number, number, number, number] => {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = "#000";
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      return [r, g, b, a / 255];
    };
    const over = (top: [number, number, number, number], base: [number, number, number]) =>
      [0, 1, 2].map((i) => top[i] * top[3] + base[i] * (1 - top[3])) as [number, number, number];
    const layers: [number, number, number, number][] = [];
    let opacity = 1;
    for (let node: HTMLElement | null = target as HTMLElement; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (layers.length === 0 || layers.at(-1)![3] < 1) {
        const bg = rgba(style.backgroundColor);
        if (bg[3] > 0) layers.push(bg);
      }
      opacity *= Number(style.opacity);
    }
    let behind: [number, number, number] = [255, 255, 255];
    for (const layer of layers.reverse()) behind = over(layer, behind);
    const text = rgba(getComputedStyle(target).color);
    const fg = over([text[0], text[1], text[2], text[3] * opacity], behind);
    const luminance = ([r, g, b]: number[]) => {
      const [R, G, B] = [r, g, b].map((v) => {
        const c = v / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * R + 0.7152 * G + 0.0722 * B;
    };
    const [l1, l2] = [luminance(fg), luminance(behind)].sort((x, y) => y - x);
    return Math.round(((l1 + 0.05) / (l2 + 0.05)) * 100) / 100;
  });
}

test("a real conversation is clean at desktop and phone widths, in light and dark themes, with readable contrast", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const p = await pair(page, browser, "dmui");
  const unbroken = `https://example.edu/${"a".repeat(260)}`;
  await p.send(p.bPage, unbroken);
  await p.send(p.bPage, "Line one\nLine two\nLine three, which is a little longer than the others so it wraps on phones.");
  await p.send(page, "Sounds good. See you at the library!");
  await p.send(p.bPage, "One more unread");

  for (const scheme of ["light", "dark"] as const) {
    for (const width of [1280, 375]) {
      const where = `${scheme} @${width}px`;
      // Light is the default; dark is a choice the member makes in the theme menu (stored by
      // next-themes under "theme"), so set it the way the menu does.
      await page.evaluate((value) => window.localStorage.setItem("theme", value), scheme);
      await page.setViewportSize({ width, height: 800 });

      // Inbox (unread row) first.
      await page.goto("/messages");
      const row = page.getByRole("link", { name: new RegExp(p.bName) });
      await expect(row, where).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.classList.contains("dark")), where).toBe(scheme === "dark");
      const preview = await contrast(page, `a[href="/messages/${p.conversation}"] span.truncate:last-of-type`);
      expect(preview, `inbox preview ${where}`).toBeGreaterThanOrEqual(4.5);

      // The conversation.
      await page.goto(`/messages/${p.conversation}`);
      const thread = page.getByRole("list", { name: `Messages with ${p.bName}` });
      await expect(thread.getByText("One more unread")).toBeVisible();
      await expect(page.getByRole("heading", { level: 2, name: `Conversation with ${p.bName}` })).toBeVisible();
      await expect(page.locator("h1").first()).toBeAttached();
      expect(await duplicateIds(page), `duplicate ids ${where}`).toEqual([]);
      expect(await unnamedControls(page), `unnamed controls ${where}`).toEqual([]);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow, `page overflow ${where}`).toBeLessThanOrEqual(1);
      const scroller = await thread.evaluate((list) => {
        const box = list.closest(".overflow-y-auto") as HTMLElement;
        return box.scrollWidth - box.clientWidth;
      });
      expect(scroller, `thread overflow (long unbroken text) ${where}`).toBeLessThanOrEqual(1);
      const longBubble = thread.locator("li[data-seq] > div > p").filter({ hasText: "aaaa" });
      const bubbleBox = await longBubble.boundingBox();
      expect(bubbleBox && bubbleBox.x + bubbleBox.width <= width, `long bubble stays inside ${where}`).toBe(true);

      // Composer on screen (and above the phone tab bar).
      const composer = page.getByRole("textbox", { name: `Message ${p.bName}` });
      await expect(composer).toBeInViewport();
      const box = (await composer.boundingBox())!;
      if (width === 375) {
        // An open thread hides the bottom tab bar (the back button is the way out), so nothing
        // covers the composer and it sits at the bottom of the screen.
        await expect(page.getByRole("navigation", { name: "Primary" })).toBeHidden();
        expect(box.y + box.height, `composer at the bottom, on screen ${where}`).toBeLessThanOrEqual(800);
        expect(box.y + box.height, `composer at the bottom, on screen ${where}`).toBeGreaterThan(800 - 80);
        await expect(page.getByRole("link", { name: "Back to conversations" })).toBeVisible();
        await expect(page.getByRole("navigation", { name: "Conversations" })).toBeHidden();
      } else {
        await expect(page.getByRole("navigation", { name: "Conversations" })).toBeVisible();
      }

      // Contrast (WCAG AA 4.5:1 for normal-size text).
      const mine = await contrast(page, "li[data-seq] > div.text-right > p");
      const theirs = await contrast(page, "li[data-seq] > div:not(.text-right) > p");
      const time = await contrast(page, "li[data-seq] time");
      expect(mine, `sent bubble ${where}`).toBeGreaterThanOrEqual(4.5);
      expect(theirs, `received bubble ${where}`).toBeGreaterThanOrEqual(4.5);
      expect(time, `timestamp ${where}`).toBeGreaterThanOrEqual(4.5);
      let report: number | null = null;
      if (width === 375) {
        // The Report action is always visible on phones (no hover).
        report = await contrast(page, 'li[data-seq] button:has-text("Report")');
        expect(report, `report action ${where}`).toBeGreaterThanOrEqual(4.5);
      }
      test.info().annotations.push({
        type: "contrast",
        description: `${where}: sent ${mine}, received ${theirs}, timestamp ${time}, inbox preview ${preview}${report === null ? "" : `, report action ${report}`}`,
      });
    }
  }
  await p.context.close();
});

test("the conversation works with the keyboard alone", async ({ page, browser }) => {
  test.setTimeout(120_000);
  const p = await pair(page, browser, "dmkb");
  await p.send(p.bPage, "Ping from Blake");
  await page.goto("/messages");
  // Tab to the conversation in the inbox and open it.
  const link = page.getByRole("link", { name: new RegExp(p.bName) });
  await expect(link).toBeVisible();
  for (let i = 0; i < 60 && !(await link.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("Tab");
  await expect(link).toBeFocused();
  await page.keyboard.press("Enter");
  await page.waitForURL(new RegExp(`/messages/${p.conversation}$`));
  // Focus lands on the conversation heading.
  await expect(page.getByRole("heading", { level: 2, name: `Conversation with ${p.bName}` })).toBeFocused();
  const composer = page.getByRole("textbox", { name: `Message ${p.bName}` });
  for (let i = 0; i < 40 && !(await composer.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("Tab");
  await expect(composer).toBeFocused();
  await page.keyboard.type("Typed with the keyboard");
  await page.keyboard.press("Shift+Enter");
  await page.keyboard.type("second line");
  const sent = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/messages"));
  await page.keyboard.press("Enter");
  expect((await sent).status()).toBe(201);
  await expect(composer).toHaveValue("");
  await expect(composer).toBeFocused(); // ready for the next message
  await expect(page.getByRole("list", { name: `Messages with ${p.bName}` }).getByText(/Typed with the keyboard\s+second line/)).toBeVisible();
  // The per-message Report action is reachable by keyboard too.
  const report = page.getByRole("button", { name: "Report this message" });
  for (let i = 0; i < 40 && !(await report.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("Shift+Tab");
  await expect(report).toBeFocused();
  await expect(report).toBeVisible(); // shown on focus, not only on hover
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog", { name: `Report a message from ${p.bName}` })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await p.context.close();
});

test("loading, error, not-found and empty states", async ({ page, browser, guard }) => {
  test.setTimeout(120_000);
  guard.allow(/\/api\/v1\/conversations/); // the 500s and the 404 below are deliberate
  const p = await pair(page, browser, "dmstate");
  await p.send(p.bPage, "State check");
  const detail = new RegExp(`/api/v1/conversations/${p.conversation}$`);

  // Loading: a skeleton while the conversation loads.
  await page.route(detail, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.continue();
  });
  await page.goto(`/messages/${p.conversation}`);
  await expect(page.locator('[aria-busy="true"][aria-label="Loading"]').first()).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: `Conversation with ${p.bName}` })).toBeVisible();
  await page.unroute(detail);

  // Error: the conversation fails to load, then recovers with Try again.
  await page.route(detail, (route) => route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ error: { code: "internal_error", message: "boom" } }) }));
  await page.goto(`/messages/${p.conversation}`);
  const failed = page.getByRole("alert").filter({ hasText: "Something didn't load" });
  await expect(failed).toBeVisible({ timeout: 15_000 });
  await expect(failed).toContainText("Something went wrong on our side");
  await page.unroute(detail);
  await failed.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { level: 2, name: `Conversation with ${p.bName}` })).toBeVisible();

  // Inbox error and recovery.
  const list = /\/api\/v1\/conversations\?/;
  await page.route(list, (route) => route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ error: { code: "internal_error", message: "boom" } }) }));
  await page.goto("/messages");
  await expect(page.getByText("Your conversations didn't load")).toBeVisible({ timeout: 15_000 });
  await page.unroute(list);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("link", { name: new RegExp(p.bName) })).toBeVisible();

  // Not found: a made-up id.
  await page.goto(`/messages/${randomUUID()}`);
  await expect(page.getByText("We couldn't find that conversation")).toBeVisible();
  await expect(page.getByRole("link", { name: "All conversations" })).toHaveAttribute("href", "/messages");

  // Empty: a member with no conversations.
  const fresh = await browser.newContext();
  const freshPage = await fresh.newPage();
  await createMember(freshPage, { tag: "dmstate-empty", universities: [UT_DALLAS] });
  await freshPage.goto("/messages");
  await expect(freshPage.getByText("No conversations yet")).toBeVisible();
  await expect(freshPage.getByRole("link", { name: "Your connections" })).toHaveAttribute("href", "/connections");
  await fresh.close();
  await p.context.close();
});
