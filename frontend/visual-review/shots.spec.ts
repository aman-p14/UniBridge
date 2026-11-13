// Design-review screenshots on the visual-review dataset (`npm run visual:shots`). Same views,
// sizes (1440×900 and 375×812) and themes as the Phase 6 review; output in
// review/phase-6-screenshots/visual-review/<SHOTS>/ (SHOTS = before | after).
import fs from "node:fs";
import path from "node:path";

import { expect, test, type Browser, type Page } from "@playwright/test";

import { signIn } from "../e2e/support/app";

const ROOT = path.resolve(__dirname, "..", "..", "review");
const DATASET = path.join(ROOT, "visual-review", "dataset.json");
const OUT = path.join(ROOT, "phase-6-screenshots", "visual-review", process.env.SHOTS ?? "after");
const AXE = path.resolve(__dirname, "..", "node_modules", "axe-core", "axe.min.js");
const SIZES = [
  { tag: "desktop", width: 1440, height: 900 },
  { tag: "phone", width: 375, height: 812 },
] as const;

type Dataset = {
  password: string;
  members: Record<string, { name: string; email: string; id: string }>;
  questions: Record<string, string>;
  conversation: string;
};

// axe-core comes with the lint tooling (eslint-plugin-jsx-a11y); no dependency is added for it.
async function axe(page: Page, label: string) {
  if (!fs.existsSync(AXE)) {
    console.log(`AXE ${label}: skipped (axe-core not installed)`);
    return;
  }
  await page.addScriptTag({ path: AXE });
  const ids = await page.evaluate(async () => {
    // @ts-expect-error injected
    const r = await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
    return r.violations.map((v: { id: string }) => v.id);
  });
  console.log(`AXE ${label}: ${ids.length} violations${ids.length ? ` ${ids.join(", ")}` : ""}`);
}

async function shoot(page: Page, name: string, url: string, opts: { full?: boolean; before?: (p: Page) => Promise<void> } = {}) {
  for (const scheme of ["light", "dark"] as const) {
    for (const size of SIZES) {
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.goto(url);
      await page.evaluate((value) => window.localStorage.setItem("theme", value), scheme);
      await page.goto(url);
      await page.waitForLoadState("networkidle");
      await page.waitForTimeout(400);
      if (opts.before) await opts.before(page);
      await page.screenshot({ path: path.join(OUT, `${name}-${size.tag}-${scheme}.png`), fullPage: opts.full ?? true });
      await axe(page, `${name}-${size.tag} (${scheme})`);
    }
  }
}

async function as(browser: Browser, data: Dataset, key: string) {
  const page = await (await browser.newContext()).newPage();
  await signIn(page, data.members[key]!.email, data.password);
  await page.waitForURL(/\/(dashboard|onboarding)$/);
  return page;
}

test("visual-review screenshots", async ({ page, browser }) => {
  expect(fs.existsSync(DATASET), "run `npm run visual:seed` first").toBe(true);
  const data = JSON.parse(fs.readFileSync(DATASET, "utf8")) as Dataset;
  const m = data.members;
  fs.mkdirSync(OUT, { recursive: true });

  const avery = await as(browser, data, "avery");
  await shoot(avery, "profile-connected", `/students/${m.jordan!.id}`);
  await shoot(avery, "profile-connected-menu", `/students/${m.jordan!.id}`, {
    full: false,
    before: async (p) => {
      await p.getByRole("button", { name: `More actions for ${m.jordan!.name}` }).click();
      await p.waitForTimeout(300);
    },
  });
  await shoot(avery, "profile-incoming", `/students/${m.priya!.id}`);
  await shoot(avery, "profile-can-request", `/students/${m.ethan!.id}`);
  await shoot(avery, "profile-rich", `/students/${m.marcus!.id}`);
  await shoot(avery, "own-profile", "/profile");
  await shoot(avery, "questions", "/questions");
  await shoot(avery, "messages-inbox", "/messages", { full: false });
  await shoot(avery, "messages-thread", `/messages/${data.conversation}`, { full: false });
  await shoot(avery, "connections-received", "/connections?tab=received", { full: false });
  await shoot(avery, "dashboard", "/dashboard");

  const jordan = await as(browser, data, "jordan");
  await shoot(jordan, "own-profile-rich", "/profile");

  // Signed out.
  await shoot(page, "question-signed-out", `/questions/${data.questions.workload}`);
  await shoot(page, "home", "/");
});
