import type { Locator, Page } from "@playwright/test";

import { createMember } from "./support/app";
import { expect, test } from "./support/fixtures";

/*
 * Keyboard focus must be visible and distinguishable (WCAG 2.2 AA: 2.4.7 Focus Visible, 1.4.11
 * Non-text Contrast) and must not end up hidden behind the sticky header or the phone tab bar
 * (2.4.11 Focus Not Obscured).
 *
 * The indicator is measured as rendered, not from class names: the same region is captured with the
 * control unfocused and focused, and the pixels that changed are the indicator. Their contrast is
 * taken against what they cover (the adjacent background), and the thickness is the longest run of
 * changed pixels at 3:1 or more across the control's left edge.
 */

const MIN_CONTRAST = 3;
const MIN_THICKNESS = 2;

type Measured = { changed: number; contrast: number; thickness: number };

async function capture(page: Page, region: { x: number; y: number; width: number; height: number }) {
  return (await page.screenshot({ clip: region, animations: "disabled" })).toString("base64");
}

/** Compares two PNG captures in the page (canvas), so no image library is needed. */
function compare(page: Page, before: string, after: string, edgeX: number, midY: number): Promise<Measured> {
  return page.evaluate(
    async ({ before, after, edgeX, midY }) => {
      const load = (b64: string) =>
        new Promise<ImageData>((resolve, reject) => {
          const img = new Image();
          img.onload = () => {
            const canvas = document.createElement("canvas");
            canvas.width = img.width;
            canvas.height = img.height;
            const ctx = canvas.getContext("2d")!;
            ctx.drawImage(img, 0, 0);
            resolve(ctx.getImageData(0, 0, img.width, img.height));
          };
          img.onerror = reject;
          img.src = `data:image/png;base64,${b64}`;
        });
      const [a, b] = await Promise.all([load(before), load(after)]);
      const lum = (r: number, g: number, bl: number) => {
        const c = [r, g, bl].map((v) => {
          const s = v / 255;
          return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * c[0]! + 0.7152 * c[1]! + 0.0722 * c[2]!;
      };
      const ratio = (i: number) => {
        const la = lum(a.data[i]!, a.data[i + 1]!, a.data[i + 2]!);
        const lb = lum(b.data[i]!, b.data[i + 1]!, b.data[i + 2]!);
        return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
      };
      // Pixels that visibly changed when focus arrived, and their contrast against what was there.
      const contrasts: number[] = [];
      for (let i = 0; i < a.data.length; i += 4) {
        if (Math.abs(a.data[i]! - b.data[i]!) + Math.abs(a.data[i + 1]! - b.data[i + 1]!) + Math.abs(a.data[i + 2]! - b.data[i + 2]!) > 24) {
          contrasts.push(ratio(i));
        }
      }
      contrasts.sort((x, y) => y - x);
      // The indicator's own colour, ignoring anti-aliased edge pixels: the 25th-strongest percentile.
      const contrast = contrasts.length ? contrasts[Math.floor(contrasts.length * 0.25)]! : 1;
      // Thickness: the longest run of strong pixels on a horizontal line across the left edge.
      let run = 0;
      let best = 0;
      for (let x = Math.max(0, edgeX - 8); x < Math.min(a.width, edgeX + 8); x++) {
        const i = (midY * a.width + x) * 4;
        if (ratio(i) >= 3) {
          run++;
          best = Math.max(best, run);
        } else run = 0;
      }
      return { changed: contrasts.length, contrast: Math.round(contrast * 100) / 100, thickness: best };
    },
    { before, after, edgeX, midY },
  );
}

/** Focus `target` the way a keyboard user would and measure the indicator drawn around `area`. */
async function measureFocus(page: Page, target: Locator, area: Locator = target): Promise<Measured> {
  await target.scrollIntoViewIfNeeded();
  await page.mouse.move(0, 0);
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  // A keypress first, so programmatic focus counts as keyboard focus (:focus-visible).
  await page.keyboard.press("Shift");
  await page.waitForTimeout(250);
  const box = (await area.boundingBox())!;
  const pad = 8;
  const region = {
    x: Math.max(0, Math.floor(box.x - pad)),
    y: Math.max(0, Math.floor(box.y - pad)),
    width: Math.ceil(box.width + pad * 2),
    height: Math.ceil(box.height + pad * 2),
  };
  const before = await capture(page, region);
  await target.focus();
  await page.waitForTimeout(300);
  const after = await capture(page, region);
  const edgeX = Math.round(box.x - region.x);
  const midY = Math.round(box.y - region.y + box.height / 2);
  return compare(page, before, after, edgeX, midY);
}

async function setTheme(page: Page, scheme: "light" | "dark", url: string) {
  await page.goto(url);
  await page.evaluate((value) => window.localStorage.setItem("theme", value), scheme);
  await page.reload();
}

type Probe = { name: string; target: (page: Page) => Locator; area?: (page: Page) => Locator };

async function checkProbes(page: Page, url: string, probes: Probe[], where: string) {
  for (const scheme of ["light", "dark"] as const) {
    await setTheme(page, scheme, url);
    for (const probe of probes) {
      const target = probe.target(page);
      await expect(target, `${probe.name} (${where}, ${scheme})`).toBeVisible();
      const m = await measureFocus(page, target, probe.area?.(page));
      const label = `${probe.name} (${where}, ${scheme}): ${JSON.stringify(m)}`;
      test.info().annotations.push({ type: "focus", description: label });
      expect(m.changed, `indicator drawn: ${label}`).toBeGreaterThan(0);
      expect(m.contrast, `indicator contrast ≥ ${MIN_CONTRAST}:1: ${label}`).toBeGreaterThanOrEqual(MIN_CONTRAST);
      expect(m.thickness, `indicator ≥ ${MIN_THICKNESS}px: ${label}`).toBeGreaterThanOrEqual(MIN_THICKNESS);
    }
  }
}

test("focus indicators on public pages are visible, 3:1 and at least 2px, in both themes", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1280, height: 900 });
  await checkProbes(
    page,
    "/login",
    [
      { name: "email field", target: (p) => p.getByLabel("Email") },
      { name: "show password", target: (p) => p.getByRole("button", { name: "Show password" }) },
      { name: "primary button", target: (p) => p.getByRole("button", { name: "Sign in" }) },
      { name: "text link", target: (p) => p.getByRole("link", { name: "Forgot password?" }) },
    ],
    "login",
  );
  await checkProbes(
    page,
    "/questions",
    [
      { name: "nav link", target: (p) => p.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Questions" }) },
      { name: "select", target: (p) => p.getByRole("combobox", { name: "Sort by" }) },
      { name: "checkbox", target: (p) => p.getByRole("checkbox", { name: "Unanswered only" }) },
      {
        name: "question row (stretched link)",
        target: (p) => p.getByRole("article").first().getByRole("heading").getByRole("link"),
        area: (p) => p.getByRole("article").first(),
      },
      { name: "footer link", target: (p) => p.getByRole("contentinfo").getByRole("link", { name: "Privacy" }) },
    ],
    "questions",
  );
});

test("focus indicators on signed-in controls are visible, 3:1 and at least 2px, in both themes", async ({ page }) => {
  test.setTimeout(240_000);
  await createMember(page, { tag: "focus" });
  await page.setViewportSize({ width: 1280, height: 900 });
  await checkProbes(
    page,
    "/settings/privacy",
    [
      { name: "switch", target: (p) => p.getByRole("switch").first() },
      { name: "radio", target: (p) => p.getByRole("radio").first() },
      { name: "settings nav link", target: (p) => p.getByRole("navigation", { name: "Settings" }).getByRole("link").first() },
    ],
    "settings",
  );
  await checkProbes(
    page,
    "/students",
    [
      { name: "tab", target: (p) => p.getByRole("tab", { name: /Search/ }) },
      {
        name: "student card (stretched link)",
        target: (p) => p.getByRole("article").first().getByRole("heading").getByRole("link"),
        area: (p) => p.getByRole("article").first(),
      },
      { name: "outline button", target: (p) => p.getByRole("article").first().getByRole("button", { name: /^Connect/ }) },
    ],
    "students",
  );
});

test("a focused element is never hidden behind the sticky header or the phone tab bar", async ({ page }) => {
  test.setTimeout(180_000);
  await createMember(page, { tag: "obscured" });
  for (const url of ["/settings/privacy", "/questions"]) {
    await page.setViewportSize({ width: 375, height: 700 });
    await page.goto(url);
    await page.waitForLoadState("networkidle");
    const hidden: string[] = [];
    const partly: string[] = [];
    // Forward to the end, then back to the top: both directions scroll the page under the bars.
    for (const key of [...Array(45).fill("Tab"), ...Array(45).fill("Shift+Tab")] as string[]) {
      await page.keyboard.press(key);
      const state = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el || el === document.body) return null;
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) return null;
        const header = document.querySelector("body header")?.getBoundingClientRect();
        const bar = document.querySelector('nav[aria-label="Primary"]');
        const tab = bar && getComputedStyle(bar).display !== "none" ? bar.getBoundingClientRect() : null;
        const top = header ? Math.max(r.top, header.bottom) : r.top;
        const bottom = tab ? Math.min(r.bottom, tab.top) : r.bottom;
        const name = (el.getAttribute("aria-label") || el.innerText || el.tagName).trim().slice(0, 40);
        // Elements inside the header or tab bar themselves are never obscured by them, and fixed
        // elements drawn above them (the skip link, open dialogs) aren't scrolled underneath.
        if (el.closest("body header") || (bar && bar.contains(el))) return null;
        for (let node: HTMLElement | null = el; node; node = node.parentElement) {
          if (getComputedStyle(node).position === "fixed") return null;
        }
        return { name, visible: bottom - top, height: r.height };
      });
      if (!state) continue;
      if (state.visible <= 0) hidden.push(`${key} → ${state.name}`);
      else if (state.visible < state.height - 1) partly.push(`${key} → ${state.name}`);
    }
    test.info().annotations.push({ type: "obscured", description: `${url}: hidden ${hidden.length}, partly ${partly.length}` });
    expect(hidden, `fully hidden focus on ${url}`).toEqual([]);
    expect(partly, `partly hidden focus on ${url}`).toEqual([]);
  }
});
