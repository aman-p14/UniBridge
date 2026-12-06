import { apiJson, grantRole, register, staffList, uniqueEmail, verifyEmail } from "./support/app";
import { expect, test } from "./support/fixtures";

// Every E2E run has one standing administrator that no test changes (e2e/start-api.sh). Tests
// make their own staff accounts and may demote them again whatever other tests hold at that moment:
// the last-admin rule stays enforced (backend tests/test_create_admin.py), but it can't be reached
// by a test's own account. Before, a test demoting its admin when no other test held admin was
// refused ("That's the last admin"), depending on which tests happened to run alongside it.
test.describe.configure({ mode: "parallel" });

for (const n of [1, 2]) {
  test(`a test's own admin can be granted and revoked whatever runs alongside it (${n})`, async ({ page }) => {
    const email = uniqueEmail(`staff-iso-${n}`);
    await register(page, { name: `Robin Staffer ${n}`, email });
    await verifyEmail(page, email);
    await page.waitForURL(/\/onboarding$/);

    grantRole(email, "admin");
    expect((await apiJson<{ role: string }>(page, "/auth/me")).body.role).toBe("admin");
    grantRole(email, "user"); // threw "That's the last admin" when no other test held admin
    expect((await apiJson<{ role: string }>(page, "/auth/me")).body.role).toBe("user");

    const staff = staffList();
    expect(staff.filter((line) => line.endsWith(`Robin Staffer ${n}`))).toEqual([]);
    expect(staff.filter((line) => /^admin\s/.test(line) && line.endsWith("Standing Keeper"))).toHaveLength(1);
  });
}
