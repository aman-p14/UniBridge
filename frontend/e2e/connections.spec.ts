import type { Browser, Page } from "@playwright/test";

import { apiJson, createMember } from "./support/app";
import { expect, isCancelledPrefetch, test } from "./support/fixtures";
import { watchHydration, withUrl } from "./support/diagnostics";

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
  page.on("response", (r) => {
    if (r.status() >= 400 && !/\/api\/v1\/(auth|staff)\/me$/.test(r.url())) errors.push(`HTTP ${r.status()} ${r.url()}`);
  });
  return errors;
}

/** A second, fully isolated member (own browser context, cookies and storage). */
async function secondMember(browser: Browser, tag: string, name: string) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = watch(page);
  await createMember(page, { tag, name });
  const me = await apiJson<{ id: string }>(page, "/auth/me");
  return { context, page, errors, id: me.body.id };
}

async function chooseReason(page: Page, reason: string) {
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("combobox", { name: "Reason" }).click();
  await page.getByRole("option", { name: reason }).click();
  return dialog;
}

const suffix = () => Date.now().toString(36);
type Paged = { total: number; items: { id: string; user: { id: string; display_name: string } }[] };

test("Journey C 9-11: A finds B, sends a request, B accepts from the notification, both are connected", async ({ page, browser }) => {
  test.setTimeout(90_000);
  const nameA = `Avery Link ${suffix()}`;
  const nameB = `Blake Link ${suffix()}`;
  await createMember(page, { tag: "conn-a", name: nameA });
  const idA = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  const b = await secondMember(browser, "conn-b", nameB);

  // A finds B in search and sends a request from the card.
  await page.goto("/students?tab=search");
  await page.getByLabel("Search members").fill(nameB);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const card = page.getByRole("article").filter({ hasText: nameB });
  await card.getByRole("button", { name: `Connect with ${nameB}` }).click();
  const dialog = await chooseReason(page, "Study partner");
  await expect(dialog.getByRole("heading", { name: `Connect with ${nameB}` })).toBeVisible();
  await dialog.getByLabel("Note (optional)").fill("Hi! Want to study for CS 3345 together?");
  const sent = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/connections/requests"));
  await dialog.getByRole("button", { name: "Send request" }).click();
  expect((await sent).status()).toBe(201);
  await expect(page.getByText(`Request sent to ${nameB}.`)).toBeVisible();
  await expect(card.getByText("Request sent")).toBeVisible();
  await expect(card.getByRole("button", { name: `Cancel request to ${nameB}` })).toBeVisible();

  // Stored: still "Request sent" after a reload, and listed under Sent.
  await page.reload();
  await expect(page.getByRole("article").filter({ hasText: nameB }).getByText("Request sent")).toBeVisible();
  await page.goto("/connections?tab=sent");
  await expect(page.getByRole("tab", { name: /Sent/, selected: true })).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: nameB }).getByText("Hi! Want to study for CS 3345 together?")).toBeVisible();

  // B is notified, follows the notification and accepts.
  await expect.poll(async () => (await apiJson<{ count: number }>(b.page, "/notifications/unread-count")).body.count).toBe(1);
  await b.page.goto("/notifications");
  await b.page.getByRole("link", { name: `${nameA} sent you a connection request` }).click();
  await expect(b.page).toHaveURL(/\/connections\?tab=received$/);
  const request = b.page.getByRole("listitem").filter({ hasText: nameA });
  await expect(request.getByText("Study partner")).toBeVisible();
  await expect(request.getByText("Hi! Want to study for CS 3345 together?")).toBeVisible();
  await request.getByRole("button", { name: `Accept ${nameA}'s request` }).click();
  await expect(b.page.getByText(`You're now connected with ${nameA}.`)).toBeVisible();
  await expect(b.page.getByText("No requests waiting for you")).toBeVisible();
  await b.page.getByRole("tab", { name: "Connections" }).click();
  await expect(b.page.getByRole("listitem").filter({ hasText: nameA }).getByText("Connected", { exact: true })).toBeVisible();

  // A sees the connection everywhere, and B's acceptance in the notifications.
  await page.goto("/connections");
  await expect(page.getByRole("listitem").filter({ hasText: nameB }).getByText("Connected", { exact: true })).toBeVisible();
  for (const [viewer, other] of [
    [page, b.id],
    [b.page, idA],
  ] as const) {
    const connections = await apiJson<Paged>(viewer, "/connections");
    expect(connections.body.items.map((c) => c.user.id)).toEqual([other]);
    const status = await apiJson<{ connection_status: string }>(viewer, `/connections/status/${other}`);
    expect(status.body.connection_status).toBe("connected");
  }
  await page.goto("/notifications");
  await page.getByRole("link", { name: `${nameB} accepted your connection request` }).click();
  await expect(page).toHaveURL(new RegExp(`/students/${b.id}$`));
  await expect(page.getByRole("heading", { level: 1, name: new RegExp(nameB) })).toBeVisible();
  await expect(page.getByText("Connected", { exact: true }).filter({ visible: true })).toBeVisible();

  // A removes the connection from the profile's "…" menu (after confirming); it's gone for both,
  // and A may reconnect. Message is the profile's main action, so removal isn't a button beside it.
  await expect(page.getByRole("button", { name: `Remove connection with ${nameB}` })).toHaveCount(0);
  await page.getByRole("button", { name: `More actions for ${nameB}` }).click();
  await page.getByRole("menuitem", { name: "Remove connection" }).click();
  const confirm = page.getByRole("alertdialog", { name: `Remove ${nameB} from your connections?` });
  await confirm.getByRole("button", { name: "Remove connection" }).click();
  await expect(page.getByText(`Removed ${nameB} from your connections.`)).toBeVisible();
  await expect(page.getByRole("button", { name: `Connect with ${nameB}` })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: `Connect with ${nameB}` })).toBeVisible();
  await b.page.goto("/connections");
  await expect(b.page.getByText("No connections yet")).toBeVisible();
  expect((await apiJson<Paged>(page, "/connections")).body.total).toBe(0);

  expect(b.errors).toEqual([]);
  await b.context.close();
});

test("cancel withdraws a request; declining is private; both persist and start cool-downs", async ({ page, browser }) => {
  test.setTimeout(90_000);
  const nameA = `Avery Pause ${suffix()}`;
  const nameB = `Blake Pause ${suffix()}`;
  await createMember(page, { tag: "conn-c", name: nameA });
  const idA = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  const b = await secondMember(browser, "conn-d", nameB);

  // A asks from B's profile, then cancels from the Sent tab.
  await page.goto(`/students/${b.id}`);
  await page.getByRole("button", { name: `Connect with ${nameB}` }).click();
  await chooseReason(page, "Networking");
  await page.getByRole("dialog").getByRole("button", { name: "Send request" }).click();
  await expect(page.getByText("Request sent", { exact: true })).toBeVisible();
  await expect.poll(async () => (await apiJson<{ count: number }>(b.page, "/notifications/unread-count")).body.count).toBe(1);

  await page.goto("/connections?tab=sent");
  await page.getByRole("button", { name: `Cancel request to ${nameB}` }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Cancel request" }).click();
  await expect(page.getByText("Request canceled.")).toBeVisible();
  await expect(page.getByText("No pending requests")).toBeVisible();
  // The request and its notification are withdrawn for B.
  expect((await apiJson<{ count: number }>(b.page, "/notifications/unread-count")).body.count).toBe(0);
  expect((await apiJson<Paged>(b.page, "/connections/requests?direction=incoming")).body.total).toBe(0);
  await page.goto(`/students/${b.id}`);
  await expect(page.getByText("You can send another request later")).toBeVisible();
  await expect(page.getByRole("button", { name: `Connect with ${nameB}` })).toHaveCount(0);

  // B asks A; A declines (after confirming). B is never told.
  await b.page.goto(`/students/${idA}`);
  await b.page.getByRole("button", { name: `Connect with ${nameA}` }).click();
  await chooseReason(b.page, "Mentorship");
  await b.page.getByRole("dialog").getByRole("button", { name: "Send request" }).click();
  await expect(b.page.getByText("Request sent", { exact: true })).toBeVisible();

  await page.goto("/connections?tab=received");
  await page.getByRole("button", { name: `Decline ${nameB}'s request` }).click();
  const confirm = page.getByRole("alertdialog", { name: `Decline ${nameB}'s request?` });
  await expect(confirm.getByText(/isn't told that you declined/)).toBeVisible();
  await confirm.getByRole("button", { name: "Decline request" }).click();
  await expect(page.getByText("Request declined.")).toBeVisible();
  await expect(page.getByText("No requests waiting for you")).toBeVisible();
  await page.reload();
  await expect(page.getByText("No requests waiting for you")).toBeVisible();

  await b.page.reload();
  await expect(b.page.getByText("You can send another request later")).toBeVisible();
  const feedB = await apiJson<{ items: { title: string }[] }>(b.page, "/notifications");
  expect(feedB.body.items).toEqual([]); // nothing about the decline (or the canceled request)
  for (const viewer of [page, b.page]) {
    expect((await apiJson<Paged>(viewer, "/connections")).body.total).toBe(0);
  }

  expect(b.errors).toEqual([]);
  await b.context.close();
});
