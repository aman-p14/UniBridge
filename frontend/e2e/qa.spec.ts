import type { Browser, BrowserContext, Page } from "@playwright/test";

import { API_URL, apiJson, apiSend, createMember, grantRole, grantStaff, readEmail, UT_DALLAS, WEB_URL } from "./support/app";
import { expect, isCancelledPrefetch, test } from "./support/fixtures";
import { watchHydration, withUrl } from "./support/diagnostics";

/**
 * University Q&A end to end: A asking from a
 * university page, B answering + notifications + acceptance, C helpful votes, D reporting and
 * moderation with an audit trail, E security. Journey F (regression) is the rest of the suite.
 * Every account and post is disposable and lives in the E2E database only.
 */

type Member = { context: BrowserContext; page: Page; id: string; email: string; name: string; errors: string[] };
type Question = { id: string; title: string };
type Answer = { id: string; body: string };

const suffix = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 5);
const PROSPECTIVE = /Exploring universities/;
const ENROLLED = /Already attending university/;

function track(page: Page, allowed: RegExp[]): string[] {
  const errors: string[] = [];
  watchHydration(page);
  page.on("pageerror", (error) => {
    if (!isCancelledPrefetch(error.message)) errors.push(withUrl(page, error.message));
  });
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(withUrl(page, m.text()));
  });
  page.on("response", (r) => {
    const url = r.url();
    if (r.status() >= 400 && !/\/api\/v1\/(auth|staff)\/me$/.test(url) && !allowed.some((p) => p.test(url))) {
      errors.push(`HTTP ${r.status()} ${r.request().method()} ${url}`);
    }
  });
  return errors;
}

/** A fresh member in their own browser context. `allowed` = deliberate 4xx responses. */
async function member(browser: Browser, tag: string, name: string, goal = PROSPECTIVE, allowed: RegExp[] = []): Promise<Member> {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = track(page, allowed);
  const { email } = await createMember(page, { tag, name, goal, universities: [UT_DALLAS] });
  const id = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  return { context, page, id, email, name, errors };
}

/** The guarded test `page` as a member (its unexpected errors fail the test via `guard`). */
async function pageMember(page: Page, tag: string, name: string, goal = PROSPECTIVE) {
  const { email } = await createMember(page, { tag, name, goal, universities: [UT_DALLAS] });
  const id = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  return { page, id, email, name };
}

/** A signed-out visitor in a separate context. */
async function visitor(browser: Browser, allowed: RegExp[] = []) {
  const context = await browser.newContext();
  const page = await context.newPage();
  return { context, page, errors: track(page, allowed) };
}

async function utDallasId(page: Page): Promise<string> {
  return (await apiJson<{ id: string }>(page, "/universities/ut-dallas")).body.id;
}

async function ask(page: Page, title = `What is first-year CS like at UT Dallas? ${suffix()}`): Promise<Question> {
  const created = await apiSend<{ id: string }>(page, "POST", "/questions", {
    university_id: await utDallasId(page),
    category: "academics",
    title,
    body: "Prospective student here: how heavy are the first-year Computer Science courses?",
  });
  expect(created.status).toBe(201);
  return { id: created.body!.id, title };
}

async function answer(page: Page, questionId: string, body = `Heavy but manageable with the tutoring center. ${suffix()}`): Promise<Answer> {
  const created = await apiSend<{ id: string }>(page, "POST", `/questions/${questionId}/answers`, { body });
  expect(created.status).toBe(201);
  return { id: created.body!.id, body };
}

async function close(...members: Array<{ context: BrowserContext; errors: string[] }>) {
  for (const m of members) {
    expect(m.errors, "unexpected browser errors").toEqual([]);
    await m.context.close();
  }
}

test("Journey A: a prospective student asks from the UT Dallas page; the question is stored, listed and public", async ({ page, browser }) => {
  const asker = await pageMember(page, "qa-ask", "Priya QA");
  await page.goto("/universities/ut-dallas");
  const section = page.getByRole("region", { name: "Questions & answers" });
  await expect(section.getByText(/aren't official university information/)).toBeVisible();
  await section.getByRole("link", { name: "Ask a question" }).first().click();
  await expect(page).toHaveURL(/\/questions\/ask\?university=ut-dallas$/);
  await expect(page.getByRole("heading", { level: 1, name: "Ask a question" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "University" })).toContainText("The University of Texas at Dallas");

  // Nothing is sent until the form is valid.
  await page.getByRole("button", { name: "Post question" }).click();
  await expect(page.getByText("Choose a category.")).toBeVisible();
  await expect(page.getByText("Write a title of at least 10 characters.")).toBeVisible();

  const title = `How heavy is first-year Computer Science at UT Dallas? ${suffix()}`;
  await page.getByRole("combobox", { name: "Category" }).click();
  await page.getByRole("option", { name: "Academics" }).click();
  await page.getByRole("textbox", { name: "Question" }).fill(title);
  await page.getByRole("textbox", { name: "Details" }).fill("I'm comparing programs. How many hours a week do the first-year CS courses take?");
  const stored = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/questions"));
  await page.getByRole("button", { name: "Post question" }).click();
  const response = await stored;
  expect(response.status()).toBe(201);
  const { id } = (await response.json()) as { id: string };
  await expect(page).toHaveURL(`/questions/${id}`);
  const heading = page.getByRole("heading", { level: 1, name: title });
  await expect(heading).toBeVisible();
  await page.reload();
  await expect(heading).toBeVisible();
  await expect(page.getByRole("button", { name: "Edit question" })).toBeVisible();

  // Stored as asked, with the session's account as the author.
  const detail = await apiJson<{ author: { id: string }; university: { slug: string }; category: string; viewer: { is_author: boolean } }>(page, `/questions/${id}`);
  expect(detail.body).toMatchObject({ author: { id: asker.id }, university: { slug: "ut-dallas" }, category: "academics", viewer: { is_author: true } });

  // Listed with URL-kept filters and on the university page.
  await page.goto("/questions?university=ut-dallas&category=academics&sort=newest");
  await expect(page.getByRole("link", { name: title })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Category" })).toContainText("Academics");
  await expect(page.getByRole("link", { name: title })).toBeVisible();
  await page.goto("/universities/ut-dallas");
  await expect(section.getByRole("link", { name: title })).toBeVisible();

  // Signed-out visitors can read it, without a link to the asker's profile or any controls.
  const anon = await visitor(browser);
  await anon.page.goto(`/questions/${id}`);
  await expect(anon.page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  await expect(anon.page.getByText("Priya QA")).toBeVisible();
  await expect(anon.page.getByRole("link", { name: "Priya QA" })).toHaveCount(0);
  await expect(anon.page.getByRole("button", { name: /Report|Save question|Edit question/ })).toHaveCount(0);
  const answerSection = anon.page.getByRole("region", { name: "Answer this question" });
  await expect(answerSection.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", `/login?next=${encodeURIComponent(`/questions/${id}`)}`);
  const anonJson = (await (await anon.page.request.get(`/api/v1/questions/${id}`)).json()) as { author: Record<string, unknown> };
  expect(anonJson.author.id ?? null).toBeNull();
  expect(JSON.stringify(anonJson)).not.toContain("@example.com");
  await close(anon);
});

test("Journey B: a current student answers, the asker is notified and accepts, and the answerer is notified", async ({ page, browser }) => {
  test.setTimeout(120_000);
  const asker = await member(browser, "qa-asker", "Asha QA");
  await pageMember(page, "qa-answerer", "Ben QA", ENROLLED);
  const question = await ask(asker.page);

  await page.goto(`/questions/${question.id}`);
  await expect(page.getByRole("button", { name: "Accept this answer" })).toHaveCount(0);
  const body = `First-year CS takes about 15 hours a week outside class. ${suffix()}`;
  await page.getByRole("textbox", { name: "Your answer" }).fill(body);
  const posted = page.waitForResponse((r) => r.request().method() === "POST" && /\/questions\/[^/]+\/answers$/.test(r.url()));
  await page.getByRole("button", { name: "Post answer" }).click();
  const answerId = ((await (await posted).json()) as { id: string }).id;
  const article = page.getByRole("article", { name: "Answer by Ben QA" });
  await expect(article).toBeFocused();
  await expect(article.getByText(body)).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Your answer" })).toHaveValue("");
  await expect(page.getByRole("heading", { name: "1 answer" })).toBeVisible();

  // The asker: an in-app notification and (preference on by default) an email without the answer text.
  await asker.page.goto("/notifications");
  const answered = asker.page.getByRole("link", { name: /Ben QA answered your question/ });
  await expect(answered).toBeVisible();
  const email = await readEmail(asker.email, new RegExp(`Someone answered your question[\\s\\S]*${WEB_URL}/questions/${question.id}`));
  expect(email[0]).not.toContain(body);
  await answered.click();
  await expect(asker.page).toHaveURL(`/questions/${question.id}`);
  await asker.page.getByRole("button", { name: "Accept this answer" }).click();
  await expect(asker.page.getByText("Accepted by the person who asked", { exact: true })).toBeVisible();
  await asker.page.reload();
  await expect(asker.page.getByText("Accepted by the person who asked", { exact: true })).toBeVisible();
  await expect(asker.page.getByRole("button", { name: "Remove acceptance" })).toBeVisible();

  // The answerer: notified, and the link lands on (and focuses) the accepted answer.
  await page.goto("/notifications");
  await page.getByRole("link", { name: /Your answer was accepted by the person who asked/ }).click();
  await expect(page).toHaveURL(`/questions/${question.id}#answer-${answerId}`);
  const accepted = page.getByRole("article", { name: "Answer by Ben QA" });
  await expect(accepted).toBeFocused();
  await expect(accepted.getByText("Accepted by the person who asked", { exact: true })).toBeVisible();
  const stored = await apiJson<{ accepted_answer_id: string }>(page, `/questions/${question.id}`);
  expect(stored.body.accepted_answer_id).toBe(answerId);

  // Only the asker accepts.
  const forged = await apiSend<{ error: { code: string } }>(page, "POST", `/answers/${answerId}/accept`);
  expect(forged.status).toBe(403);
  expect(forged.body!.error.code).toBe("not_question_author");
  await close(asker);
});

test("Journey C: helpful votes count once per member, can be withdrawn, and never on your own answer", async ({ page, browser }) => {
  test.setTimeout(120_000);
  const asker = await member(browser, "qa-vasker", "Vee QA");
  const author = await member(browser, "qa-vauthor", "Wes QA", ENROLLED);
  const voter = await pageMember(page, "qa-voter", "Xan QA");
  const question = await ask(asker.page);
  const posted = await answer(author.page, question.id);

  await page.goto(`/questions/${question.id}`);
  await page.getByRole("button", { name: /^Helpful · 0/ }).click();
  const voted = page.getByRole("button", { name: /^Helpful · 1/ });
  await expect(voted).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(voted).toHaveAttribute("aria-pressed", "true");

  // Repeated and concurrent votes from the same member count once.
  const repeats = await Promise.all([1, 2, 3].map(() => apiSend<{ helpful_count: number; voted: boolean }>(page, "POST", `/answers/${posted.id}/vote`)));
  for (const r of repeats) expect(r).toMatchObject({ status: 200, body: { helpful_count: 1, voted: true } });

  // The author can't vote for their own answer and sees only the count.
  const own = await apiSend<{ error: { code: string } }>(author.page, "POST", `/answers/${posted.id}/vote`);
  expect(own.status).toBe(400);
  expect(own.body!.error.code).toBe("cannot_vote_own_answer");
  await author.page.goto(`/questions/${question.id}`);
  await expect(author.page.getByText("1 helpful vote")).toBeVisible();
  await expect(author.page.getByRole("button", { name: /Helpful/ })).toHaveCount(0);

  // Withdrawing is idempotent too.
  await voted.click();
  await expect(page.getByRole("button", { name: /^Helpful · 0/ })).toHaveAttribute("aria-pressed", "false");
  const again = await apiSend(page, "DELETE", `/answers/${posted.id}/vote`);
  expect(again).toMatchObject({ status: 200, body: { helpful_count: 0, voted: false } });

  // Signed-out requests can't vote.
  const anonymous = await fetch(`${API_URL}/api/v1/answers/${posted.id}/vote`, { method: "POST", headers: { Origin: WEB_URL } });
  expect([401, 403]).toContain(anonymous.status);
  const count = await apiJson<{ answers: { id: string; helpful_count: number }[] }>(page, `/questions/${question.id}`);
  expect(count.body.answers.find((a) => a.id === posted.id)?.helpful_count).toBe(0);
  expect(voter.id).not.toBe(author.id);
  await close(asker, author);
});

test("Journey D: a reported answer is hidden by a moderator, disappears publicly, is restored, and both steps are audited", async ({ page, browser }) => {
  test.setTimeout(180_000);
  const asker = await member(browser, "qa-rasker", "Rae QA");
  const author = await member(browser, "qa-rauthor", "Sol QA", ENROLLED);
  await pageMember(page, "qa-reporter", "Tia QA");
  const question = await ask(asker.page);
  const posted = await answer(author.page, question.id, `You clearly didn't read the catalog, figure it out yourself. ${suffix()}`);

  // Reporting through the UI: private, and nothing is hidden automatically.
  await page.goto(`/questions/${question.id}`);
  await page.getByRole("button", { name: "Report this answer" }).click();
  const dialog = page.getByRole("dialog", { name: "Report this answer" });
  await expect(dialog.getByText(posted.body)).toBeVisible();
  await dialog.getByRole("combobox", { name: "What's wrong?" }).click();
  await page.getByRole("option", { name: "Harassment or bullying" }).click();
  await dialog.getByRole("textbox", { name: "Details (optional)" }).fill("Rude to the person asking.");
  await dialog.getByRole("button", { name: "Send report" }).click();
  await expect(page.getByRole("heading", { name: "Thanks, we received your report" })).toBeVisible();
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText(posted.body)).toBeVisible();

  // A moderator reviews the snapshot and hides the answer.
  const moderator = await member(browser, "qa-mod", "Moe QA"); // names suggesting a role are refused
  await grantStaff(moderator.page, moderator.email, "moderator");
  const reports = await apiJson<{ items: { id: string; target_type: string; target_id: string }[] }>(moderator.page, `/admin/reports?target_user_id=${author.id}`);
  const report = reports.body.items.find((r) => r.target_type === "answer" && r.target_id === posted.id);
  expect(report, "the answer report in the queue").toBeTruthy();
  await moderator.page.goto("/admin/reports");
  await expect(moderator.page.getByText("Answer", { exact: true }).first()).toBeVisible();
  await moderator.page.goto(`/admin/reports/${report!.id}`);
  await expect(moderator.page.getByText("Public answer")).toBeVisible();
  await expect(moderator.page.getByText(posted.body)).toBeVisible();
  await expect(moderator.page.getByText("Current state: Visible")).toBeVisible();
  await moderator.page.getByRole("button", { name: "Hide post" }).click();
  await moderator.page.getByRole("textbox", { name: "Reason for hiding (staff only)" }).fill("Personal attack on the asker");
  await moderator.page.getByRole("button", { name: "Confirm" }).click();
  await expect(moderator.page.getByText("Current state: Hidden by moderators")).toBeVisible();

  // Nobody else can see it now, signed in or out; the author sees it marked and gets a generic notice.
  const anon = await visitor(browser);
  await anon.page.goto(`/questions/${question.id}`);
  await expect(anon.page.getByRole("heading", { name: "0 answers" })).toBeVisible();
  await expect(anon.page.getByText(posted.body)).toHaveCount(0);
  const publicAnswers = (await (await anon.page.request.get(`/api/v1/questions/${question.id}/answers`)).json()) as { items: { id: string }[] };
  expect(publicAnswers.items.map((a) => a.id)).not.toContain(posted.id);
  await page.reload();
  await expect(page.getByText(posted.body)).toHaveCount(0);
  await author.page.goto(`/questions/${question.id}`);
  const own = author.page.getByRole("article", { name: "Answer by Sol QA" });
  await expect(own.getByText("Hidden by moderators")).toBeVisible();
  await author.page.goto("/notifications");
  await expect(author.page.getByText("A moderator hid one of your posts")).toBeVisible();
  await expect(author.page.getByText(/Tia QA/)).toHaveCount(0);

  // Restored after review: visible again everywhere.
  await moderator.page.getByRole("button", { name: "Restore post" }).click();
  await moderator.page.getByRole("textbox", { name: "Reason for restoring (staff only)" }).fill("Reviewed again: harsh but within the guidelines");
  await moderator.page.getByRole("button", { name: "Confirm" }).click();
  await expect(moderator.page.getByText("Current state: Visible")).toBeVisible();
  await anon.page.reload();
  await expect(anon.page.getByText(posted.body)).toBeVisible();

  // The report is closed with a decision and a note.
  await moderator.page.getByRole("combobox", { name: "Decision" }).click();
  await moderator.page.getByRole("option", { name: "Resolve without action" }).click();
  await moderator.page.getByRole("textbox", { name: "Reason (staff only)" }).fill("Restored; no further action");
  await moderator.page.getByRole("button", { name: "Review decision" }).click();
  await moderator.page.getByRole("alertdialog").getByRole("button", { name: "Resolve" }).click();
  // The reason shows in the decision summary and in the report's history.
  await expect(moderator.page.getByText("Restored; no further action").first()).toBeVisible();

  // Both steps are in the append-only audit log (admins only), attributed to the moderator.
  const admin = await member(browser, "qa-admin", "Ada QA");
  await grantStaff(admin.page, admin.email, "admin");
  const logs = await apiJson<{ items: { action: string; target_id: string; actor: { id: string } }[] }>(admin.page, "/admin/audit-logs?action=content.&limit=100");
  const trail = logs.body.items.filter((l) => l.target_id === posted.id);
  expect(trail.map((l) => l.action)).toEqual(["content.restore", "content.hide"]);
  expect(trail.every((l) => l.actor.id === moderator.id)).toBe(true);
  const denied = await apiJson(moderator.page, "/admin/audit-logs");
  expect(denied.status).toBe(403);
  await admin.page.goto("/admin/activity");
  const history = admin.page.getByRole("tabpanel", { name: "Moderation history" });
  const entry = (what: string, reason: string) =>
    history.getByRole("listitem").filter({ hasText: what }).filter({ hasText: reason }).filter({ hasText: "Sol QA" });
  await expect(entry("Content hidden", "Personal attack on the asker").first()).toBeVisible();
  await expect(entry("Content restored", "harsh but within the guidelines").first()).toBeVisible();
  await admin.page.getByRole("tab", { name: "Audit log" }).click();
  const audit = admin.page.getByRole("tabpanel", { name: "Audit log" });
  await expect(audit.getByText("content.hide", { exact: true }).first()).toBeVisible();
  await expect(audit.getByText("content.restore", { exact: true }).first()).toBeVisible();

  grantRole(moderator.email, "user");
  grantRole(admin.email, "user");
  await close(asker, author, moderator, admin, anon);
});

test("Journey E: posts can't be forged, changed by others, injected or reached across a block", async ({ page, browser }) => {
  test.setTimeout(120_000);
  const owner = await member(browser, "qa-owner", "Uma QA");
  const other = await pageMember(page, "qa-other", "Vic QA");
  const question = await ask(owner.page, `<img src=x onerror="window.__xss=1"> Is the <script>window.__xss=2</script> CS lab open late? ${suffix()}`);
  const posted = await answer(owner.page, question.id, `<b>bold?</b> <a href="javascript:alert(1)">link</a> ${suffix()}`);

  // Text is rendered as text.
  await page.goto(`/questions/${question.id}`);
  await expect(page.getByRole("heading", { level: 1 })).toContainText('<img src=x onerror="window.__xss=1">');
  await expect(page.getByText(posted.body)).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
  expect(await page.locator("main img[src='x'], main b, main a[href^='javascript']").count()).toBe(0);

  // A forged author is ignored: the session decides who wrote it.
  const forged = await apiSend<{ id: string; author: { id: string } }>(page, "POST", "/questions", {
    university_id: await utDallasId(page),
    category: "general",
    title: `Forged author attempt ${suffix()}`,
    body: "This should be attributed to the account that sent it.",
    author_id: owner.id,
  });
  expect(forged.status).toBe(201);
  expect(forged.body!.author.id).toBe(other.id);

  // Nobody else edits, deletes or accepts on the owner's posts.
  for (const [method, path, data] of [
    ["PATCH", `/questions/${question.id}`, { title: "Changed by someone else entirely" }],
    ["DELETE", `/questions/${question.id}`, undefined],
    ["PATCH", `/answers/${posted.id}`, { body: "Changed by someone else" }],
    ["DELETE", `/answers/${posted.id}`, undefined],
  ] as const) {
    const response = await apiSend<{ error: { code: string } }>(page, method, path, data);
    expect(response.status, `${method} ${path}`).toBe(403);
    expect(response.body!.error.code).toBe("not_author");
  }
  const unchanged = await apiJson<{ title: string; answers: { body: string }[] }>(page, `/questions/${question.id}`);
  expect(unchanged.body.title).toBe(question.title);
  expect(unchanged.body.answers[0]?.body).toBe(posted.body);

  // Without the CSRF token the API refuses, and signed out the ask page goes to sign-in.
  const noCsrf = await page.request.post("/api/v1/questions", { data: { title: "x" }, headers: { Origin: WEB_URL } });
  expect(noCsrf.status()).toBe(403);
  const anon = await visitor(browser);
  await anon.page.goto("/questions/ask?university=ut-dallas");
  await expect(anon.page).toHaveURL(`/login?next=${encodeURIComponent("/questions/ask?university=ut-dallas")}`);

  // After a block, neither sees nor reaches the other's posts; signed-out reading stays public.
  expect((await apiSend(owner.page, "POST", `/blocks`, { user_id: other.id })).status).toBe(201);
  const hidden = await apiJson<{ error: { code: string } }>(page, `/questions/${question.id}`);
  expect(hidden.status).toBe(404);
  const blockedAnswer = await apiSend(page, "POST", `/questions/${question.id}/answers`, { body: "Can I still answer?" });
  expect(blockedAnswer.status).toBe(404);
  const list = await apiJson<{ items: { id: string }[] }>(page, `/questions?q=${encodeURIComponent("CS lab open late")}`);
  expect(list.body.items.map((q) => q.id)).not.toContain(question.id);
  await anon.page.goto(`/questions/${question.id}`);
  await expect(anon.page.getByRole("heading", { level: 1 })).toContainText("CS lab open late");
  await close(owner, anon);
});
