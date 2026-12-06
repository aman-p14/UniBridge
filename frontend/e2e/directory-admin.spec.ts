import { execFileSync } from "node:child_process";
import path from "node:path";

import type { Browser } from "@playwright/test";

import { ageStaffStepUp, apiJson, assertDisposableE2ETarget, createMember, grantStaff } from "./support/app";
import { expect, test } from "./support/fixtures";

/**
 * D5: an administrator previews, applies, reviews, holds and publishes an IPEDS-format release
 * through the staff service, with passkey step-up. The release is **fictional**: the backend's
 * HD2023 test fixture with every identifying value replaced (UNITIDs, names, cities, websites,
 * OPEIDs, organizations), so no real institution enters the E2E database.
 */

const BACKEND_DIR = path.join(__dirname, "..", "..", "backend");
const RELEASE = "HD2023 (final)";

/** The fixture rewritten as a fictional HD2023 file (required columns only). */
function fictionalRelease(id: string, base: number): Buffer {
  const script = `
import csv, io, sys
from app.services import ipeds
fixture, tag, base = sys.argv[1], sys.argv[2], int(sys.argv[3])
rows = list(csv.DictReader(open(fixture, encoding="utf-8")))
ids = {r["UNITID"]: str(base + i) for i, r in enumerate(rows)}
codes = {}
out = io.StringIO()
w = csv.DictWriter(out, fieldnames=list(ipeds.REQUIRED_COLUMNS), extrasaction="ignore")
w.writeheader()
for i, r in enumerate(rows):
    r = dict(r)
    r["UNITID"] = ids[r["UNITID"]]
    r["INSTNM"] = f"E2E Directory Institute {tag} {i:02d}"
    r["IALIAS"] = ""
    r["CITY"] = "Fictionville"
    r["WEBADDR"] = f"www.e2e-{tag}-{i:02d}.example.edu/"
    r["OPEID"] = "-2"
    r["NEWID"] = ids.get(r["NEWID"], "-2")
    if r["F1SYSCOD"] not in ("", "-1", "-2"):
        code = codes.setdefault(r["F1SYSCOD"], str(base + 500 + len(codes)))
        kind = "Community College District" if "district" in r["F1SYSNAM"].lower() else "System"
        r["F1SYSNAM"] = f"E2E Fictional {kind} {tag} {code}"
        r["F1SYSCOD"] = code
    w.writerow(r)
sys.stdout.write(out.getvalue())
`;
  const fixture = path.join(BACKEND_DIR, "tests", "fixtures", "ipeds", "hd2023.csv");
  return execFileSync(path.join(BACKEND_DIR, ".venv", "bin", "python"), ["-c", script, fixture, id, String(base)], {
    cwd: BACKEND_DIR,
    env: { ...process.env, ENVIRONMENT: "test" },
  });
}

async function administrator(browser: Browser) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const member = await createMember(page, { tag: "directory-adm", name: "Rowan Keld" });
  await grantStaff(page, member.email, "admin");
  return { context, page, ...member };
}

test("an administrator previews, applies, holds and publishes a fictional release with passkey step-up", async ({ browser, guard }) => {
  assertDisposableE2ETarget();
  const id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  const base = 100_000 + Math.floor(Math.random() * 7_990) * 100; // 6-digit, unused by IPEDS here
  const file = { name: "hd2023.csv", mimeType: "text/csv", buffer: fictionalRelease(id, base) };
  const admin = await administrator(browser);
  const ad = admin.page;

  // Preview: nothing changes in the directory.
  await ad.goto("/admin");
  await ad.getByRole("navigation", { name: "Moderation" }).getByRole("link", { name: "Directory" }).click();
  await ad.getByLabel("Release").fill("HD2023");
  await ad.getByLabel("File").setInputFiles(file);
  await ad.getByRole("button", { name: "Preview" }).click();
  await expect(ad.getByRole("heading", { name: "What this import would do" })).toBeVisible();
  await expect(ad.getByRole("heading", { name: RELEASE, level: 2 })).toBeVisible();
  const inScope = ad.locator("dt", { hasText: "In scope" }).locator("..").locator("dd");
  await expect(inScope).toHaveText("17");
  await expect(ad.getByText(/Possible districts/)).toBeVisible();
  const before = await apiJson<{ total: number }>(ad, `/universities?q=${encodeURIComponent(`E2E Directory Institute ${id}`)}`);
  expect(before.body.total).toBe(0);

  const previewUrl = ad.url();

  // Apply: the same file and the release name; the stale passkey check is asked for again.
  guard.allow(/\/api\/v1\/admin\/directory\/imports\/[^/]+\/apply/); // the 403 reauth_required that opens the dialog
  ageStaffStepUp(admin.email);
  const applyCard = ad.locator("form").filter({ has: ad.getByRole("button", { name: "Apply" }) });
  await applyCard.getByLabel("File").setInputFiles(file);
  const apply = applyCard.getByRole("button", { name: "Apply" });
  await applyCard.getByLabel(/to confirm/).fill("HD2023");
  await expect(apply).toBeDisabled();
  await applyCard.getByLabel(/to confirm/).fill(RELEASE);
  await apply.click();
  const stepUp = ad.getByRole("dialog", { name: "Confirm it's you" });
  await stepUp.getByRole("button", { name: "Use passkey" }).click();
  await expect(ad.getByText("Import applied. Nothing is published yet.")).toBeVisible();
  await expect(ad).not.toHaveURL(previewUrl);
  await expect(ad.getByRole("heading", { name: RELEASE, level: 2 }).locator("..")).toContainText("Applied");

  // Review the sample: one decision per institution, recorded in the administrator's name. One
  // has unresolved evidence and is held; validation waits for every decision.
  const held = `E2E Directory Institute ${id} 07`;
  const validate = ad.locator("form").filter({ has: ad.getByRole("button", { name: "Validate" }) });
  await validate.getByLabel(/to confirm/).fill(RELEASE);
  await validate.getByRole("button", { name: "Validate" }).click();
  await expect(ad.getByText(/sampled institutions have no reviewer decision yet/)).toBeVisible();
  await ad.getByRole("button", { name: `Hold ${held}` }).click();
  const holdDialog = ad.getByRole("alertdialog", { name: `Hold ${held}` });
  await holdDialog.getByLabel("Reason").fill("E2E: website disagrees with the second reference");
  await holdDialog.getByRole("button", { name: "Hold" }).click();
  await expect(holdDialog).toBeHidden();
  // Everything else is accepted (accepting the held one is refused until its hold is released).
  const accept = ad
    .getByRole("button", { name: new RegExp(`^Accept E2E Directory Institute ${id} (?!07$)\\d{2}$`) })
    .and(ad.locator(":enabled"));
  // One decision at a time, each confirmed by the review's own count (not by a button that is
  // disabled only while the request is in flight).
  for (let decided = 2; decided <= 17; decided += 1) {
    await accept.first().click();
    await expect(ad.getByText(new RegExp(`(?<!\\d)${decided} of 17 decided`))).toBeVisible();
  }
  await expect(accept).toHaveCount(0);
  await expect(ad.getByText(/17 of 17 decided · 16 accepted · 1 on hold/)).toBeVisible();
  await validate.getByLabel(/to confirm/).fill(RELEASE);
  await validate.getByRole("button", { name: "Validate" }).click();
  await expect(ad.getByText("Validated 17 institutions.")).toBeVisible();

  const publish = ad.locator("form").filter({ has: ad.getByRole("button", { name: /^Publish \d+ institutions?$/ }) });
  await expect(publish.getByRole("button", { name: "Publish 16 institutions" })).toBeVisible();
  await publish.getByLabel(/to confirm/).fill(RELEASE);
  await publish.getByRole("button", { name: "Publish 16 institutions" }).click();
  await expect(ad.getByText("Published 16 institutions.")).toBeVisible();

  // The public directory shows the published ones, never the held one.
  const listed = await apiJson<{ total: number; items: { name: string }[] }>(
    ad,
    `/universities?limit=50&q=${encodeURIComponent(`E2E Directory Institute ${id}`)}`,
  );
  expect(listed.body.items.map((u) => u.name)).not.toContain(held);
  expect(listed.body.total).toBe(16);

  // Roll the import back from the interface: everything it added is withdrawn again (nothing
  // fictional stays in the shared E2E directory).
  const rollback = ad.locator("form").filter({ has: ad.getByRole("button", { name: "Roll back" }) });
  await rollback.getByLabel(/to confirm/).fill(RELEASE);
  await rollback.getByRole("button", { name: "Roll back" }).click();
  await expect(ad.getByText("Import rolled back.")).toBeVisible({ timeout: 30_000 });
  const after = await apiJson<{ total: number }>(ad, `/universities?q=${encodeURIComponent(`E2E Directory Institute ${id}`)}`);
  expect(after.body.total).toBe(0);
  await admin.context.close();
});
