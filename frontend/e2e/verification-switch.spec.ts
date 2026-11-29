import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";

import { apiJson, apiSend, assertDisposableE2ETarget, readEmail, SWITCH_MARKER } from "./support/app";
import { expect, test } from "./support/fixtures";
import { adminSession, approve, memberAt, run } from "./support/verification";

/**
 * D4c-2 verification switch, end to end. The switch is global, so this spec runs in its own
 * project ("desktop-global-state") that starts only after every other desktop test has finished:
 * pausing must never fail an unrelated test that verifies at the same moment.
 *
 * State safety (D4c-4): it refuses any target but a local *_e2e database; it records the switch
 * state it found and restores exactly that in `finally`; if verification was already paused it
 * skips rather than turning it on; a marker file lets e2e/global-setup.ts restore the state if
 * the run is killed before `finally` runs.
 */

test("5 · while an administrator pauses verification, members can't start or confirm, and nothing verified changes", async ({
  page,
  browser,
  guard,
}) => {
  const id = run();
  const domain = `ks-${id}.example.net`;
  const college = `Fictional Bay College ${id}`;
  const member = await memberAt(page, "d4c-five", "Casey Fennick", college);
  assertDisposableE2ETarget();
  const admin = await adminSession(browser, "d4c-adm5");
  const initial = (await apiJson<{ paused: boolean }>(admin.page, "/admin/verification-switch")).body;
  if (initial.paused) {
    await admin.context.close();
    test.skip(true, "Verification is already paused in the E2E database; this test won't turn it on.");
    return;
  }
  await approve(admin.page, domain, member.universityId);
  mkdirSync(path.dirname(SWITCH_MARKER), { recursive: true });
  writeFileSync(SWITCH_MARKER, JSON.stringify({ paused: initial.paused }));

  try {
    // Pause through the Moderation screen.
    guard.allow(/\/api\/v1\/verifications\/confirm$/); // the 409 verification_paused, on purpose
    await admin.page.goto("/admin/domains");
    const switchCard = admin.page
      .locator('[data-slot="card"]')
      .filter({ hasText: "School-email verification" });
    await expect(switchCard.getByText("On", { exact: true })).toBeVisible();
    // A code is sent before the pause...
    const started = await apiSend<{ verification_id: string }>(
      page,
      "POST",
      `/memberships/${member.membershipId}/verify-email`,
      {
        email: `casey.${id}@${domain}`,
      },
    );
    expect(started.status).toBe(201);
    const [, code] = await readEmail(
      `casey.${id}@${domain}`,
      /Your verification code: (\d{6})/,
    );
    await switchCard
      .getByRole("button", { name: "Pause verification" })
      .click();
    const dialog = admin.page.getByRole("alertdialog", {
      name: "Pause school-email verification?",
    });
    await dialog.getByLabel("Reason").fill("Fictional incident drill");
    await dialog.getByRole("button", { name: "Pause", exact: true }).click();
    await expect(switchCard.getByText("Paused", { exact: true })).toBeVisible();

    // ...and can't be confirmed while paused; the dialog says so before an address is typed.
    const refused = await apiSend<{ error: { code: string } }>(
      page,
      "POST",
      "/verifications/confirm",
      {
        verification_id: started.body!.verification_id,
        code,
      },
    );
    expect(refused.status).toBe(409);
    expect(refused.body!.error.code).toBe("verification_paused");
    await page.goto("/settings/affiliations");
    await page
      .locator('[data-slot="card"]')
      .filter({ hasText: college })
      .getByRole("button", { name: "Verify school email" })
      .click();
    await expect(
      page
        .getByRole("dialog")
        .getByText(/Verifying school emails is paused for now/),
    ).toBeVisible();
    await page.keyboard.press("Escape");

    // Resume: the pending code works again.
    await switchCard
      .getByRole("button", { name: "Resume verification" })
      .click();
    const resume = admin.page.getByRole("alertdialog", {
      name: "Resume school-email verification?",
    });
    await resume.getByLabel("Reason").fill("Fictional drill over");
    await resume.getByRole("button", { name: "Resume", exact: true }).click();
    await expect(switchCard.getByText("On", { exact: true })).toBeVisible();
    const confirmed = await apiSend<{ verification_status: string }>(
      page,
      "POST",
      "/verifications/confirm",
      {
        verification_id: started.body!.verification_id,
        code,
      },
    );
    expect(confirmed.status).toBe(200);
    expect(confirmed.body!.verification_status).toBe("verified");
  } finally {
    // Restore exactly the state found before the test, even if it failed.
    const state = await apiJson<{ paused: boolean }>(admin.page, "/admin/verification-switch");
    if (state.body.paused !== initial.paused) {
      const restored = await apiSend(admin.page, "POST", "/admin/verification-switch", {
        paused: initial.paused,
        reason: "E2E cleanup: restored the state found before the switch test",
      });
      expect(restored.status).toBe(200);
    }
    rmSync(SWITCH_MARKER, { force: true });
    await admin.context.close();
  }
});
