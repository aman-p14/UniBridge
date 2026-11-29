import { apiJson, apiSend, createGroup } from "./support/app";
import { expect, test } from "./support/fixtures";
import {
  adminSession,
  approve,
  memberAt,
  run,
  verifyInUi,
} from "./support/verification";

/**
 * D4c member verification experience (D4 §10 E2E 1–4; the verification switch is in
 * verification-switch.spec.ts, which runs after every other desktop test). Fictional
 * data only: subdomains of the RFC 2606 reserved example.net, member-suggested draft colleges and
 * an administrator-entered fictional district, in the isolated E2E database.
 */

test("1 · an approved domain and link let a member verify, and the badge says exactly what was checked", async ({
  page,
  browser,
}) => {
  const id = run();
  const domain = `vc-${id}.example.net`;
  const college = `Fictional Valley College ${id}`;
  const member = await memberAt(page, "d4c-one", "Casey Fennick", college);
  const admin = await adminSession(browser, "d4c-adm1");
  await approve(admin.page, domain, member.universityId);
  const card = await verifyInUi(page, college, `casey.${id}@${domain}`);
  await expect(
    card.getByText(
      new RegExp(`^Verified ${domain.replace(/\./g, "\\.")} email`),
    ),
  ).toBeVisible();
  await admin.context.close();
});

test("2 · an unaccepted domain can be sent for review (domain only); approval is announced and the member verifies", async ({
  page,
  browser,
  guard,
}) => {
  const id = run();
  const domain = `rq-${id}.example.net`;
  const college = `Fictional Ridge College ${id}`;
  const address = `casey.${id}@${domain}`;
  const member = await memberAt(page, "d4c-two", "Casey Fennick", college);

  guard.allow(/\/api\/v1\/memberships\/[^/]+\/verify-email$/); // the 400 domain_not_accepted, on purpose
  const sent: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/api/v1/domain-requests"))
      sent.push(request.postData() ?? "");
  });
  await page.goto("/settings/affiliations");
  await page
    .locator('[data-slot="card"]')
    .filter({ hasText: college })
    .getByRole("button", { name: "Verify school email" })
    .click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("School email").fill(address);
  await dialog.getByRole("button", { name: /Send code/ }).click();
  await expect(
    dialog.getByText(`We can't verify ${domain} addresses for`),
  ).toBeVisible();
  await expect(dialog.getByText(/We send the domain only/)).toBeVisible();
  await dialog
    .getByRole("button", { name: "Ask UniBridge to review this domain" })
    .click();
  await expect(dialog.getByText(/We'll let you know if/)).toBeVisible();
  expect(sent).toHaveLength(1);
  expect(JSON.parse(sent[0]!)).toEqual({
    university_id: member.universityId,
    domain,
  });
  expect(sent[0]).not.toContain(`casey.${id}`);
  await page.keyboard.press("Escape");

  // Staff review it with evidence; approving the domain and this college's link tells the member.
  const admin = await adminSession(browser, "d4c-adm2");
  await approve(admin.page, domain, member.universityId);
  await page.goto("/notifications");
  await expect(
    page.getByText(`You can now verify your ${domain} email for ${college}`),
  ).toBeVisible();
  const card = await verifyInUi(page, college, address);
  await expect(
    card.getByText(
      new RegExp(`^Verified ${domain.replace(/\./g, "\\.")} email`),
    ),
  ).toBeVisible();
  await admin.context.close();
});

test("3 · revoking pauses the member's verification everywhere; clearing asks them to verify again", async ({
  page,
  browser,
}) => {
  const id = run();
  const domain = `rv-${id}.example.net`;
  const college = `Fictional Hill College ${id}`;
  const member = await memberAt(page, "d4c-three", "Casey Fennick", college);
  const admin = await adminSession(browser, "d4c-adm3");
  const domainId = await approve(admin.page, domain, member.universityId);
  const card = await verifyInUi(page, college, `casey.${id}@${domain}`);
  await expect(
    card.getByText(
      new RegExp(`^Verified ${domain.replace(/\./g, "\\.")} email`),
    ),
  ).toBeVisible();

  const impact = await apiJson<{ preview_token: string }>(
    admin.page,
    `/admin/email-domains/${domainId}/impact`,
  );
  const revoked = await apiSend<{ suspended: number }>(
    admin.page,
    "POST",
    `/admin/email-domains/${domainId}/revoke`,
    {
      reason: "Fictional: revoked for the E2E test",
      confirm_domain: domain,
      preview_token: impact.body.preview_token,
    },
  );
  expect(revoked.status).toBe(200);
  expect(revoked.body!.suspended).toBe(1);

  await page.goto("/settings/affiliations");
  await expect(
    card.getByText(
      /Verification paused while we review this school's email domain/,
    ),
  ).toBeVisible();
  await expect(card.getByRole("button", { name: /Verify/ })).toHaveCount(0);
  await expect(
    card.getByText(new RegExp(`^Verified ${domain.replace(/\./g, "\\.")}`)),
  ).toHaveCount(0);
  // Others see no badge for the paused claim.
  const viewer = await admin.page.request.get(
    `/api/v1/profiles/${(await apiJson<{ id: string }>(page, "/auth/me")).body.id}`,
  );
  expect(await viewer.text()).not.toContain(domain);
  await page.goto("/notifications");
  await expect(
    page.getByText(
      `Your ${domain} email verification for ${college} is paused`,
    ),
  ).toBeVisible();

  const queue = await apiJson<{
    items: { record_id: string; domain: string }[];
  }>(admin.page, "/admin/verification-reviews?state=suspended&limit=100");
  const record = queue.body.items.find((item) => item.domain === domain)!;
  expect(
    (
      await apiSend(
        admin.page,
        "POST",
        `/admin/verification-reviews/${record.record_id}/clear`,
        { reason: "Fictional: cleared" },
      )
    ).status,
  ).toBe(204);
  await page.goto("/settings/affiliations");
  await expect(
    card.getByText("Please verify your school email again."),
  ).toBeVisible();
  await expect(
    card.getByRole("button", { name: "Verify again" }),
  ).toBeVisible();
  await page.goto("/notifications");
  await expect(
    page.getByText(`Please verify your school email for ${college} again`),
  ).toBeVisible();
  await expect(page.getByText(/Fictional: cleared/)).toHaveCount(0);
  await admin.context.close();
});

test("4 · a shared district domain shows a shared badge and grants no campus trust", async ({
  page,
  browser,
}) => {
  const id = run();
  const domain = `dist-${id}.example.net`;
  const college = `Fictional Lake College ${id}`;
  const district = `Fictional Lake District ${id}`;
  const member = await memberAt(page, "d4c-four", "Casey Fennick", college);
  const group = createGroup(district);
  const admin = await adminSession(browser, "d4c-adm4");
  await approve(admin.page, domain, member.universityId, { group });
  const card = await verifyInUi(page, college, `casey.${id}@${domain}`);
  await expect(
    card.getByText(`Verified ${domain} email (shared by ${district})`, {
      exact: false,
    }),
  ).toBeVisible();
  await expect(
    card.getByText(
      /not which campus you attend, so your campus stays self-reported/,
    ),
  ).toBeVisible();
  const mine = await apiJson<
    { id: string; verification_scope: string; shared_group_name: string }[]
  >(page, "/memberships");
  const row = mine.body.find((m) => m.id === member.membershipId)!;
  expect(row.verification_scope).toBe("shared");
  expect(row.shared_group_name).toBe(district);
  await admin.context.close();
});
