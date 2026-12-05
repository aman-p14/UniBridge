import { apiJson, completeOnboarding, register, signIn, signOut, uniqueEmail, verifyEmail } from "./support/app";
import { expect, test } from "./support/fixtures";

test.describe.configure({ mode: "serial" });

test("the directory takes a state's name or code, and filters by official level and control", async ({ page }) => {
  await page.goto("/universities?state=Texas");
  await expect(page.getByRole("link", { name: /The University of Texas at Dallas/ })).toBeVisible();
  // Level and control are official (IPEDS) attributes; the demo records have none, so the honest
  // answer for a filter on them here is an empty result.
  await page.getByLabel("Level").click();
  await page.getByRole("option", { name: "2-year", exact: true }).click();
  await expect(page).toHaveURL(/level=two_year/);
  await expect(page.getByText("No universities match your search")).toBeVisible();
  await page.getByLabel("Control").click();
  await page.getByRole("option", { name: "Public", exact: true }).click();
  await expect(page).toHaveURL(/control=public/);
  await page.getByLabel("Level").click();
  await page.getByRole("option", { name: "Any level" }).click();
  await expect(page).not.toHaveURL(/level=/);
});

test("Journey A: a prospective student explores, signs up from a university page and lands back on it", async ({ page }) => {
  // 1-6. Discover and explore a university while signed out.
  await page.goto("/");
  await page.getByRole("link", { name: "Explore Universities" }).first().click();
  await expect(page).toHaveURL(/\/universities$/);
  // The home page stays mounted (hidden) after navigating, so query by role (visible only).
  await page.getByRole("textbox", { name: "Search universities" }).fill("UT Dallas");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page).toHaveURL(/q=UT\+Dallas/);
  await page.getByLabel("State or region").fill("TX");
  await page.getByLabel("State or region").blur();
  await expect(page).toHaveURL(/state=TX/);
  await page.getByRole("link", { name: /The University of Texas at Dallas/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "The University of Texas at Dallas" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Courses" })).toBeVisible();

  // 7-9. Finding (and contacting) students needs an account. The sign-in prompt promises students
  // only when someone has verified here (empty on a fresh database, populated once earlier runs
  // verified someone), so the page must show the state that matches the real count.
  const utd = await apiJson<{ counts: { verified_contributors: number } }>(page, "/universities/ut-dallas");
  expect(utd.status).toBe(200);
  const studentsSection = page.locator("section", { has: page.getByRole("heading", { name: "Students you can contact" }) });
  await expect(
    studentsSection.getByText(utd.body.counts.verified_contributors > 0 ? "Sign in to find students here" : "No email-verified members here yet"),
  ).toBeVisible();
  await page.getByRole("link", { name: "Get started" }).last().click();
  await expect(page).toHaveURL(/\/register\?next=%2Funiversities%2Fut-dallas$/);

  // 10-11. Register, confirm the email, onboard -> back on the university page.
  const email = uniqueEmail("prospective");
  await register(page, { name: "Pat Prospective", email, next: "/universities/ut-dallas" });
  await verifyEmail(page, email);
  await page.waitForURL(/\/onboarding$/);
  await completeOnboarding(page, {
    goal: /Exploring universities/,
    universities: [{ search: "dallas", name: /The University of Texas at Dallas/, major: { search: "computer sci", name: /Computer Science/ } }],
  });
  await page.waitForURL(/\/universities\/ut-dallas$/);
  await expect(page.getByRole("heading", { name: "Students you can contact" })).toBeVisible();
  // Lists only *verified* students: empty on a fresh database (demo students are self-reported),
  // populated once earlier runs verified someone. Either way it must render one of the two states.
  const section = page.locator("section", { has: page.getByRole("heading", { name: "Students you can contact" }) });
  await expect(section.getByText("No email-verified members here yet").or(section.getByRole("article").first())).toBeVisible();

  // The account and its affiliation were stored.
  const me = await apiJson<{ email: string; email_verified: boolean; onboarding_completed: boolean; memberships: { relationship: string; university: { slug: string }; major: { name: string } | null }[] }>(page, "/auth/me");
  expect(me.status).toBe(200);
  expect(me.body).toMatchObject({ email, email_verified: true, onboarding_completed: true });
  expect(me.body.memberships).toEqual([
    expect.objectContaining({ relationship: "prospective", university: expect.objectContaining({ slug: "ut-dallas" }), major: expect.objectContaining({ name: "Computer Science" }) }),
  ]);

  // Browse every member at the university (verified or not), then open a current student's profile.
  await expect(section.getByRole("link", { name: /Browse all members|See all/ })).toHaveAttribute("href", /\/students\?tab=search&university=ut-dallas/);
  await page.goto("/students?tab=search&university=ut-dallas");
  await expect(page.getByText(/^\d+ members?$/)).toBeVisible();
  await page.getByRole("article").filter({ hasText: "Maya (Demo)" }).getByRole("link", { name: /View profile/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: /Maya \(Demo\)/ })).toBeVisible();
  await expect(page.getByText("Self-reported · Current student").first()).toBeVisible();

  // "Attempt to connect": the request form opens with the member's name; it's left unsent here
  // (sending, accepting and declining between two fresh accounts: connections.spec.ts).
  await page.getByRole("button", { name: "Connect with Maya (Demo)" }).click();
  const connect = page.getByRole("dialog", { name: "Connect with Maya (Demo)" });
  await expect(connect.getByRole("combobox", { name: "Reason" })).toBeVisible();
  await connect.getByRole("button", { name: "Cancel" }).click();
  await expect(connect).toHaveCount(0);
  // Messaging needs an accepted connection: there's no Message action before that
  // (connected members message each other in messaging.spec.ts).
  await expect(page.getByRole("button", { name: /message/i })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Message Maya (Demo)" })).toHaveCount(0);

  // Signing in from a deep link returns to it.
  await signOut(page);
  await page.goto("/students?tab=search");
  await expect(page).toHaveURL(/\/login\?next=%2Fstudents%3Ftab%3Dsearch$/);
  await signIn(page, email, undefined, "/students?tab=search");
  await page.waitForURL(/\/students\?tab=search$/);
  await expect(page.getByRole("tab", { name: "Search", selected: true })).toBeVisible();
});
