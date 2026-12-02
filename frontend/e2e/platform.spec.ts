import type { Browser, Page } from "@playwright/test";

import { apiJson, createMember, PASSWORD, signIn, signOut, UT_DALLAS } from "./support/app";
import { expect, isCancelledPrefetch, test } from "./support/fixtures";
import { watchHydration, withUrl } from "./support/diagnostics";

/**
 * The whole platform in one chain, as two real students would use it (master audit, phase 4):
 * a prospective student finds an enrolled student, connects, messages, asks about the university,
 * gets an answer, accepts it, and finds everything again after signing out and back in. Runs in
 * the default (Chrome) suite and in the WebKit/Firefox/iPhone projects (`npm run e2e:cross`).
 */

const suffix = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 5);

async function enrolledMember(browser: Browser, name: string) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors: string[] = [];
  watchHydration(page);
  page.on("pageerror", (error) => {
    if (!isCancelledPrefetch(error.message)) errors.push(withUrl(page, error.message));
  });
  const { email } = await createMember(page, { tag: "pf-enrolled", name, goal: /Already attending university/, universities: [UT_DALLAS] });
  const id = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  return { context, page, email, name, id, errors };
}

async function openNotification(page: Page, name: RegExp) {
  await page.goto("/notifications");
  await page.getByRole("link", { name }).first().click();
}

test("the full platform: discover, connect, message, ask, answer, accept, and it all persists", async ({ page, browser }) => {
  test.setTimeout(240_000);
  const prospectiveName = `Pia Platform ${suffix()}`;
  const { email } = await createMember(page, { tag: "pf-prospective", name: prospectiveName, universities: [UT_DALLAS] });
  const enrolled = await enrolledMember(browser, `Eli Platform ${suffix()}`);

  // Discovery → connection request → acceptance.
  await page.goto(`/students?tab=search&q=${encodeURIComponent(enrolled.name)}`);
  const card = page.getByRole("article").filter({ hasText: enrolled.name });
  await card.getByRole("button", { name: `Connect with ${enrolled.name}` }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("combobox", { name: "Reason" }).click();
  await page.getByRole("option", { name: "Study partner" }).click();
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(page.getByText(`Request sent to ${enrolled.name}.`)).toBeVisible();
  await enrolled.page.goto("/connections?tab=received");
  await enrolled.page.getByRole("button", { name: `Accept ${prospectiveName}'s request` }).click();
  await expect(enrolled.page.getByText(`You're now connected with ${prospectiveName}.`)).toBeVisible();

  // A private conversation, live in both browsers.
  await page.goto(`/students/${enrolled.id}`);
  await page.getByRole("link", { name: `Message ${enrolled.name}` }).click();
  const box = page.getByRole("textbox", { name: `Message ${enrolled.name}` });
  await box.fill("Hi! Could I ask you about first-year CS at UT Dallas?");
  await box.press("Enter");
  const conversation = page.getByRole("list", { name: `Messages with ${enrolled.name}` });
  await expect(conversation.getByText("Could I ask you about first-year CS")).toBeVisible();
  await enrolled.page.goto("/messages");
  await enrolled.page.getByRole("link", { name: new RegExp(prospectiveName) }).first().click();
  const reply = enrolled.page.getByRole("textbox", { name: `Message ${prospectiveName}` });
  await reply.fill("Of course, post it in Q&A so others can see the answer too.");
  await reply.press("Enter");
  await expect(conversation.getByText("post it in Q&A so others can see")).toBeVisible({ timeout: 15_000 }); // polling

  // Q&A: ask from the university, answer, notification, accept.
  const title = `What is the first-year CS workload at UT Dallas? ${suffix()}`;
  await page.goto("/questions/ask?university=ut-dallas");
  await expect(page.getByRole("combobox", { name: "University" })).toContainText("The University of Texas at Dallas");
  await page.getByRole("combobox", { name: "Category" }).click();
  await page.getByRole("option", { name: "Academics" }).click();
  await page.getByRole("textbox", { name: "Question" }).fill(title);
  await page.getByRole("textbox", { name: "Details" }).fill("How many hours a week do the first-year courses take, outside class?");
  await page.getByRole("button", { name: "Post question" }).click();
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  const questionUrl = page.url();

  await enrolled.page.goto(questionUrl);
  await enrolled.page.getByRole("textbox", { name: "Your answer" }).fill("About 12-15 hours a week; start the projects early.");
  await enrolled.page.getByRole("button", { name: "Post answer" }).click();
  await expect(enrolled.page.getByRole("article", { name: `Answer by ${enrolled.name}` })).toBeVisible();

  await openNotification(page, new RegExp(`${enrolled.name} answered your question`));
  await expect(page).toHaveURL(questionUrl);
  await page.getByRole("button", { name: "Accept this answer" }).click();
  await expect(page.getByText("Accepted by the person who asked", { exact: true })).toBeVisible();
  await openNotification(enrolled.page, /Your answer was accepted by the person who asked/);
  await expect(enrolled.page.getByRole("article", { name: `Answer by ${enrolled.name}` })).toBeFocused();

  // Sign out and back in: connection, conversation and the accepted answer are all still there.
  await signOut(page);
  await signIn(page, email, PASSWORD);
  await page.waitForURL(/\/dashboard$/);
  await page.goto("/connections");
  await expect(page.getByText(enrolled.name).first()).toBeVisible();
  await page.goto("/messages");
  await page.getByRole("link", { name: new RegExp(enrolled.name) }).first().click();
  const thread = page.getByRole("list", { name: `Messages with ${enrolled.name}` });
  await expect(thread.getByText("Could I ask you about first-year CS")).toBeVisible();
  await expect(thread.getByText("post it in Q&A so others can see")).toBeVisible();
  await page.goto(questionUrl);
  await expect(page.getByText("Accepted by the person who asked", { exact: true })).toBeVisible();

  expect(enrolled.errors).toEqual([]);
  await enrolled.context.close();
});
