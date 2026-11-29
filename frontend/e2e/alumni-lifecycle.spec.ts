import { apiJson, apiSend, backdateVerification } from "./support/app";
import { expect, test } from "./support/fixtures";
import { adminSession, approve, memberAt, run, verifyInUi } from "./support/verification";

/**
 * D4d: alumni verification lifecycle (D4 §10 E2E 5 and the historical alumni case). Fictional
 * data only: example.net subdomains and member-suggested draft colleges in the E2E database;
 * verifications are backdated with the E2E-only test clock (never possible on a deployed database).
 */

async function setRelationship(page: Parameters<typeof apiSend>[0], membershipId: string, relationship: string) {
  const response = await apiSend(page, "PATCH", `/memberships/${membershipId}`, { relationship });
  expect(response.status).toBe(200);
}

test("5 · an expired verification made as an applicant gets no badge when the member switches to alum", async ({ page, browser }) => {
  const id = run();
  const domain = `app-${id}.example.net`;
  const college = `Fictional Applicant College ${id}`;
  const member = await memberAt(page, "d4d-app", "Casey Fennick", college, "applied");
  const admin = await adminSession(browser, "d4d-adm-a");
  await approve(admin.page, domain, member.universityId);
  await verifyInUi(page, college, `casey.${id}@${domain}`);
  backdateVerification(member.membershipId, 30);
  await setRelationship(page, member.membershipId, "alumni");

  await page.goto("/settings/affiliations");
  const card = page.locator('[data-slot="card"]').filter({ hasText: college });
  await expect(card.getByText("Verification expired. Renew it with your current school email.")).toBeVisible();
  await expect(card.getByText(/^Self-reported/)).toBeVisible();
  await expect(card.getByText(/Past verification|^Verified /)).toHaveCount(0);
  await expect(card.getByRole("button", { name: /Renew verification/ })).toBeVisible();
  const mine = await apiJson<{ id: string; verification_detail: string; verification_status: string }[]>(page, "/memberships");
  const row = mine.body.find((m) => m.id === member.membershipId)!;
  expect([row.verification_status, row.verification_detail]).toEqual(["expired", "expired"]);
  await admin.context.close();
});

test("an alum verified as a student keeps a labelled past verification, never a current one", async ({ page, browser }) => {
  const id = run();
  const domain = `alum-${id}.example.net`;
  const college = `Fictional Alumni College ${id}`;
  const member = await memberAt(page, "d4d-alum", "Casey Fennick", college, "enrolled");
  const admin = await adminSession(browser, "d4d-adm-b");
  await approve(admin.page, domain, member.universityId);
  await verifyInUi(page, college, `casey.${id}@${domain}`);
  backdateVerification(member.membershipId, 30);
  await setRelationship(page, member.membershipId, "alumni");

  await page.goto("/settings/affiliations");
  const card = page.locator('[data-slot="card"]').filter({ hasText: college });
  await expect(card.getByText(new RegExp(`^Past verification: ${domain.replace(/\./g, "\\.")} email`))).toBeVisible();
  await expect(card.getByText(/Past verification from .*not as current access to that mailbox/)).toBeVisible();
  await expect(card.getByText(/^Verified /)).toHaveCount(0);

  // Another member sees the same historical label, and it never counts as a current verification.
  const viewer = await admin.page.request.get(`/api/v1/profiles/${(await apiJson<{ id: string }>(page, "/auth/me")).body.id}`);
  const profile = (await viewer.json()) as { affiliations: { verified: boolean; verification_basis: string | null; verification_current: boolean }[] };
  expect(profile.affiliations[0]).toMatchObject({ verified: true, verification_basis: "historical", verification_current: false });
  const mine = await apiJson<{ id: string; verification_detail: string }[]>(page, "/memberships");
  expect(mine.body.find((m) => m.id === member.membershipId)!.verification_detail).toBe("extended");
  await admin.context.close();
});
