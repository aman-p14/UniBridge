import type { Browser, Page } from "@playwright/test";

import {
  apiJson,
  apiSend,
  createMember,
  grantRole,
  PASSWORD,
  readEmail,
} from "./app";
import { expect } from "./fixtures";

/** Helpers for the D4c member verification specs. Fictional data only. */

export const run = () =>
  `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

export async function memberAt(
  page: Page,
  tag: string,
  name: string,
  college: string,
  relationship: "enrolled" | "applied" | "alumni" = "enrolled",
) {
  const member = await createMember(page, { tag, name });
  const created = await apiSend<{ id: string }>(
    page,
    "POST",
    "/universities/suggestions",
    {
      name: college,
      city: "Fictionville",
      state: "TX",
      country: "US",
    },
  );
  expect(created.status).toBe(201);
  const membership = await apiSend<{ id: string }>(
    page,
    "POST",
    "/memberships",
    {
      university_id: created.body!.id,
      relationship,
    },
  );
  expect(membership.status).toBe(201);
  return {
    ...member,
    universityId: created.body!.id,
    membershipId: membership.body!.id,
  };
}

/** An administrator session that has completed step-up, for setting up domains through the API. */
export async function adminSession(browser: Browser, tag: string) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const admin = await createMember(page, { tag, name: "Jordan Hale" });
  grantRole(admin.email, "admin");
  expect(
    (await apiSend(page, "POST", "/auth/reauth", { password: PASSWORD }))
      .status,
  ).toBe(204);
  return { context, page };
}

export async function approve(
  admin: Page,
  domain: string,
  universityId: string,
  { group }: { group?: string } = {},
): Promise<string> {
  const created = await apiSend<{ id: string }>(
    admin,
    "POST",
    "/admin/email-domains",
    { domain },
  );
  let id = created.body?.id;
  if (created.status === 409 || !id) {
    const found = await apiJson<{ items: { id: string; domain: string }[] }>(
      admin,
      `/admin/email-domains?q=${domain}`,
    );
    id = found.body.items.find((item) => item.domain === domain)!.id;
  }
  const status = (
    await apiJson<{ status: string }>(admin, `/admin/email-domains/${id}`)
  ).body.status;
  if (status === "discovered")
    expect(
      (await apiSend(admin, "POST", `/admin/email-domains/${id}/review`))
        .status,
    ).toBe(200);
  const subject = group ? { group_id: group } : { university_id: universityId };
  expect(
    (
      await apiSend(admin, "POST", `/admin/email-domains/${id}/evidence`, {
        kind: "student_it_documentation",
        reference: `https://it.${domain}/student-email`,
        captured_at: new Date().toISOString(),
        ...subject,
      })
    ).status,
  ).toBe(201);
  await apiSend(admin, "POST", `/admin/email-domains/${id}/links`, {
    university_id: universityId,
    scope: group ? "shared" : "institution",
    group_id: group,
  });
  expect(
    (await apiSend(admin, "POST", `/admin/email-domains/${id}/approve`)).status,
  ).toBe(200);
  expect(
    (
      await apiSend(
        admin,
        "POST",
        `/admin/email-domains/${id}/links/${universityId}/approve`,
      )
    ).status,
  ).toBe(200);
  return id!;
}

export async function verifyInUi(page: Page, college: string, address: string) {
  await page.goto("/settings/affiliations");
  const card = page.locator('[data-slot="card"]').filter({ hasText: college });
  await card
    .getByRole("button", { name: /Verify school email|Verify again/ })
    .click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("School email").fill(address);
  await dialog.getByRole("button", { name: /Send code/ }).click();
  const [, code] = await readEmail(address, /Your verification code: (\d{6})/);
  await dialog.getByLabel("Verification code").fill(code!);
  await dialog.getByRole("button", { name: "Verify", exact: true }).click();
  await expect(dialog).toBeHidden();
  return card;
}
