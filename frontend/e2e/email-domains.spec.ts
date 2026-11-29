import type { Browser, Page } from "@playwright/test";

import { apiJson, apiSend, createMember, grantRole, PASSWORD, readEmail, requestDomain } from "./support/app";
import { expect, test } from "./support/fixtures";

/**
 * D4b staff email-domain review. Fictional data only: domains are subdomains of the RFC 2606
 * reserved `example.net`, linked to member-suggested draft universities with made-up names, in
 * the isolated E2E database. No real institution is linked, approved or revoked.
 */

const ACCESS_DENIED = "You don't have access to moderation";
const run = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

async function suggestDraft(page: Page, name: string): Promise<string> {
  const created = await apiSend<{ id: string }>(page, "POST", "/universities/suggestions", {
    name,
    city: "Fictionville",
    state: "TX",
    country: "US",
  });
  expect(created.status).toBe(201);
  return created.body!.id;
}

async function membershipStatus(page: Page, membershipId: string): Promise<string | undefined> {
  const mine = await apiJson<{ id: string; verification_status: string }[]>(page, "/memberships");
  return mine.body.find((row) => row.id === membershipId)?.verification_status;
}

async function staffMember(browser: Browser, tag: string, name: string, role: "moderator" | "admin") {
  const context = await browser.newContext();
  const page = await context.newPage();
  const member = await createMember(page, { tag, name });
  grantRole(member.email, role);
  return { context, page, ...member };
}

async function addEvidence(page: Page, kind: string, about: string | RegExp, reference: string) {
  const form = page.locator("form").filter({ has: page.getByRole("button", { name: "Add evidence" }) });
  await form.getByRole("combobox", { name: "Kind" }).click();
  await page.getByRole("option", { name: kind, exact: true }).click();
  await form.getByRole("combobox", { name: "About" }).click();
  await page.getByRole("option", { name: about }).click();
  await form.getByLabel("Reference").fill(reference);
  await form.getByRole("button", { name: "Add evidence" }).click();
  await expect(page.getByText("Evidence added.")).toBeVisible();
}

test("a moderator triages requests and collects evidence; trust decisions stay with administrators", async ({ page, browser }) => {
  const id = run();
  const domain = `e2e-${id}.example.net`;
  const requestedAt = `E2E Fictional College ${id}`;
  const otherDraft = `E2E Fictional Institute ${id}`;

  // Two members name the same fictional domain for the same draft college.
  const member = await createMember(page, { tag: "domain-req", name: "Avery Lund" });
  const universityId = await suggestDraft(page, requestedAt);
  await suggestDraft(page, otherDraft);
  const second = await browser.newContext();
  const secondPage = await second.newPage();
  const another = await createMember(secondPage, { tag: "domain-req2", name: "Morgan Pike" });
  await second.close();
  requestDomain([member.email, another.email], universityId, domain);

  const moderator = await staffMember(browser, "domain-mod", "Riley Quinn", "moderator");
  const mod = moderator.page;
  await mod.goto("/admin/domains/requests");
  const nav = mod.getByRole("navigation", { name: "Email domains" });
  await expect(nav.getByRole("link", { name: "Requests" })).toHaveAttribute("aria-current", "page");
  await expect(nav.getByRole("link", { name: "Reviews" })).toHaveCount(0);

  // Grouped, banded and anonymous: the count is "fewer than 3", never who asked.
  const card = mod.getByRole("listitem").filter({ hasText: domain });
  await expect(card).toContainText(requestedAt);
  await expect(card).toContainText(/fewer than/i);
  await expect(card).not.toContainText(member.name);
  await card.getByRole("link", { name: "Open candidate" }).click();
  await expect(mod.getByRole("heading", { name: domain, level: 2 })).toBeVisible();

  // Moderators review and collect evidence; the approval is visibly an administrator's.
  await mod.getByRole("button", { name: "Start review" }).click();
  await expect(mod.getByText("Pending review").first()).toBeVisible();
  const approve = mod.getByRole("button", { name: "Approve", exact: true });
  await expect(approve).toBeDisabled();
  await expect(mod.getByText("Only administrators make this decision.").first()).toBeVisible();
  await expect(mod.getByRole("button", { name: "Revoke", exact: true })).toHaveCount(0);

  await addEvidence(mod, "DNS mail records", "The domain in general", `dig MX ${domain}`);
  await addEvidence(mod, "Student IT documentation", requestedAt, `https://it.${domain}/student-email`);
  const evidence = mod.getByRole("region", { name: "Evidence" });
  await expect(evidence.getByText("Supporting only", { exact: true })).toHaveCount(1);
  await expect(evidence.getByText("Qualifies", { exact: true })).toHaveCount(1);

  // The staff institution search includes drafts, and marks them.
  await mod.getByRole("button", { name: "Propose link" }).click();
  const dialog = mod.getByRole("dialog", { name: `Propose a link for ${domain}` });
  await dialog.getByRole("combobox", { name: "Institution" }).click();
  await mod.getByPlaceholder("Name or 6-digit UNITID").fill(otherDraft);
  const option = mod.getByRole("option", { name: new RegExp(otherDraft) });
  await expect(option).toContainText("Draft");
  await option.click();
  await dialog.getByRole("button", { name: "Propose link" }).click();
  await expect(mod.getByText(/proposed\. It grants nothing until approved/)).toBeVisible();
  const links = mod.getByRole("region", { name: /Institution links/ });
  await expect(links.getByText(otherDraft).filter({ visible: true })).toBeVisible();
  // Link decisions aren't offered to moderators at all.
  await expect(links.getByRole("button", { name: /Approve link to|Revoke link to|Remove link to/ })).toHaveCount(0);

  // The server refuses a moderator's approval whatever the page shows, and drafts stay private.
  expect((await apiSend(mod, "POST", `/admin/email-domains/${mod.url().split("/").pop()}/approve`)).status).toBe(403);
  const publicSearch = await apiJson<{ items: { name: string }[] }>(mod, `/universities?q=${encodeURIComponent(otherDraft)}`);
  expect(publicSearch.body.items.map((item) => item.name)).not.toContain(otherDraft);

  // Append-only history with copyable request ids.
  const history = mod.getByRole("region", { name: "History" });
  await expect(history.getByText("Evidence added").first()).toBeVisible();
  await expect(history.getByRole("button", { name: /Copy request id/ }).first()).toBeVisible();

  // Moderators can't open the verification review queue, even by URL.
  await mod.goto("/admin/domains/reviews");
  await expect(mod.getByText("Only administrators review verifications")).toBeVisible();
  await moderator.context.close();
});

test("an administrator approves after step-up and revokes against a current impact preview", async ({ page, browser, guard }) => {
  const id = run();
  const domain = `e2e-${id}.example.net`;
  const college = `E2E Fictional College ${id}`;

  // A member at a fictional draft college, who will verify through the fictional domain.
  const member = await createMember(page, { tag: "domain-stu", name: "Casey Fennick" });
  const universityId = await suggestDraft(page, college);
  const membership = await apiSend<{ id: string }>(page, "POST", "/memberships", { university_id: universityId, relationship: "enrolled" });
  expect(membership.status).toBe(201);

  const admin = await staffMember(browser, "domain-adm", "Jordan Hale", "admin");
  const ad = admin.page;
  const created = await apiSend<{ id: string }>(ad, "POST", "/admin/email-domains", { domain, university_id: universityId });
  expect(created.status).toBe(201);
  const domainId = created.body!.id;
  await ad.goto(`/admin/domains/${domainId}`);
  await expect(ad.getByRole("navigation", { name: "Email domains" }).getByRole("link", { name: "Reviews" })).toBeVisible();
  await ad.getByRole("button", { name: "Start review" }).click();
  await expect(ad.getByRole("button", { name: "Approve", exact: true })).toBeDisabled();
  await expect(ad.getByText(/Needs institution-authored evidence/).first()).toBeVisible();
  await addEvidence(ad, "Student IT documentation", "The domain in general", `https://it.${domain}/email`);
  await addEvidence(ad, "Institutional confirmation", college, `ticket E2E-${id}`);

  // Step-up: the first decision of a session asks for the password. Wrong password, then cancel:
  // nothing changes. The credential never appears in the page's storage.
  guard.allow(/\/api\/v1\/admin\/email-domains\/[^/]+\/approve$/); // the 403 reauth_required that opens the dialog
  guard.allow(/\/api\/v1\/auth\/reauth$/); // the wrong password, on purpose
  await ad.getByRole("button", { name: "Approve", exact: true }).click();
  await ad.getByRole("alertdialog", { name: `Approve ${domain}?` }).getByRole("button", { name: "Approve" }).click();
  const stepUp = ad.getByRole("dialog", { name: "Confirm it's you" });
  await expect(stepUp).toBeVisible();
  await expect(stepUp.getByLabel("Your password")).toBeFocused();
  await stepUp.getByLabel("Your password").fill("not-the-password-1");
  await stepUp.getByRole("button", { name: "Confirm" }).click();
  await expect(stepUp.getByRole("alert")).toBeVisible();
  await expect(stepUp.getByLabel("Your password")).toHaveValue("");
  await stepUp.getByRole("button", { name: "Cancel" }).click();
  await expect(stepUp).toBeHidden();
  await expect(ad.getByText("Pending review").first()).toBeVisible();
  const stored = await ad.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }));
  expect(stored).not.toContain("not-the-password-1");
  expect(stored).not.toContain(PASSWORD);

  // Then the right password: the decision is retried once and completes.
  await ad.getByRole("button", { name: "Approve", exact: true }).click();
  await ad.getByRole("alertdialog", { name: `Approve ${domain}?` }).getByRole("button", { name: "Approve" }).click();
  await stepUp.getByLabel("Your password").fill(PASSWORD);
  await stepUp.getByRole("button", { name: "Confirm" }).click();
  await expect(ad.getByText(`Approved ${domain}.`, { exact: false })).toBeVisible();
  await expect(ad.getByRole("heading", { name: domain, level: 2 }).locator("..")).toContainText("Approved");

  // Within the step-up window, the link approval needs no second prompt.
  const links = ad.getByRole("region", { name: /Institution links/ });
  await links.getByRole("button", { name: `Approve link to ${college}` }).click();
  await ad.getByRole("alertdialog", { name: `Approve the link to ${college}?` }).getByRole("button", { name: /Approve/ }).click();
  await expect(links.getByText("Approved").filter({ visible: true })).toBeVisible();
  await expect(stepUp).toBeHidden();

  // The member verifies through the fictional domain (the mailbox is fictional too).
  const address = `student.${id}@${domain}`;
  const started = await apiSend<{ verification_id: string }>(page, "POST", `/memberships/${membership.body!.id}/verify-email`, { email: address });
  expect(started.status).toBe(201);
  const [, code] = await readEmail(address, /Your verification code: (\d{6})/);
  expect((await apiSend(page, "POST", "/verifications/confirm", { verification_id: started.body!.verification_id, code })).status).toBe(200);
  expect(await membershipStatus(page, membership.body!.id)).toBe("verified");

  // Revoke: reason, the exact domain typed back, a current preview, Cancel focused first.
  await ad.reload();
  await ad.getByRole("button", { name: "Revoke", exact: true }).click();
  const revoke = ad.getByRole("alertdialog", { name: `Revoke ${domain}?` });
  await expect(revoke.getByRole("button", { name: "Cancel" })).toBeFocused();
  await expect(revoke.getByRole("region", { name: "Verifications that would be suspended" })).toContainText(college);
  await expect(revoke).toContainText(/1\s*verification/);
  const confirmButton = revoke.getByRole("button", { name: "Revoke domain" });
  await revoke.getByLabel("Reason").fill("E2E: fictional domain revoked for testing");
  await revoke.getByLabel(/to confirm/).fill(`www.${domain}`);
  await expect(confirmButton).toBeDisabled();
  await revoke.getByLabel(/to confirm/).fill(domain.toUpperCase());
  await expect(confirmButton).toBeEnabled();

  // Something changes after the preview was loaded: the server refuses the stale preview.
  const otherDraft = await suggestDraft(page, `E2E Fictional Annex ${id}`);
  expect((await apiSend(ad, "POST", `/admin/email-domains/${domainId}/links`, { university_id: otherDraft, scope: "institution" })).status).toBe(201);
  guard.allow(/\/api\/v1\/admin\/email-domains\/[^/]+\/revoke$/); // the 409 impact_preview_stale, on purpose
  await confirmButton.click();
  await expect(revoke.getByRole("alert")).toContainText("Something changed since you opened this preview");
  await expect(revoke).toBeVisible();
  await confirmButton.click();
  await expect(ad.getByText(`Revoked ${domain}. 1 verification suspended.`)).toBeVisible();
  await expect(ad.getByRole("heading", { name: domain, level: 2 }).locator("..")).toContainText("Revoked");

  // The suspension shows at once: the member's verification is no longer trusted.
  expect(await membershipStatus(page, membership.body!.id)).toBe("unverified");

  // The review queue lists it (domain only, never the address), and the administrator clears it.
  await ad.goto("/admin/domains/reviews");
  const row = ad.getByRole("listitem").filter({ hasText: member.name }).filter({ hasText: domain });
  await expect(row).toContainText(college);
  await expect(ad.getByText(address)).toHaveCount(0);
  await row.getByRole("button", { name: `Clear the verification for ${member.name}` }).click();
  const clear = ad.getByRole("alertdialog", { name: "Clear this verification?" });
  await clear.getByLabel("Reason").fill("E2E: fictional verification cleared");
  await clear.getByRole("button", { name: "Clear verification" }).click();
  await expect(ad.getByText("Verification cleared. The member can verify again.")).toBeVisible();

  // History: the decisions in order, each with a request id.
  await ad.goto(`/admin/domains/${domainId}`);
  const history = ad.getByRole("region", { name: "History" });
  await expect(history.getByText("Revoked").first()).toBeVisible();
  await expect(history.getByText("Approved").first()).toBeVisible();
  await admin.context.close();
});

test("the domain list adapts from 320px to desktop and explains outages and rate limits", async ({ page, guard }) => {
  const member = await createMember(page, { tag: "domain-list", name: "Taylor Brook" });
  grantRole(member.email, "admin");
  const id = run();
  const domain = `e2e-${id}.example.net`;
  expect((await apiSend(page, "POST", "/admin/email-domains", { domain })).status).toBe(201);

  await page.goto(`/admin/domains?q=${encodeURIComponent(domain)}`);
  await expect(page.getByRole("searchbox", { name: "Domain" })).toHaveValue(domain);
  await page.setViewportSize({ width: 1280, height: 900 });
  await expect(page.getByRole("table")).toBeVisible();
  await expect(page.getByRole("row", { name: new RegExp(domain) })).toBeVisible();
  for (const width of [768, 375, 320]) {
    await page.setViewportSize({ width, height: 800 });
    if (width < 640) await expect(page.getByRole("table")).toBeHidden();
    await expect(page.getByRole("link", { name: new RegExp(domain) }).first()).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `no horizontal scroll at ${width}px`).toBeLessThanOrEqual(0);
    // The moderation nav stays reachable on narrow screens.
    await expect(page.getByRole("navigation", { name: "Moderation" })).toBeVisible();
  }
  await page.setViewportSize({ width: 1280, height: 900 });

  // Filters live in the URL.
  await page.getByRole("combobox", { name: "Status" }).click();
  await page.getByRole("option", { name: "Approved", exact: true }).click();
  await expect(page).toHaveURL(/status=approved/);
  await expect(page.getByText("No domains match")).toBeVisible();

  // An outage: the list says so and offers a retry.
  guard.allow(/\/api\/v1\/admin\/email-domains/);
  await page.route(/\/api\/v1\/admin\/email-domains\?/, (route) => route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: { code: "service_unavailable", message: "Unavailable", request_id: "e2e-req" } }) }));
  await page.reload();
  await expect(page.getByText("Something didn't load")).toBeVisible();
  await page.unroute(/\/api\/v1\/admin\/email-domains\?/);

  // A rate limit on a decision: the staff member is told when to try again.
  const detail = await apiJson<{ items: { id: string }[] }>(page, `/admin/email-domains?q=${encodeURIComponent(domain)}`);
  await page.route(/\/review$/, (route) =>
    route.fulfill({
      status: 429,
      contentType: "application/json",
      body: JSON.stringify({ error: { code: "rate_limited", message: "Too many requests", details: { retry_after_seconds: 90 }, request_id: "e2e-req" } }),
    }),
  );
  await page.goto(`/admin/domains/${detail.body.items[0]!.id}`);
  await page.getByRole("button", { name: "Start review" }).click();
  await expect(page.getByText("Too many attempts in a short time. Try again in 2 minutes.")).toBeVisible();
  // No step-up dialog for anything but an explicit reauth_required.
  await expect(page.getByRole("dialog", { name: "Confirm it's you" })).toHaveCount(0);

  // Groups and requests load for staff.
  await page.goto("/admin/domains/groups");
  await expect(page.getByText(/Only names that suggest a district/)).toBeVisible();
  await page.goto("/admin/domains/requests");
  await expect(page.getByText(/nobody's\s+identity is shown/)).toBeVisible();
});

test("members can't open the staff domain screens or their API", async ({ page, guard }) => {
  guard.allow(/\/api\/v1\/admin\//);
  await createMember(page, { tag: "domain-member", name: "Sam Ortega" });
  await page.goto("/admin/domains");
  await expect(page.getByText(ACCESS_DENIED)).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Email domains" })).toHaveCount(0);
  expect((await apiJson(page, "/admin/email-domains")).status).toBe(403);
  expect((await apiJson(page, "/admin/institutions?q=fictional")).status).toBe(403);
});
