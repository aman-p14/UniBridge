import type { Page } from "@playwright/test";

import { apiJson, createMember, readEmail, signOut, uniqueEmail } from "./support/app";
import { expect, isCancelledPrefetch, test } from "./support/fixtures";
import { watchHydration, withUrl } from "./support/diagnostics";

const UTD_CS = {
  search: "dallas",
  name: /The University of Texas at Dallas/,
  major: { search: "computer sci", name: /Computer Science/ },
};

/** Collect uncaught errors on a second page (the `guard` fixture watches only `page`). */
function watch(page: Page): string[] {
  const errors: string[] = [];
  watchHydration(page);
  page.on("pageerror", (error) => {
    if (!isCancelledPrefetch(error.message)) errors.push(withUrl(page, error.message));
  });
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(withUrl(page, m.text()));
  });
  return errors;
}

test("Journey C: an enrolled student builds a profile, discovers peers and gets verified", async ({ page, browser }) => {
  // The longest journey (two sign-ups, ~15 steps): 60 s ran out on a busy machine.
  test.setTimeout(120_000);
  const name = `Casey Enrolled ${Date.now().toString(36)}`;
  await createMember(page, {
    tag: "enrolled",
    name,
    goal: /Already attending university/,
    universities: [UTD_CS],
    interests: ["Machine Learning"],
  });

  // 1-2. Dashboard with peers at the student's university.
  await expect(page.getByRole("heading", { level: 1, name: "Welcome, Casey" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Suggested peers at UT Dallas" })).toBeVisible();
  // What they share, in words (the relevance score only orders the suggestions).
  await expect(page.getByText(/^\d+ things? in common$/).first()).toBeVisible();

  // 3-4. View and edit the profile; the changes persist.
  await page.goto("/profile");
  await expect(page.getByRole("heading", { level: 1, name: "My profile" })).toBeVisible();
  await page.getByRole("link", { name: "Edit profile" }).click();
  await page.getByLabel("Headline").fill("CS junior into machine learning");
  await page.getByLabel("Bio").fill("Happy to talk about transferring and research.");
  await page.getByLabel("Academic year").click();
  await page.getByRole("option", { name: "Third year" }).click();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Profile saved.")).toBeVisible();

  // 5-6. Academic information and interests (each list saves separately).
  const card = (title: string) =>
    page.locator('[data-slot="card"]').filter({ has: page.locator('[data-slot="card-title"]', { hasText: new RegExp(`^${title}$`) }) });
  await card("Courses").getByRole("combobox", { name: "Add a course at The University of Texas at Dallas" }).click();
  await page.getByPlaceholder(/CS 3345/).fill("3345");
  await page.getByRole("option", { name: /CS 3345/ }).click();
  await card("Courses").getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Courses saved.")).toBeVisible();
  await card("Interests").getByRole("button", { name: "Artificial Intelligence" }).click();
  await card("Interests").getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Interests saved.")).toBeVisible();

  const profile = await apiJson<{
    headline: string;
    bio: string;
    academic_year: string;
    courses: { course: { code: string }; status: string }[];
    interests: { name: string }[];
    memberships: { major: { name: string } | null }[];
  }>(page, "/profiles/me");
  expect(profile.body).toMatchObject({ headline: "CS junior into machine learning", bio: "Happy to talk about transferring and research.", academic_year: "junior" });
  expect(profile.body.courses).toEqual([expect.objectContaining({ course: expect.objectContaining({ code: "CS 3345" }), status: "completed" })]);
  expect(profile.body.interests.map((i) => i.name).sort()).toEqual(["Artificial Intelligence", "Machine Learning"]);
  expect(profile.body.memberships[0]?.major?.name).toBe("Computer Science");

  // 7. Discover other students and save one.
  await page.goto("/students?tab=search");
  await page.getByLabel("Search members").fill("Maya");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("article").filter({ hasText: "Maya (Demo)" }).getByRole("link", { name: /View profile/ }).click();
  // The button flips optimistically: wait for the request itself before reading back.
  const savedResponse = page.waitForResponse((r) => r.request().method() === "POST" && /\/profiles\/[^/]+\/save$/.test(r.url()));
  await page.getByRole("button", { name: "Save profile" }).click();
  expect((await savedResponse).status()).toBe(204);
  await expect(page.getByRole("button", { name: "Saved" })).toBeVisible();
  const saved = await apiJson<{ items: { display_name: string }[] }>(page, "/saved/profiles");
  expect(saved.body.items.map((u) => u.display_name)).toEqual(["Maya (Demo)"]);

  // 8. Recommendations explain themselves (shared major at UT Dallas).
  await page.goto("/students");
  await expect(page.getByRole("tab", { name: "Recommended", selected: true })).toBeVisible();
  await expect(page.getByText(/Recommended because you both study Computer Science/).first()).toBeVisible();
  // Every recommended card says why: shared evidence, or the plain "nothing shared shows up yet".
  // Never an unexplained card, and never the numeric relevance score.
  const recommended = page.getByRole("article");
  await expect(recommended.first()).toBeVisible();
  await expect(
    recommended.filter({ hasNotText: /in common|Recommended because|You both|You share|You're both|mentorship|show up yet/ }),
  ).toHaveCount(0);
  await expect(recommended.filter({ hasText: /Relevance \d/ })).toHaveCount(0);

  // Institutional verification by code -> dated badge + notification.
  const institutional = uniqueEmail("casey").replace("@example.com", "@utdallas.edu");
  await page.goto("/settings/affiliations");
  await page.getByRole("button", { name: "Verify school email" }).click();
  await page.getByLabel("School email").fill(institutional);
  await page.getByRole("button", { name: "Send code" }).click();
  const [, code] = await readEmail(institutional, /Your verification code: (\d{6})/);
  await page.getByLabel("Verification code").fill(code!);
  await page.getByRole("button", { name: "Verify", exact: true }).click();
  await expect(page.getByText(/^Verified utdallas\.edu email/).first()).toBeVisible();
  const unread = await apiJson<{ count: number }>(page, "/notifications/unread-count");
  expect(unread.body.count).toBe(1);
  await page.goto("/notifications");
  await page.getByRole("link", { name: /email is verified/ }).click();
  await expect(page).toHaveURL(/\/settings\/affiliations$/);
  await expect.poll(async () => (await apiJson<{ count: number }>(page, "/notifications/unread-count")).body.count).toBe(0);

  // A second student finds this one, sees the stored profile, and loses access when it's made private.
  const contextB = await browser.newContext();
  const pageB = await contextB.newPage();
  const errorsB = watch(pageB);
  await createMember(pageB, { tag: "peer", name: "Bailey Peer", goal: /Already attending university/, universities: [UTD_CS] });
  await pageB.goto("/students?tab=search");
  await pageB.getByLabel("Search members").fill(name);
  await pageB.getByRole("button", { name: "Search", exact: true }).click();
  // Name search is fuzzy (trigram), so similar names from earlier runs may also match:
  // pick the exact member rather than relying on a count.
  const found = pageB.getByRole("article").filter({ hasText: name });
  await expect(found).toBeVisible();
  await found.getByRole("link", { name: /View profile/ }).click();
  await expect(pageB.getByRole("heading", { level: 1, name: new RegExp(name) })).toBeVisible();
  // (The search page stays mounted but hidden, so only count visible matches.)
  await expect(pageB.getByText("CS junior into machine learning").filter({ visible: true })).toBeVisible();
  await expect(pageB.getByText(/^Verified utdallas\.edu email/).filter({ visible: true }).first()).toBeVisible();
  const profileUrl = pageB.url();

  await page.goto("/settings/privacy");
  await page.getByRole("radio", { name: /Only my connections/ }).first().click();
  await expect.poll(async () => (await apiJson<{ profile_visibility: string }>(page, "/preferences")).body.profile_visibility).toBe("connections");
  await pageB.goto(profileUrl);
  await expect(pageB.getByText("This profile isn't available")).toBeVisible();
  await page.getByRole("radio", { name: /All UniBridge members/ }).first().click();
  await expect.poll(async () => (await apiJson<{ profile_visibility: string }>(page, "/preferences")).body.profile_visibility).toBe("members");
  await pageB.reload();
  await expect(pageB.getByRole("heading", { level: 1, name: new RegExp(name) })).toBeVisible();
  // The 404 above was deliberate; nothing else may have failed on page B.
  expect(errorsB).toEqual([]);
  await contextB.close();

  // 14. Sign out.
  await signOut(page);
  expect((await page.request.get("/api/v1/auth/me")).status()).toBe(401);
});

test("connections and messaging need a session", async ({ page }) => {
  // Journey C 9-11 (requests between two accounts) lives in connections.spec.ts, and Journey C
  // 12 (messaging a connection and reading it from the other account) in messaging.spec.ts.
  for (const path of [
    "/api/v1/connections/requests?direction=incoming",
    "/api/v1/connections",
    "/api/v1/conversations",
    "/api/v1/conversations/unread-count",
  ]) {
    expect((await page.request.get(path)).status(), path).toBe(401);
  }
});
