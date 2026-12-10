import { readdirSync, statSync } from "node:fs";
import path from "node:path";

import { API_URL, DEMO, DEMO_PASSWORD, signIn } from "./support/app";
import { expect, test } from "./support/fixtures";

/** Every page in the App Router tree (route groups removed), discovered from the file system. */
function appRoutes(): string[] {
  const root = path.join(__dirname, "..", "app");
  const routes: string[] = [];
  const walk = (dir: string) => {
    for (const entry of readdirSync(dir)) {
      const full = path.join(dir, entry);
      if (statSync(full).isDirectory()) walk(full);
      else if (entry === "page.tsx") {
        const segments = path.relative(root, dir).split(path.sep).filter((s) => s && !/^\(.*\)$/.test(s));
        routes.push(`/${segments.join("/")}`);
      }
    }
  };
  walk(root);
  return routes.sort();
}

/** Mirrors PROTECTED_PREFIXES in proxy.ts (pages that need a session). */
const PROTECTED = ["/dashboard", "/students", "/connections", "/messages", "/admin", "/notifications", "/profile", "/saved", "/settings", "/onboarding", "/questions/ask", "/verify-university"];
const isProtected = (route: string) => PROTECTED.some((p) => route === p || route.startsWith(`${p}/`));

async function universitySlugs(): Promise<string[]> {
  const page = (await (await fetch(`${API_URL}/api/v1/universities?limit=100`)).json()) as { items: { slug: string }[] };
  return page.items.map((u) => u.slug);
}

/** A few public questions (the demo seed adds one labelled "(Demo)"). */
async function questionIds(): Promise<string[]> {
  const page = (await (await fetch(`${API_URL}/api/v1/questions?limit=3`)).json()) as { items: { id: string }[] };
  return page.items.map((q) => q.id);
}

test("the App Router tree has the expected pages", () => {
  const routes = appRoutes();
  expect(routes.length).toBeGreaterThanOrEqual(27);
  for (const route of ["/", "/universities", "/universities/[slug]", "/login", "/register", "/dashboard", "/students", "/students/[id]", "/questions", "/questions/[id]", "/questions/ask"]) {
    expect(routes).toContain(route);
  }
});

test("routes that used to 404 now render", async ({ page }) => {
  for (const [route, heading] of [
    ["/universities", "Explore universities"],
    ["/login", "Welcome back"],
    ["/register", "Create your account"],
    ["/login?next=%2Fstudents", "Welcome back"],
  ] as const) {
    const response = await page.goto(route);
    expect(response?.status(), route).toBe(200);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  }
  // ...and /login?next=/students really continues to /students after signing in.
  await signIn(page, DEMO.maya, DEMO_PASSWORD, "/students");
  await page.waitForURL(/\/students$/);
  await expect(page.getByRole("heading", { level: 1, name: "Students" })).toBeVisible();
});

test("every public page renders and every internal link on them resolves", async ({ page }) => {
  const slugs = await universitySlugs();
  expect(slugs.length).toBeGreaterThan(0);
  const questions = await questionIds();
  expect(questions.length).toBeGreaterThan(0);
  const pages = appRoutes()
    .filter((route) => !isProtected(route))
    .flatMap((route) =>
      route === "/universities/[slug]"
        ? slugs.map((slug) => `/universities/${slug}`)
        : route === "/questions/[id]"
          ? questions.map((id) => `/questions/${id}`)
          : [route],
    );
  const links = new Set<string>();
  for (const route of pages) {
    const response = await page.goto(route);
    expect(response?.status(), route).toBe(200);
    await expect(page.locator("h1").first(), route).toBeVisible();
    for (const href of await page.$$eval("a[href]", (anchors) => anchors.map((a) => a.getAttribute("href") ?? ""))) {
      if (href.startsWith("/") && !href.startsWith("//")) links.add(href.split("#")[0] || "/");
    }
  }
  const broken: string[] = [];
  for (const href of links) {
    const response = await page.request.get(href, { maxRedirects: 0 });
    const location = response.headers()["location"] ?? "";
    const ok = response.status() === 200 || (response.status() === 307 && location.includes("/login?next="));
    if (!ok) broken.push(`${response.status()} ${href}`);
  }
  expect(links.size).toBeGreaterThan(15);
  expect(broken).toEqual([]);
});

test("protected pages send signed-out visitors to login and keep the destination", async ({ page }) => {
  for (const route of appRoutes().filter(isProtected)) {
    const target = route.replace("[id]", "00000000-0000-0000-0000-000000000000");
    await page.goto(target);
    await expect(page).toHaveURL(`/login?next=${encodeURIComponent(target)}`);
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  }
});

test("university discovery: search, filters, sorting, empty state and detail page", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("combobox", { name: "Search universities" }).fill("dal");
  await page.getByRole("option", { name: /University of Texas at Dallas/ }).click();
  await expect(page).toHaveURL(/\/universities\/ut-dallas$/);

  await page.goto("/universities");
  await expect(page.getByText(/^\d+ universities$/)).toBeVisible();
  await page.getByRole("textbox", { name: "Search universities" }).fill("arlington");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page).toHaveURL(/q=arlington/);
  await expect(page.getByText("1 university", { exact: true })).toBeVisible();

  await page.goto("/universities");
  await page.getByLabel("Major", { exact: true }).click();
  await page.getByPlaceholder("Major or field").fill("nursing");
  await page.getByRole("option", { name: /Nursing/ }).click();
  await expect(page).toHaveURL(/major_id=/);
  const withNursing = await page.getByRole("listitem").filter({ has: page.getByRole("link", { name: /View/ }) }).count();
  expect(withNursing).toBeGreaterThan(0);
  await page.getByLabel("Sort by").click();
  await page.getByRole("option", { name: "Name (A–Z)" }).click();
  await expect(page).toHaveURL(/sort=name/);
  // Results come from the database: compare with the API.
  const api = (await (await fetch(`${API_URL}/api/v1/universities?q=arlington`)).json()) as { total: number };
  expect(api.total).toBe(1);

  await page.goto("/universities?q=zzzz-no-such-place");
  await expect(page.getByText("No universities match your search")).toBeVisible();
  await page.getByRole("link", { name: "Clear filters" }).click();
  await expect(page).toHaveURL(/\/universities$/);

  await page.goto("/universities/ut-dallas");
  await expect(page.getByRole("heading", { level: 1, name: "The University of Texas at Dallas" })).toBeVisible();
  await expect(page.getByText("Demo data, not yet verified against official sources").first()).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "Majors", exact: true })).toBeVisible();
  await expect(page.getByText("No official program data yet")).toBeVisible();
  await expect(page.getByRole("link", { name: "utdallas.edu" })).toHaveAttribute("rel", /noopener/);
  await expect(page.locator('[data-slot="card"]', { hasText: "Email verification" }).getByText("utdallas.edu", { exact: true })).toBeVisible();
  await page.getByRole("textbox", { name: "Search courses" }).fill("3345");
  await expect(page.getByText("CS 3345")).toBeVisible();
  await page.getByRole("textbox", { name: "Search courses" }).fill("zzzz");
  await expect(page.getByText("No courses match")).toBeVisible();
});

test("the homepage leads with search and the directory's real universities, on phones too", async ({ page }) => {
  const api = (await (await fetch(`${API_URL}/api/v1/universities?limit=100`)).json()) as { items: { name: string }[]; total: number };
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("combobox", { name: "Search universities" })).toBeVisible();

  // Every listed university is one the API knows, and the first is on the first phone screen.
  const panel = page.getByRole("region", { name: "Universities in the directory" });
  const links = panel.getByRole("listitem").getByRole("link");
  await expect(links.first()).toBeVisible();
  const names = await links.allTextContents();
  expect(names.length).toBeGreaterThan(0);
  for (const name of names) expect(api.items.map((u) => u.name)).toContain(name);
  const first = await links.first().boundingBox();
  expect(first!.y + first!.height).toBeLessThanOrEqual(844);

  // Real totals only: no summed "verified students" figure, and no sample people.
  const summary = panel.locator("p").first();
  await expect(summary).toContainText(`${api.total} universities`);
  expect(await summary.textContent()).not.toMatch(/verified/i);
  await expect(page.getByText(/\(sample\)/)).toHaveCount(0);

  // The one example is labelled, and the details are a link away.
  await expect(page.getByText("Example · sample data")).toBeVisible();
  await page.locator("#trust").getByRole("link", { name: "How verification works" }).click();
  await expect(page).toHaveURL(/\/how-it-works#verification$/);
  // Next keeps the homepage mounted (hidden), so ids must not repeat across the two pages.
  await expect(page.locator("#verification")).toHaveCount(1);
  await expect(page.locator("#verification")).toBeInViewport();
  // Student search needs an account, so visitors are sent to sign-up rather than a sign-in wall.
  await expect(page.getByRole("link", { name: /Meet students/ })).toHaveAttribute("href", "/register?next=%2Fstudents");
});

test("unknown universities and routes show the not-found page", async ({ page, guard }) => {
  await page.goto("/universities/no-such-university");
  await expect(page.getByRole("heading", { name: "We couldn’t find that page" })).toBeVisible();
  await expect(page).toHaveTitle(/University not found/);
  guard.allow(/\/no-such-route$/);
  // Exactly one main landmark, so screen-reader users and the skip link can reach the content.
  await expect(page.getByRole("main")).toHaveCount(1);
  const response = await page.goto("/no-such-route");
  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "We couldn’t find that page" })).toBeVisible();
  await expect(page.getByRole("main")).toHaveCount(1);
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
});

test("labels and the skip link target the visible page after client-side navigation", async ({ page }) => {
  // Next keeps up to 3 visited pages mounted but hidden: ids must not collide between them.
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByRole("link", { name: "Create an account" }).click();
  await expect(page).toHaveURL(/\/register$/);
  await page.getByRole("link", { name: "Sign in", exact: true }).last().click();
  await expect(page).toHaveURL(/\/login$/);
  const duplicates = await page.evaluate(() => {
    const seen = new Map<string, number>();
    for (const el of document.querySelectorAll("input[id], textarea[id], button[id]")) seen.set(el.id, (seen.get(el.id) ?? 0) + 1);
    return [...seen].filter(([, n]) => n > 1).map(([id]) => id);
  });
  expect(duplicates).toEqual([]);
  await page.locator("label", { hasText: /^Email$/ }).filter({ visible: true }).click();
  expect(await page.evaluate(() => (document.activeElement as HTMLElement | null)?.getClientRects().length ?? 0)).toBeGreaterThan(0);
  expect(await page.evaluate(() => document.activeElement?.getAttribute("type"))).toBe("email");
  // Skip link: lands on the visible <main>.
  await page.keyboard.press("Shift+Tab");
  await page.goto("/universities");
  await page.getByRole("link", { name: "Home" }).first().click();
  await expect(page).toHaveURL(/\/$/);
  await page.getByRole("link", { name: "Skip to content" }).focus();
  await page.keyboard.press("Enter");
  expect(await page.evaluate(() => document.activeElement?.tagName === "MAIN" && (document.activeElement as HTMLElement).getClientRects().length > 0)).toBe(true);
});

test("public pages fit narrow phone, phone and tablet screens", async ({ page }) => {
  for (const width of [320, 375, 768]) {
    await page.setViewportSize({ width, height: 800 });
    for (const route of ["/", "/universities", "/universities/ut-dallas", "/questions", "/how-it-works", "/login", "/register"]) {
      await page.goto(route);
      await page.waitForLoadState("networkidle");
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow, `${route} @${width}px`).toBeLessThanOrEqual(1);
    }
  }
});
