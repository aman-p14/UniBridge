import { apiJson, apiSend, createMember, grantStaff, UT_DALLAS } from "./support/app";
import { expect, test } from "./support/fixtures";

/**
 * A course a student submits stays hidden (only its submitter sees it, labelled pending) until a
 * moderator approves it in Admin → Courses; then everyone sees it, still labelled member-submitted.
 * Fictional accounts and a fictional course number.
 */
test("a submitted course waits for a moderator, then appears for everyone", async ({ browser }) => {
  const studentContext = await browser.newContext();
  const student = await studentContext.newPage();
  await createMember(student, { tag: "course-sub", name: "Riley Okafor", goal: /Already attending university/, universities: [UT_DALLAS] });
  const membership = (await apiJson<{ id: string; university: { id: string } }[]>(student, "/memberships")).body[0]!;
  await apiSend(student, "PATCH", `/memberships/${membership.id}`, { relationship: "enrolled" });
  const number = String(9000 + Math.floor(Math.random() * 999));
  const submitted = await apiSend<{ id: string; pending_review: boolean }>(student, "POST", "/courses", {
    university_id: membership.university.id,
    subject: "ZZE",
    number,
    title: "Fictional Course for Moderation",
  });
  expect(submitted.status).toBe(201);
  expect(submitted.body?.pending_review).toBe(true);

  const otherContext = await browser.newContext();
  const other = await otherContext.newPage();
  await createMember(other, { tag: "course-other", name: "Sam Patel" });
  const visible = async () =>
    (await apiJson<{ items: { course: { code: string } }[] }>(other, `/universities/${membership.university.id}/courses?q=ZZE&limit=50`)).body.items.map(
      (c) => c.course.code,
    );
  expect(await visible()).not.toContain(`ZZE ${number}`);

  const modContext = await browser.newContext();
  const moderator = await modContext.newPage();
  const mod = await createMember(moderator, { tag: "course-mod", name: "Casey Morgan" });
  await grantStaff(moderator, mod.email, "moderator");
  await moderator.goto("/admin/courses");
  await expect(moderator.getByRole("heading", { name: "Submitted courses" })).toBeVisible();
  await moderator.getByRole("button", { name: new RegExp(`Approve ZZE ${number} at The University of Texas at Dallas`) }).click();
  await expect(moderator.getByRole("button", { name: new RegExp(`Approve ZZE ${number}`) })).toHaveCount(0);
  await expect.poll(visible).toContain(`ZZE ${number}`);
  await Promise.all([studentContext.close(), otherContext.close(), modContext.close()]);
});
