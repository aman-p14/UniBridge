import { randomUUID } from "node:crypto";

import type { Browser, BrowserContext, Page } from "@playwright/test";

import { API_URL, apiJson, apiSend, createMember, grantStaff, PASSWORD, UT_DALLAS } from "./support/app";
import { expect, isCancelledPrefetch, test } from "./support/fixtures";
import { watchHydration, withUrl } from "./support/diagnostics";

/**
 * Direct messaging between two fresh accounts per journey:
 * A first conversation, B removed connection, C block, D reporting, E network reliability,
 * F unauthorized access. Every account is disposable and lives in the E2E database only.
 */

type Member = { context: BrowserContext; page: Page; id: string; email: string; name: string; errors: string[] };
type Message = { id: string; seq: number; body: string; sender_id: string | null; is_mine: boolean };

const suffix = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 5);

/** A fresh member in their own browser context. `allowed` = deliberate 4xx responses. */
async function member(browser: Browser, tag: string, name: string, allowed: RegExp[] = []): Promise<Member> {
  const context = await browser.newContext();
  const page = await context.newPage();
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
  const { email } = await createMember(page, { tag, name, universities: [UT_DALLAS] });
  const id = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  return { context, page, id, email, name, errors };
}

/** The guarded test `page` as a member (its unexpected errors fail the test via `guard`). */
async function pageMember(page: Page, tag: string, name: string): Promise<Omit<Member, "context" | "errors">> {
  const { email } = await createMember(page, { tag, name, universities: [UT_DALLAS] });
  const id = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  return { page, id, email, name };
}

/** Request + accept through the API, then the pair's conversation id. */
async function connect(a: { page: Page; id: string }, b: { page: Page; id: string }): Promise<string> {
  const sent = await apiSend<{ id: string }>(a.page, "POST", "/connections/requests", { recipient_id: b.id, reason: "study_partner", message: "Study group?" });
  expect(sent.status).toBe(201);
  expect((await apiSend(b.page, "PATCH", `/connections/requests/${sent.body!.id}`, { action: "accept" })).status).toBe(200);
  const opened = await apiSend<{ id: string }>(a.page, "POST", "/conversations", { user_id: b.id });
  expect(opened.status).toBe(200);
  return opened.body!.id;
}

function sendApi(page: Page, conversationId: string, body: string, clientId = randomUUID()) {
  return apiSend<Message & { error?: { code: string } }>(page, "POST", `/conversations/${conversationId}/messages`, { body, client_message_id: clientId });
}

async function history(page: Page, conversationId: string): Promise<Message[]> {
  const response = await apiJson<{ items: Message[] }>(page, `/conversations/${conversationId}/messages?limit=100`);
  expect(response.status).toBe(200);
  return response.body.items;
}

function thread(page: Page, otherName: string) {
  return page.getByRole("list", { name: `Messages with ${otherName}` });
}

/** Waits until the bubbles read exactly these texts, in order ("You: …" or "<name>: …"). */
async function expectBubbles(page: Page, otherName: string, texts: string[]) {
  await expect(thread(page, otherName).locator("li[data-seq] > div > p")).toHaveText(texts);
}

async function sendInUi(page: Page, otherName: string, body: string) {
  const box = page.getByRole("textbox", { name: `Message ${otherName}` });
  await box.fill(body);
  const stored = page.waitForResponse((r) => r.request().method() === "POST" && /\/conversations\/[^/]+\/messages$/.test(r.url()));
  await box.press("Enter");
  const response = await stored;
  await expect(box).toHaveValue("");
  return response;
}

test("Journey A: a first conversation between two new connections, live in both browsers and kept across reloads", async ({ page, browser }) => {
  test.setTimeout(180_000);
  const a = await pageMember(page, "dm-a", `Avery Chat ${suffix()}`);
  const b = await member(browser, "dm-b", `Blake Chat ${suffix()}`);

  // A finds B and asks to connect; B accepts.
  await page.goto(`/students?tab=search&q=${encodeURIComponent(b.name)}`);
  await page.getByRole("article").filter({ hasText: b.name }).getByRole("button", { name: `Connect with ${b.name}` }).click();
  await page.getByRole("dialog").getByRole("combobox", { name: "Reason" }).click();
  await page.getByRole("option", { name: "Study partner" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Send request" }).click();
  await expect(page.getByText(`Request sent to ${b.name}.`)).toBeVisible();
  // Pending isn't enough to message.
  await page.goto(`/students/${b.id}`);
  await expect(page.getByRole("heading", { level: 1, name: new RegExp(b.name) })).toBeVisible();
  await expect(page.getByRole("link", { name: `Message ${b.name}` })).toHaveCount(0);
  await b.page.goto("/connections?tab=received");
  await b.page.getByRole("button", { name: `Accept ${a.name}'s request` }).click();
  await expect(b.page.getByText(`You're now connected with ${a.name}.`)).toBeVisible();

  // A opens B's profile and chooses Message.
  await page.reload();
  await page.getByRole("link", { name: `Message ${b.name}` }).click();
  await page.waitForURL(/\/messages\/[0-9a-f-]{36}$/);
  const conversationId = page.url().split("/").at(-1)!;
  await expect(page.getByRole("heading", { level: 2, name: `Conversation with ${b.name}` })).toBeVisible();
  await expect(page.getByText(`You asked to connect with ${b.name}`)).toBeVisible(); // pinned request
  expect((await sendInUi(page, b.name, "Hi Blake! Want to compare notes for CS 3345?")).status()).toBe(201);
  await expect(thread(page, b.name).getByText("Hi Blake! Want to compare notes for CS 3345?")).toBeVisible();

  // B sees the new conversation, unread, in the inbox and the notification center.
  await expect.poll(async () => (await apiJson(b.page, "/conversations/unread-count")).body).toEqual({ unread_conversations: 1, unread_messages: 1 });
  await b.page.goto("/messages");
  const row = b.page.getByRole("link", { name: new RegExp(a.name) });
  await expect(row).toContainText("Want to compare notes");
  await expect(row.getByText("1 unread message")).toBeAttached();
  await b.page.goto("/notifications");
  await b.page.getByRole("link", { name: `${a.name} sent you a new message` }).click();
  await b.page.waitForURL(new RegExp(`/messages/${conversationId}$`));
  await expect(thread(b.page, a.name).getByText("Hi Blake! Want to compare notes for CS 3345?")).toBeVisible();
  // Reading it clears the badge and the notification.
  await expect.poll(async () => (await apiJson(b.page, "/conversations/unread-count")).body).toEqual({ unread_conversations: 0, unread_messages: 0 });
  await expect.poll(async () => (await apiJson<{ count: number }>(b.page, "/notifications/unread-count")).body.count).toBe(0);

  // B replies; A's open conversation picks it up without a reload (polling).
  expect((await sendInUi(b.page, a.name, "Yes! Library at 4?\nI'll bring the practice exam.")).status()).toBe(201);
  await expect(thread(page, b.name).getByText("Yes! Library at 4?", { exact: false })).toBeVisible({ timeout: 15_000 });

  // Both reload: the history is stored, in order, for both.
  await page.reload();
  await b.page.reload();
  await expectBubbles(page, b.name, [
    "You: Hi Blake! Want to compare notes for CS 3345?",
    `${b.name}: Yes! Library at 4?\nI'll bring the practice exam.`,
  ]);
  await expectBubbles(b.page, a.name, [
    `${a.name}: Hi Blake! Want to compare notes for CS 3345?`,
    "You: Yes! Library at 4?\nI'll bring the practice exam.",
  ]);
  expect((await history(page, conversationId)).map((m) => m.seq)).toEqual([1, 2]);

  // Phone width: the conversation fits, and Back returns to the inbox.
  await page.setViewportSize({ width: 375, height: 800 });
  await page.reload();
  await expect(page.getByRole("textbox", { name: `Message ${b.name}` })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
  await page.getByRole("link", { name: "Back to conversations" }).click();
  await page.waitForURL(/\/messages$/);
  await expect(page.getByRole("link", { name: new RegExp(b.name) })).toBeVisible();

  expect(b.errors).toEqual([]);
  await b.context.close();
});

test("Journey B: after a connection is removed nobody can send, and the history stays readable", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const a = await pageMember(page, "dm-rm-a", `Avery Removal ${suffix()}`);
  const b = await member(browser, "dm-rm-b", `Blake Removal ${suffix()}`, [/\/conversations\/[^/]+\/messages$/]);
  const conversationId = await connect(a, b);
  expect((await sendApi(page, conversationId, "See you Monday")).status).toBe(201);
  expect((await sendApi(b.page, conversationId, "Monday works")).status).toBe(201);
  await b.page.goto(`/messages/${conversationId}`);
  await expect(thread(b.page, a.name).getByText("See you Monday")).toBeVisible();

  // A removes the connection.
  await page.goto("/connections");
  await page.getByRole("button", { name: `Remove connection with ${b.name}` }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Remove connection" }).click();
  await expect(page.getByText(`Removed ${b.name} from your connections.`)).toBeVisible();

  // B, still on the open conversation, tries to send: the API refuses and the composer closes.
  const box = b.page.getByRole("textbox", { name: `Message ${a.name}` });
  await box.fill("Are we still on?");
  const refused = b.page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/messages"));
  await box.press("Enter");
  expect((await refused).status()).toBe(409);
  await expect(b.page.getByRole("note")).toContainText("You're no longer connected");
  await expect(box).toHaveCount(0);

  // Direct API calls get the same answer, both ways.
  for (const sender of [page, b.page]) {
    const response = await sendApi(sender, conversationId, "Sneaking one in");
    expect(response.status).toBe(409);
    expect(response.body?.error?.code).toBe("not_connected");
  }
  expect((await apiSend(b.page, "POST", "/conversations", { user_id: a.id })).status).toBe(409);
  // History (documented policy): still readable by both, read-only, after a reload.
  await b.page.reload();
  await expectBubbles(b.page, a.name, [`${a.name}: See you Monday`, "You: Monday works"]);
  await page.goto(`/messages/${conversationId}`);
  await expect(page.getByRole("note")).toContainText("You're no longer connected");
  expect((await history(page, conversationId)).map((m) => m.body)).toEqual(["See you Monday", "Monday works"]);
  // And no Message action on the profile any more.
  await page.goto(`/students/${b.id}`);
  await expect(page.getByRole("heading", { level: 1, name: new RegExp(b.name) })).toBeVisible();
  await expect(page.getByRole("link", { name: `Message ${b.name}` })).toHaveCount(0);

  expect(b.errors).toEqual([]);
  await b.context.close();
});

test("Journey C: a block stops messages both ways without revealing it, and unblocking doesn't reopen them", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const a = await pageMember(page, "dm-bl-a", `Avery Guard ${suffix()}`);
  const b = await member(browser, "dm-bl-b", `Blake Guard ${suffix()}`, [/\/conversations\/[^/]+\/messages$/]);
  const conversationId = await connect(a, b);
  expect((await sendApi(b.page, conversationId, "Hey there")).status).toBe(201);
  await b.page.goto(`/messages/${conversationId}`);
  await expect(thread(b.page, a.name).getByText("Hey there")).toBeVisible();

  // A blocks B from the conversation's menu.
  await page.goto(`/messages/${conversationId}`);
  await page.getByRole("button", { name: `More actions for ${b.name}` }).click();
  await page.getByRole("menuitem", { name: `Block ${b.name}` }).click();
  await page.getByRole("alertdialog", { name: `Block ${b.name}?` }).getByRole("button", { name: "Block", exact: true }).click();
  await page.waitForURL(/\/settings\/blocked$/);

  // B tries to send: refused with the generic "unavailable", and the conversation turns read-only.
  const box = b.page.getByRole("textbox", { name: `Message ${a.name}` });
  await box.fill("Hello?");
  const refused = b.page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/messages"));
  await box.press("Enter");
  expect((await refused).status()).toBe(409);
  await expect(b.page.getByRole("note")).toContainText("This conversation is unavailable");
  // No bypass through the API, and nothing names a block.
  const direct = await sendApi(b.page, conversationId, "API bypass?");
  expect([direct.status, direct.body?.error?.code]).toEqual([409, "unavailable"]);
  expect(JSON.stringify(direct.body)).not.toMatch(/block/i);
  expect((await apiSend(b.page, "POST", "/conversations", { user_id: a.id })).status).toBe(404);
  await b.page.goto("/messages");
  await expect(b.page.getByRole("link", { name: /UniBridge member/ })).toBeVisible();
  await expect(b.page.getByText(a.name)).toHaveCount(0);
  expect((await apiJson(b.page, "/conversations/unread-count")).body).toEqual({ unread_conversations: 0, unread_messages: 0 });
  // The history is kept (evidence for reports), read-only.
  expect((await history(b.page, conversationId)).map((m) => m.body)).toEqual(["Hey there"]);

  // A unblocks: the connection that the block ended doesn't come back, so messaging stays closed.
  await page.getByRole("button", { name: `Unblock ${b.name}` }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Unblock" }).click();
  await expect(page.getByText(`You unblocked ${b.name}.`)).toBeVisible();
  const after = await sendApi(b.page, conversationId, "Unblocked now?");
  expect([after.status, after.body?.error?.code]).toEqual([409, "not_connected"]);
  await page.goto(`/messages/${conversationId}`);
  await expect(page.getByRole("note")).toContainText("You're no longer connected");
  expect((await history(page, conversationId)).length).toBe(1);

  expect(b.errors).toEqual([]);
  await b.context.close();
});

test("Journey D: reporting a message; staff review it in the moderation workflow and only an admin reads the text", async ({ page, browser }) => {
  test.setTimeout(240_000);
  const a = await pageMember(page, "dm-rep-a", `Avery Report ${suffix()}`);
  const b = await member(browser, "dm-rep-b", `Blake Report ${suffix()}`);
  const conversationId = await connect(a, b);
  const offensive = `You are worthless ${suffix()}`;
  expect((await sendApi(b.page, conversationId, "hi")).status).toBe(201);
  expect((await sendApi(b.page, conversationId, offensive)).status).toBe(201);

  // A reports the message from the conversation.
  await page.goto(`/messages/${conversationId}`);
  const bubble = thread(page, b.name).locator("li[data-seq]").filter({ hasText: offensive });
  await bubble.hover();
  await bubble.getByRole("button", { name: "Report this message" }).click();
  const dialog = page.getByRole("dialog", { name: `Report a message from ${b.name}` });
  await expect(dialog.getByText(offensive)).toBeVisible();
  await dialog.getByRole("combobox", { name: "What's wrong?" }).click();
  await page.getByRole("option", { name: "Harassment or bullying" }).click();
  await dialog.getByLabel("Details (optional)").fill("Started after I said I was busy.");
  await dialog.getByRole("checkbox", { name: "Share this message with UniBridge moderators" }).check();
  const sent = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/reports"));
  await dialog.getByRole("button", { name: "Send report" }).click();
  expect((await sent).status()).toBe(201);
  await expect(page.getByRole("heading", { name: "Thanks, we received your report" })).toBeVisible();
  await page.getByRole("button", { name: "Done" }).click();
  expect((await apiJson<{ items: { type: string }[] }>(page, "/notifications")).body.items[0].type).toBe("report_received");

  // A moderator sees the report in the queue, but not the message text.
  const moderator = await member(browser, "dm-mod", `Morgan Reviewer ${suffix()}`, [/\/evidence$/]);
  await grantStaff(moderator.page, moderator.email, "moderator");
  await moderator.page.goto("/admin/reports");
  const queued = moderator.page.getByRole("listitem").filter({ hasText: b.name });
  await expect(queued.getByText("Messages", { exact: true })).toBeVisible();
  await queued.getByRole("link", { name: /^Review/ }).click();
  await moderator.page.waitForURL(/\/admin\/reports\/[0-9a-f-]{36}$/);
  const reportId = moderator.page.url().split("/").at(-1)!;
  await expect(moderator.page.getByText("Private messages")).toBeVisible();
  await expect(moderator.page.getByText("Only admins can read reported messages", { exact: false })).toBeVisible();
  await expect(moderator.page.getByText(offensive)).toHaveCount(0);
  expect((await apiSend(moderator.page, "POST", `/admin/reports/${reportId}/evidence`, { reason: "Curious" })).status).toBe(403);
  const detail = await apiJson(moderator.page, `/admin/reports/${reportId}`);
  expect(JSON.stringify(detail.body)).not.toContain(offensive);

  // An admin states a reason and reads exactly the reported message; the reading is audited.
  const admin = await member(browser, "dm-admin", `Alex Keeper ${suffix()}`);
  await grantStaff(admin.page, admin.email, "admin");
  await admin.page.goto(`/admin/reports/${reportId}`);
  await admin.page.getByLabel("Why do you need to read them?").fill("Reviewing the harassment report");
  await admin.page.getByRole("button", { name: "Read the reported messages" }).click();
  const evidence = admin.page.getByRole("list", { name: "Reported messages" });
  await expect(evidence.getByText(offensive)).toBeVisible();
  await expect(evidence.getByText("hi", { exact: true })).toHaveCount(0); // not the rest of the conversation
  const audit = await apiJson<{ items: { action: string; actor: { id: string } | null }[] }>(admin.page, "/admin/audit-logs?action=report.message_evidence_viewed");
  expect(audit.body.items.some((entry) => entry.actor?.id === admin.id)).toBe(true);
  // Staff can't browse the conversation itself.
  expect((await apiJson(admin.page, `/conversations/${conversationId}`)).status).toBe(404);

  // The moderator decides through the existing workflow; the decision is recorded.
  const decided = await apiSend<{ status: string }>(moderator.page, "POST", `/admin/reports/${reportId}/decision`, {
    decision: "warn",
    reason: "Harassing message in a private conversation.",
  });
  expect(decided.body?.status).toBe("resolved");
  const actions = await apiJson<{ items: { action: string; report_id: string | null }[] }>(moderator.page, `/admin/moderation/actions?target_user_id=${b.id}`);
  expect(actions.body.items.filter((x) => x.report_id === reportId).map((x) => x.action).sort()).toEqual(["resolve_report", "warn_user"]);
  // The reported member gets a generic notice that never names the reporter.
  const feed = await apiJson<{ items: { type: string }[] }>(b.page, "/notifications");
  const notices = feed.body.items.filter((n) => n.type === "moderation_notice");
  expect(notices).toHaveLength(1);
  expect(JSON.stringify(notices)).not.toContain(a.name);

  for (const other of [b, moderator, admin]) {
    expect(other.errors, other.name).toEqual([]);
    await other.context.close();
  }
});

test("Journey E: a session that drops off catches up without duplicates, and retried sends are stored once", async ({ page, browser }) => {
  test.setTimeout(180_000);
  const a = await pageMember(page, "dm-net-a", `Avery Signal ${suffix()}`);
  const b = await member(browser, "dm-net-b", `Blake Signal ${suffix()}`);
  const conversationId = await connect(a, b);
  await page.goto(`/messages/${conversationId}`);
  await b.page.goto(`/messages/${conversationId}`);
  await expect(b.page.getByRole("textbox", { name: `Message ${a.name}` })).toBeVisible();

  // B's connection drops while A keeps writing.
  await b.context.setOffline(true);
  for (const body of ["One", "Two", "Three"]) {
    expect((await sendInUi(page, b.name, body)).status()).toBe(201);
  }
  await expect(b.page.getByText("Can't reach UniBridge", { exact: false })).toBeVisible({ timeout: 15_000 });
  // Back online: everything missed arrives once, in order.
  await b.context.setOffline(false);
  await expect(thread(b.page, a.name).getByText("Three")).toBeVisible({ timeout: 15_000 });
  await expectBubbles(b.page, a.name, [`${a.name}: One`, `${a.name}: Two`, `${a.name}: Three`]);
  await expect(b.page.getByText("Can't reach UniBridge", { exact: false })).toHaveCount(0);

  // B sends while offline: not confirmed, the draft stays; pressing Send again stores it once.
  await b.context.setOffline(true);
  const box = b.page.getByRole("textbox", { name: `Message ${a.name}` });
  await box.fill("Sent from a tunnel");
  await box.press("Enter");
  // (Scoped: Next.js's route announcer is an alert too.)
  await expect(b.page.getByRole("alert").filter({ hasText: "won't be sent twice" })).toBeVisible();
  await expect(box).toHaveValue("Sent from a tunnel");
  await b.context.setOffline(false);
  const stored = b.page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/messages"));
  await b.page.getByRole("button", { name: "Send message" }).click();
  expect((await stored).status()).toBe(201);
  await expect(box).toHaveValue("");
  await expect(thread(page, b.name).getByText("Sent from a tunnel")).toBeVisible({ timeout: 15_000 });

  // A retried request with the same client id returns the stored message instead of a copy.
  const clientId = randomUUID();
  const first = await sendApi(page, conversationId, "Exactly once", clientId);
  const retry = await sendApi(page, conversationId, "Exactly once", clientId);
  expect([first.status, retry.status]).toEqual([201, 200]);
  expect(retry.body?.id).toBe(first.body?.id);
  const stored5 = await history(b.page, conversationId);
  expect(stored5.map((m) => m.body)).toEqual(["One", "Two", "Three", "Sent from a tunnel", "Exactly once"]);
  expect(stored5.map((m) => m.seq)).toEqual([1, 2, 3, 4, 5]);
  // Two sessions, same view after a reload: no duplicates anywhere.
  await page.reload();
  await expect(thread(page, b.name).getByText("Exactly once")).toBeVisible();
  await expect(thread(page, b.name).locator("li[data-seq]")).toHaveCount(5);

  expect(b.errors.filter((e) => !/ERR_INTERNET_DISCONNECTED|Failed to fetch|NetworkError/.test(e))).toEqual([]);
  await b.context.close();
});

test("Journey E (server side): an API outage and a lost response mid-conversation recover without loss or duplicates", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const a = await pageMember(page, "dm-down-a", `Avery Outage ${suffix()}`);
  // B's 5xx responses below are produced on purpose.
  const b = await member(browser, "dm-down-b", `Blake Outage ${suffix()}`, [/\/api\/v1\/conversations\//]);
  const conversationId = await connect(a, b);
  await page.goto(`/messages/${conversationId}`);
  await b.page.goto(`/messages/${conversationId}`);
  const box = b.page.getByRole("textbox", { name: `Message ${a.name}` });
  await expect(box).toBeVisible();

  // 1. The API is down for B (every conversation request answers 503) while A keeps writing.
  const outage = "**/api/v1/conversations/**";
  await b.page.route(outage, (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: { code: "service_unavailable", message: "Service unavailable" } }) }),
  );
  for (const body of ["During the outage 1", "During the outage 2"]) {
    expect((await sendInUi(page, b.name, body)).status()).toBe(201);
  }
  await expect(b.page.getByText("Can't reach UniBridge right now", { exact: false })).toBeVisible({ timeout: 20_000 });
  await box.fill("Written while it was down");
  await box.press("Enter");
  await expect(b.page.getByRole("alert").filter({ hasText: "won't be sent twice" })).toBeVisible();
  await expect(box).toHaveValue("Written while it was down");

  // 2. It comes back: B catches up (each message once, in order), then sends the kept draft.
  await b.page.unroute(outage);
  await expectBubbles(b.page, a.name, [`${a.name}: During the outage 1`, `${a.name}: During the outage 2`]);
  await expect(b.page.getByText("Can't reach UniBridge right now", { exact: false })).toHaveCount(0);
  const sent = b.page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/messages"));
  await b.page.getByRole("button", { name: "Send message" }).click();
  expect((await sent).status()).toBe(201);
  await expect(box).toHaveValue("");

  // 3. A send is stored, but its answer is lost on the way back (proxy 502 after the commit).
  let lost = 0;
  await b.page.route(/\/api\/v1\/conversations\/[^/]+\/messages$/, async (route) => {
    if (route.request().method() !== "POST" || lost > 0) return route.continue();
    lost += 1;
    await route.fetch(); // reaches the API, which stores the message...
    return route.fulfill({ status: 502, contentType: "text/plain", body: "Bad gateway" }); // ...the reply never arrives
  });
  await box.fill("Did this arrive?");
  await box.press("Enter");
  await expect(b.page.getByRole("alert").filter({ hasText: "won't be sent twice" })).toBeVisible();
  await expect(box).toHaveValue("Did this arrive?");
  await expect(thread(page, b.name).getByText("Did this arrive?")).toBeVisible({ timeout: 15_000 }); // it was stored
  const retried = b.page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/messages"));
  await b.page.getByRole("button", { name: "Send message" }).click();
  expect((await retried).status()).toBe(200); // the stored message, not a copy
  await expect(box).toHaveValue("");
  await b.page.unroute(/\/api\/v1\/conversations\/[^/]+\/messages$/);

  const stored = await history(page, conversationId);
  expect(stored.map((m) => m.body)).toEqual(["During the outage 1", "During the outage 2", "Written while it was down", "Did this arrive?"]);
  expect(stored.map((m) => m.seq)).toEqual([1, 2, 3, 4]);
  await expectBubbles(b.page, a.name, [
    `${a.name}: During the outage 1`,
    `${a.name}: During the outage 2`,
    "You: Written while it was down",
    "You: Did this arrive?",
  ]);

  expect(b.errors).toEqual([]);
  await b.context.close();
});

test("Journey F: outsiders, forged ids and suspended members can't read or send, and message text never leaks", async ({ page, browser, guard }) => {
  test.setTimeout(240_000);
  guard.allow(/\/api\/v1\/conversations\/[0-9a-f-]+(\/messages)?$/); // the outsider's page, refused on purpose
  const a = await member(browser, "dm-sec-a", `Avery Vault ${suffix()}`);
  const b = await member(browser, "dm-sec-b", `Blake Vault ${suffix()}`);
  const conversationId = await connect(a, b);
  await b.page.goto("about:blank"); // B is suspended below: no app page polling in the background
  const secret = `Locker code 4417 ${suffix()}`;
  const stored = await sendApi(a.page, conversationId, secret);
  expect(stored.status).toBe(201);

  // C, an unrelated member, can't read, write or mark anything: always the same 404.
  const c = await pageMember(page, "dm-sec-c", `Casey Outsider ${suffix()}`);
  const forged = randomUUID();
  for (const id of [conversationId, forged]) {
    const answers = [
      await apiJson(c.page, `/conversations/${id}`),
      await apiJson(c.page, `/conversations/${id}/messages`),
      await sendApi(c.page, id, "let me in"),
      await apiSend(c.page, "POST", `/conversations/${id}/read`, { up_to_seq: 99 }),
    ];
    for (const answer of answers) {
      expect(answer.status).toBe(404);
      expect(JSON.stringify(answer.body)).not.toContain(secret);
    }
  }
  await page.goto(`/messages/${conversationId}`);
  await expect(page.getByText("We couldn't find that conversation")).toBeVisible();
  await expect(page.getByText(secret)).toHaveCount(0);
  expect((await apiJson<{ items: unknown[] }>(c.page, "/conversations")).body.items).toEqual([]);
  // B's read state didn't move (C's attempt changed nothing).
  expect((await apiJson(b.page, "/conversations/unread-count")).body).toEqual({ unread_conversations: 1, unread_messages: 1 });

  // A forged sender id is ignored: the session decides who sent it.
  const spoof = await apiSend<Message>(a.page, "POST", `/conversations/${conversationId}/messages`, {
    body: "Am I Blake?",
    client_message_id: randomUUID(),
    sender_id: b.id,
  });
  expect([spoof.status, spoof.body?.sender_id]).toEqual([201, a.id]);

  // A suspended member can't send (their session is refused), and is shown as unavailable.
  const admin = await member(browser, "dm-sec-admin", `Alex Keeper ${suffix()}`);
  await grantStaff(admin.page, admin.email, "admin");
  const suspended = await apiSend(admin.page, "POST", `/admin/users/${b.id}/actions`, { action: "suspend", reason: "Testing message access.", duration_days: 3 });
  expect(suspended.status).toBe(201);
  // Suspension ends B's sessions at once; signing in again is refused with the reason.
  const refused = await sendApi(b.page, conversationId, "Still here?");
  expect([refused.status, refused.body?.error?.code]).toEqual([401, "not_authenticated"]);
  const login = await apiSend<{ error?: { code: string } }>(b.page, "POST", "/auth/login", { email: b.email, password: PASSWORD });
  expect([login.status, login.body?.error?.code]).toEqual([403, "account_suspended"]);
  const detail = await apiJson<{ can_send: boolean; cannot_send_reason: string; other_user: { masked: boolean } }>(a.page, `/conversations/${conversationId}`);
  expect([detail.body.can_send, detail.body.cannot_send_reason, detail.body.other_user.masked]).toEqual([false, "unavailable", true]);
  expect((await sendApi(a.page, conversationId, "Hello?")).status).toBe(409);
  // Reinstate (disposable account) so the journey leaves no suspended session behind.
  expect((await apiSend(admin.page, "POST", `/admin/users/${b.id}/actions`, { action: "reinstate", reason: "Test finished." })).status).toBe(201);

  // Message text appears in no other API, page or email.
  const anonymous = await browser.newContext();
  expect((await anonymous.request.get(`${API_URL}/api/v1/conversations`)).status()).toBe(401);
  await anonymous.close();
  for (const viewer of [a.page, b.page, c.page]) {
    expect(JSON.stringify((await apiJson(viewer, "/notifications")).body)).not.toContain(secret);
  }
  expect(JSON.stringify((await apiJson(c.page, `/profiles/${a.id}`)).body)).not.toContain(secret);
  const emails = (await (await fetch(`${API_URL}/api/v1/dev/outbox?to=${encodeURIComponent(b.email)}&limit=20`)).json()) as { subject: string; body_text: string | null }[];
  expect(emails.some((e) => e.subject.startsWith("New message from"))).toBe(true);
  expect(JSON.stringify(emails)).not.toContain(secret);

  for (const other of [a, b, admin]) {
    expect(other.errors, other.name).toEqual([]);
    await other.context.close();
  }
});
