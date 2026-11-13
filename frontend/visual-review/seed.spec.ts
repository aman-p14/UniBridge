// Seeds the visual-review database with realistic, fictional content for design screenshots.
// Run with `npm run visual:seed` against a fresh `unibridge_visual_review` database (see
// playwright.visual.config.ts). It refuses any other database and refuses to seed twice.
import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

import { expect, test, type Browser, type Page } from "@playwright/test";

import { apiJson, apiSend, completeOnboarding, PASSWORD, readEmail, register, verifyEmail } from "../e2e/support/app";

const DATABASE_URL = process.env.VISUAL_REVIEW_DATABASE_URL ?? "";
const DATASET = path.resolve(__dirname, "..", "..", "review", "visual-review", "dataset.json");
const BACKEND = path.resolve(__dirname, "..", "..", "backend");
const DOMAIN = "visual-review.example";

const UT_DALLAS = { search: "dallas", name: /The University of Texas at Dallas/ };
const UT_ARLINGTON = { search: "arlington", name: /The University of Texas at Arlington/ };

type Member = { key: string; name: string; email: string; id: string; page: Page };

/** Python against the visual-review database only (the guard is repeated in Python). */
function sql(statement: string): string {
  return execFileSync(
    path.join(BACKEND, ".venv", "bin", "python"),
    [
      "-c",
      `
import asyncio, os, sys
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
url = make_url(os.environ["DATABASE_URL"])
if url.database != "unibridge_visual_review":
    sys.exit("refusing: not the visual-review database")
async def main():
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        result = await conn.execute(text(sys.argv[1]))
        print(result.rowcount)
    await engine.dispose()
asyncio.run(main())
`,
      statement,
    ],
    { cwd: BACKEND, env: { ...process.env, DATABASE_URL }, encoding: "utf8" },
  ).trim();
}

async function member(
  browser: Browser,
  key: string,
  name: string,
  goal: RegExp,
  universities: { search: string; name: RegExp; major?: { search: string; name: RegExp } }[],
  interests: string[],
): Promise<Member> {
  const page = await (await browser.newContext()).newPage();
  const email = `visual.${key}@${DOMAIN}`;
  await register(page, { name, email });
  await verifyEmail(page, email);
  await page.waitForURL(/\/onboarding$/);
  await completeOnboarding(page, { goal, universities, interests });
  await page.waitForURL(/\/dashboard$/);
  const id = (await apiJson<{ id: string }>(page, "/auth/me")).body.id;
  return { key, name, email, id, page };
}

async function profile(m: Member, fields: Record<string, unknown>) {
  const r = await apiSend(m.page, "PATCH", "/profiles/me", fields);
  expect(r.status, `profile for ${m.name}`).toBeLessThan(300);
}

async function courses(m: Member, universityId: string, entries: [string, "completed" | "current" | "planned"][]) {
  const list = await apiJson<{ items: { course: { id: string; code: string } }[] }>(m.page, `/universities/${universityId}/courses?limit=50`);
  const byCode = new Map(list.body.items.map((x) => [x.course.code, x.course.id]));
  const body = { courses: entries.map(([code, status]) => ({ course_id: byCode.get(code)!, status })) };
  const csrf = (await m.page.context().cookies()).find((c) => c.name === "ub_csrf")?.value ?? "";
  const response = await m.page.request.fetch(`/api/v1/profiles/me/courses`, {
    method: "PUT",
    data: body,
    headers: { "X-CSRF-Token": csrf, Origin: `http://localhost:${process.env.E2E_WEB_PORT}` },
  });
  expect(response.status(), `courses for ${m.name}`).toBeLessThan(300);
}

/** University email verification through the real flow (code read from the dev outbox). */
async function verifyUniversityEmail(m: Member, local: string) {
  const page = m.page;
  await page.goto("/settings/affiliations");
  await page.getByRole("button", { name: "Verify university email" }).first().click();
  const address = `${local}@utdallas.edu`;
  await page.getByLabel("University email").fill(address);
  await page.getByRole("button", { name: "Send code" }).click();
  const [, code] = await readEmail(address, /Your verification code: (\d{6})/);
  await page.getByLabel("Verification code").fill(code!);
  await page.getByRole("button", { name: "Verify", exact: true }).click();
  await expect(page.getByText(/^Verified utdallas\.edu email/).first()).toBeVisible();
}

async function ask(m: Member, universityId: string, category: string, title: string, body: string) {
  const r = await apiSend<{ id: string }>(m.page, "POST", "/questions", { university_id: universityId, category, title, body });
  expect(r.status, title).toBe(201);
  return r.body!.id;
}

async function answer(m: Member, questionId: string, body: string) {
  const r = await apiSend<{ id: string }>(m.page, "POST", `/questions/${questionId}/answers`, { body });
  expect(r.status).toBe(201);
  return r.body!.id;
}

test("seed the visual-review dataset", async ({ browser }) => {
  expect(DATABASE_URL, "VISUAL_REVIEW_DATABASE_URL").toMatch(/\/unibridge_visual_review$/);
  expect(fs.existsSync(DATASET), `${DATASET} exists: the dataset is already seeded`).toBe(false);

  const uni = async (page: Page, slug: string) => (await apiJson<{ id: string }>(page, `/universities/${slug}`)).body.id;

  // Members (fictional). Avery is the reviewer's point of view: a community-college transfer.
  const avery = await member(browser, "avery", "Avery Morales", /Exploring universities/, [UT_DALLAS, UT_ARLINGTON], ["Software Engineering", "Hackathons", "Internships"]);
  const jordan = await member(browser, "jordan", "Jordan Lee", /Already attending university/, [{ ...UT_DALLAS, major: { search: "computer sci", name: /Computer Science/ } }], ["Artificial Intelligence", "Hackathons", "Competitive Programming", "Software Engineering"]);
  const priya = await member(browser, "priya", "Priya Nair", /Already attending university/, [{ ...UT_DALLAS, major: { search: "software", name: /Software Engineering/ } }], ["Web Development", "Product Design", "Internships"]);
  const marcus = await member(browser, "marcus", "Marcus Johnson", /Alumni \/ interested in mentoring/, [{ ...UT_ARLINGTON, major: { search: "mechanical", name: /Mechanical Engineering/ } }], ["Robotics", "Internships", "Graduate School"]);
  const ethan = await member(browser, "ethan", "Ethan Kim", /Preparing to enroll/, [{ ...UT_DALLAS, major: { search: "data sci", name: /Data Science/ } }], ["Data Science", "Machine Learning", "Music"]);

  const utd = await uni(avery.page, "ut-dallas");
  const uta = await uni(avery.page, "ut-arlington");
  const rice = await uni(avery.page, "rice");

  await profile(avery, {
    headline: "Transferring into CS from Collin College",
    bio: "Finishing my associate degree at Collin College and comparing CS programs in North Texas. Most curious about workload, co-ops and how transfer credit carries over.",
    academic_year: "sophomore",
    connection_goals: ["receive_mentorship", "meet_classmates"],
    mentorship: "seeking",
  });
  await profile(jordan, {
    headline: "CS junior · TA for CS 1337",
    bio: "Third-year Computer Science student. I TA the intro programming course and help run the weekend hackathon club, so I'm happy to talk about first-year workload and getting started with projects.",
    academic_year: "junior",
    available_to_help: true,
    availability_note: "Weekday evenings",
    connection_goals: ["advise_prospective", "study_partners", "project_teammates"],
    mentorship: "offering",
    clubs: ["Hackathon Club", "Women Who Compute (ally)"],
    career_goals: "Backend engineering or ML infrastructure after graduation.",
  });
  await profile(priya, {
    headline: "Software Engineering senior, interning in product design",
    bio: "Transferred from Richland College in my second year, so I know the credit-transfer maze well. I like talking about internships and building a portfolio.",
    academic_year: "senior",
    available_to_help: true,
    connection_goals: ["advise_prospective", "offer_mentorship"],
    mentorship: "offering",
  });
  await profile(marcus, {
    headline: "UTA Mechanical Engineering alum, now in aerospace manufacturing",
    bio: "Did two co-op rotations while at UT Arlington. Glad to answer questions about co-ops and the engineering workload.",
    connection_goals: ["advise_prospective", "offer_mentorship"],
    mentorship: "offering",
  });
  await profile(ethan, {
    headline: "Admitted for fall · Data Science",
    bio: "Starting at UT Dallas in the fall. Looking for classmates in Data Science and anyone who has tips on housing.",
    academic_year: "freshman",
    connection_goals: ["meet_classmates", "study_partners"],
  });
  await courses(jordan, utd, [["CS 1337", "completed"], ["CS 2336", "completed"], ["CS 3345", "completed"], ["CS 4375", "current"]]);
  await courses(priya, utd, [["CS 1337", "completed"], ["CS 3354", "completed"], ["CS 4347", "current"]]);

  // Real verification flow for the two current students; the others stay self-reported.
  await verifyUniversityEmail(jordan, "jordan.lee");
  await verifyUniversityEmail(priya, "priya.nair");

  // Questions and answers.
  const workload = await ask(avery, utd, "academics", "How heavy is the first-year Computer Science workload at UT Dallas?", "I'm deciding between UT Dallas and UT Arlington for CS. How many hours a week did CS 1337 and the intro math courses take outside class?");
  const accepted = await answer(jordan, workload, "Plan on 10 to 12 hours a week for CS 1337 once the projects start. The tutoring lab is open until 9 PM most weekdays, and going early in the week, before everyone else does, helped me a lot.");
  await answer(priya, workload, "Calculus took me more time than programming in my first semester. If you've had calculus before, the jump is manageable; if not, budget extra time for it.");
  expect((await apiSend(avery.page, "POST", `/answers/${accepted}/accept`)).status).toBeLessThan(300);
  await apiSend(ethan.page, "POST", `/answers/${accepted}/vote`);

  const housing = await ask(ethan, utd, "housing", "Is it realistic to live on campus all four years?", "I'm admitted for fall and trying to plan housing. Do upperclassmen usually stay on campus, or move to apartments nearby?");
  await answer(jordan, housing, "Most people I know moved to apartments within walking distance after second year. On-campus housing for upperclassmen exists but fills quickly, so apply as soon as the window opens.");

  const coop = await ask(avery, uta, "internships", "What is the engineering co-op program like at UT Arlington?", "Do co-ops delay graduation, and how early should I start looking?");
  await answer(marcus, coop, "I did two rotations and graduated one semester later than planned, which was worth it. Start going to the engineering career fair in your first year, even just to talk to companies.");

  await ask(ethan, rice, "campus_life", "How do residential colleges at Rice work for transfer students?", "Are transfer students assigned to a college the same way as first-years, and is it easy to get involved later?");
  await ask(priya, utd, "careers", "Which student organizations helped you most with internships?", "Looking for advice to pass on to new transfer students: which orgs actually led to interviews?");
  await ask(avery, utd, "transfer", "Does UT Dallas accept transfer credit for Calculus I taken at a community college?", "I took Calculus I at Collin College. Did it count toward the CS degree for you, or did you have to retake it?");

  // Connections and one conversation (Avery and Jordan), plus a pending request to Avery.
  const request = await apiSend<{ id: string }>(avery.page, "POST", "/connections/requests", {
    recipient_id: jordan.id,
    reason: "ask_question",
    message: "Hi Jordan! I'm transferring into CS from Collin College and saw you TA CS 1337. Could I ask a few questions about the first year?",
    university_id: utd,
  });
  expect(request.status).toBe(201);
  expect((await apiSend(jordan.page, "PATCH", `/connections/requests/${request.body!.id}`, { action: "accept" })).status).toBe(200);
  const conversation = (await apiSend<{ id: string }>(avery.page, "POST", "/conversations", { user_id: jordan.id })).body!.id;
  for (const [who, body] of [
    [avery, "Thanks for accepting! I'm visiting campus next month. Anything I should make sure to see?"],
    [jordan, "Sit in on a CS 1337 lecture if you can, and stop by the tutoring lab. That's where first-years spend a lot of time."],
    [avery, "That helps a lot. Is the meal plan required for transfer students living off campus?"],
  ] as const) {
    expect((await apiSend(who.page, "POST", `/conversations/${conversation}/messages`, { body, client_message_id: randomUUID() })).status).toBe(201);
  }
  const incoming = await apiSend(priya.page, "POST", "/connections/requests", {
    recipient_id: avery.id,
    reason: "mentorship",
    message: "Saw you're transferring into CS. I went through the same process from Richland College and I'm happy to share what helped.",
    university_id: utd,
  });
  expect(incoming.status).toBe(201);

  // Every visual-review member is flagged as a demo account, so the UI labels them "Demo".
  expect(Number(sql(`UPDATE users SET is_demo = true WHERE email LIKE '%@${DOMAIN}'`))).toBe(5);

  const members = Object.fromEntries([avery, jordan, priya, marcus, ethan].map((m) => [m.key, { name: m.name, email: m.email, id: m.id }]));
  fs.mkdirSync(path.dirname(DATASET), { recursive: true });
  fs.writeFileSync(
    DATASET,
    JSON.stringify({ database: "unibridge_visual_review", password: PASSWORD, members, questions: { workload, housing, coop }, conversation }, null, 1),
  );
});
