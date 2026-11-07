import { API_URL, apiJson, createMember, DEMO, DEMO_PASSWORD, signIn, WEB_URL } from "./support/app";
import { expect, test } from "./support/fixtures";

test("session cookies are HttpOnly and SameSite=Lax; the CSRF cookie is readable", async ({ page, context }) => {
  await signIn(page, DEMO.jordan, DEMO_PASSWORD);
  await page.waitForURL(/\/dashboard$/);
  const cookies = Object.fromEntries((await context.cookies()).map((c) => [c.name, c]));
  expect(cookies.ub_session).toMatchObject({ httpOnly: true, sameSite: "Lax", path: "/" });
  expect(cookies.ub_csrf).toMatchObject({ httpOnly: false, sameSite: "Lax", path: "/" });
  // Locally (http) cookies can't be Secure; production switches to __Host- + Secure (backend config).
  expect(cookies.ub_session?.secure).toBe(false);
  // Neither the session token nor the password hash ever appears in a response body.
  const me = await page.request.get("/api/v1/auth/me");
  const text = await me.text();
  expect(text).not.toContain(cookies.ub_session!.value);
  expect(text).not.toMatch(/password|argon2|hash/i);
});

test("development endpoints are never reachable through the web origin", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/dev\//);
  expect((await page.request.get("/api/v1/dev/outbox")).status()).toBe(404);
});

test("pages and API responses carry security headers", async ({ page }) => {
  const html = await page.request.get("/");
  const headers = html.headers();
  expect(headers["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(headers["x-frame-options"]).toBe("DENY");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["x-powered-by"]).toBeUndefined();
  expect((await page.request.get("/reset-password")).headers()["referrer-policy"]).toBe("no-referrer");
  const api = (await page.request.get("/api/v1/universities?limit=1")).headers();
  expect(api["cache-control"]).toBe("private, no-store");
  expect(api["vary"]).toMatch(/Cookie/);
  expect(api["x-content-type-options"]).toBe("nosniff");
});

test("CORS only admits the configured web origin", async () => {
  const preflight = (origin: string) =>
    fetch(`${API_URL}/api/v1/auth/login`, {
      method: "OPTIONS",
      headers: { Origin: origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type" },
    });
  const allowed = await preflight(WEB_URL);
  expect(allowed.headers.get("access-control-allow-origin")).toBe(WEB_URL);
  expect(allowed.headers.get("access-control-allow-credentials")).toBe("true");
  const evil = await preflight("https://evil.example");
  expect(evil.headers.get("access-control-allow-origin")).toBeNull();
});

test("cross-site form posts are rejected, including login CSRF", async ({ page }) => {
  const login = await page.request.post("/api/v1/auth/login", {
    headers: { Origin: "https://evil.example" },
    data: { email: DEMO.jordan, password: DEMO_PASSWORD },
  });
  expect(login.status()).toBe(403);
  expect((await login.json()).error.code).toBe("forbidden_origin");
  const nullOrigin = await page.request.post("/api/v1/auth/register", { headers: { Origin: "null" }, data: {} });
  expect(nullOrigin.status()).toBe(403);
});

test("user-written text is rendered as text, never as HTML", async ({ page }) => {
  await createMember(page, { tag: "xss" });
  let dialogs = 0;
  page.on("dialog", (dialog) => {
    dialogs += 1;
    void dialog.dismiss();
  });
  const payload = `<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>`;
  await page.goto("/profile/edit");
  await page.getByLabel("Bio").fill(payload);
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Profile saved.")).toBeVisible();
  await page.goto("/profile");
  await expect(page.getByText(payload)).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
  expect(await page.locator("main img[src='x']").count()).toBe(0);
  expect(dialogs).toBe(0);
});

test("injection-style search input is treated as plain text", async ({ page }) => {
  for (const q of ["' OR 1=1 --", "%", "_", "\\", "'); DROP TABLE users; --"]) {
    const universities = await page.request.get(`/api/v1/universities?q=${encodeURIComponent(q)}`);
    expect(universities.status(), q).toBe(200);
    expect((await universities.json()).total, q).toBe(0);
  }
  await signIn(page, DEMO.sam, DEMO_PASSWORD);
  await page.waitForURL(/\/dashboard$/);
  const people = await apiJson<{ total: number }>(page, `/students/search?q=${encodeURIComponent("' OR 1=1 --")}`);
  expect(people.status).toBe(200);
  expect(people.body.total).toBe(0);
  // ...and the data is still there afterwards.
  expect((await (await fetch(`${API_URL}/api/v1/universities`)).json()).total).toBeGreaterThan(0);
});

test("other members' email addresses are never exposed", async ({ page }) => {
  await signIn(page, DEMO.priya, DEMO_PASSWORD);
  await page.waitForURL(/\/dashboard$/);
  const search = await page.request.get("/api/v1/students/search?limit=50");
  const body = await search.text();
  expect(search.status()).toBe(200);
  expect(body).not.toMatch(/@example\.com/);
  const first = (JSON.parse(body) as { items: { user: { id: string } }[] }).items[0]!;
  const profile = await page.request.get(`/api/v1/profiles/${first.user.id}`);
  expect(await profile.text()).not.toMatch(/@example\.com|"email"/);
});
