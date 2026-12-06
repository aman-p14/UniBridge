import { execFileSync } from "node:child_process";
import path from "node:path";

import { expect, type Page } from "@playwright/test";

import { addSoftPasskey } from "./soft-passkey";

/** Servers started by playwright.config.ts (see e2e/start-api.sh and e2e/start-web.sh). */
export const API_URL = `http://localhost:${process.env.E2E_API_PORT ?? 8001}`;
export const WEB_URL = `http://localhost:${process.env.E2E_WEB_PORT ?? 3100}`;
/** Same build, wired to a closed port: every API call fails. */
export const OFFLINE_WEB_URL = `http://localhost:${Number(process.env.E2E_WEB_PORT ?? 3100) + 1}`;

/** Seeded by `python -m app.scripts.seed --demo` (self-reported memberships, labelled "Demo account"). */
export const DEMO_PASSWORD = "demo-password-123";
export const DEMO = {
  maya: "demo.maya@example.com", // UT Dallas, Computer Science
  jordan: "demo.jordan@example.com", // UT Dallas, Software Engineering
  priya: "demo.priya@example.com", // UT Arlington, Computer Science
  sam: "demo.sam@example.com", // UT Arlington alumni
};
export const PASSWORD = "e2e-correct-horse-42";

export function uniqueEmail(tag: string): string {
  return `e2e.${tag}.${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}@example.com`;
}

/** Newest email to `to` matching `pattern`, read from the API's development outbox. */
export async function readEmail(to: string, pattern: RegExp): Promise<RegExpMatchArray> {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    const response = await fetch(`${API_URL}/api/v1/dev/outbox?to=${encodeURIComponent(to)}&limit=20`);
    expect(response.ok, "dev outbox reachable (ENABLE_DEV_ENDPOINTS)").toBe(true);
    for (const row of (await response.json()) as { body_text: string | null }[]) {
      const match = row.body_text?.match(pattern);
      if (match) return match;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`no email to ${to} matching ${pattern}`);
}

export async function emailLink(to: string, path: string): Promise<string> {
  const escaped = `${WEB_URL}${path}`.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return (await readEmail(to, new RegExp(`${escaped}#token=\\S+`)))[0];
}

/** A form field by its (exact, for strings) label, ignoring copies on hidden (preserved) pages. */
export function field(page: Page, label: string | RegExp) {
  return page.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });
}

export async function fillRegistration(page: Page, { name, email, password = PASSWORD }: { name: string; email: string; password?: string }) {
  await field(page, "Name").fill(name);
  await field(page, "Email").fill(email);
  await field(page, "Password").fill(password);
  await page.getByRole("checkbox", { name: /18 or older/ }).check();
  await page.getByRole("checkbox", { name: /terms and community guidelines/ }).check();
}

/** Register on /register (optionally with ?next=) and wait for "Check your inbox". */
export async function register(page: Page, account: { name: string; email: string; password?: string; next?: string }) {
  await page.goto(account.next ? `/register?next=${encodeURIComponent(account.next)}` : "/register");
  await fillRegistration(page, account);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
}

/** Open the emailed confirmation link and confirm (signs in). */
export async function verifyEmail(page: Page, email: string) {
  await page.goto(await emailLink(email, "/verify-email"));
  await page.getByRole("button", { name: "Confirm my email" }).click();
}

export interface OnboardingUniversity {
  search: string;
  name: RegExp;
  major?: { search: string; name: RegExp };
}

/** Walk the 6 onboarding steps (assumes the browser is on /onboarding). */
export async function completeOnboarding(
  page: Page,
  { goal, universities = [], interests = [], discoverable = true }: { goal: RegExp; universities?: OnboardingUniversity[]; interests?: string[]; discoverable?: boolean },
) {
  await expect(page.getByRole("heading", { name: "What brings you to UniBridge?" })).toBeVisible();
  await page.getByRole("button", { name: goal }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Your universities" })).toBeVisible();
  for (const university of universities) {
    await page.getByRole("combobox", { name: /Add a university/ }).click();
    await page.getByPlaceholder("University name, city or state").fill(university.search);
    await page.getByRole("option", { name: university.name }).click();
    if (university.major) {
      const card = page.getByRole("group", { name: university.name });
      const major = card.getByRole("combobox", { name: /major/i });
      await major.click();
      // The unsearched list already holds common majors, so wait for the search itself to answer.
      const { search } = university.major;
      const searched = page.waitForResponse(
        (response) => response.url().includes("/api/v1/majors?") && new URL(response.url()).searchParams.get("q") === search,
      );
      await page.getByPlaceholder("Major or field").fill(search);
      expect((await searched).ok()).toBe(true);
      await page.getByRole("option", { name: university.major.name }).click();
      await expect(major).toHaveText(university.major.name);
    }
  }
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Academic information" })).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Interests and skills" })).toBeVisible();
  for (const interest of interests) await page.getByRole("button", { name: interest, exact: true }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Who do you want to meet?" })).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Privacy and availability" })).toBeVisible();
  const discovery = page.getByRole("switch", { name: "Show me in student search and recommendations" });
  if ((await discovery.isChecked()) !== discoverable) await discovery.click();
  await page.getByRole("button", { name: "Finish and go to my dashboard" }).click();
}

/** Register, confirm the email and finish onboarding in one go; ends signed in. */
export async function createMember(
  page: Page,
  options: { tag: string; name?: string; goal?: RegExp; universities?: OnboardingUniversity[]; interests?: string[]; discoverable?: boolean },
): Promise<{ email: string; name: string }> {
  const email = uniqueEmail(options.tag);
  const name = options.name ?? `E2E ${options.tag}`;
  await register(page, { name, email });
  await verifyEmail(page, email);
  await page.waitForURL(/\/onboarding$/);
  await completeOnboarding(page, {
    goal: options.goal ?? /Exploring universities/,
    universities: options.universities,
    interests: options.interests,
    discoverable: options.discoverable,
  });
  await dashboardLoaded(page);
  return { email, name };
}

/** The dashboard has arrived (its URL alone changes as the navigation starts; see `homePageLoaded`). */
export async function dashboardLoaded(page: Page) {
  await page.waitForURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { level: 1, name: /^Welcome, / })).toBeVisible();
}

export async function signIn(page: Page, email: string, password = PASSWORD, next?: string) {
  await page.goto(next ? `/login?next=${encodeURIComponent(next)}` : "/login");
  await field(page, "Email").fill(email);
  await field(page, "Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

export async function signOut(page: Page) {
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(`${WEB_URL}/`);
  await homePageLoaded(page);
}

/**
 * The home page has finished arriving. The address bar changes as a navigation starts, and the page
 * streams its sections in after its heading, so neither the URL nor the heading means it is done:
 * leaving earlier cuts the stream off (WebKit then logs the cancelled load as an error). Pages kept
 * mounted but hidden by the router don't count.
 */
export async function homePageLoaded(page: Page) {
  await expect(page.getByRole("heading", { level: 1, name: /Discover Your University/ })).toBeVisible();
  await expect(page.locator("main [data-slot='skeleton'], main [aria-busy='true']").filter({ visible: true })).toHaveCount(0);
}

/** GET through the web origin with the page's cookies (reads what the API actually stored). */
export async function apiJson<T = Record<string, unknown>>(page: Page, path: string): Promise<{ status: number; body: T }> {
  const response = await page.request.get(`/api/v1${path}`);
  return { status: response.status(), body: (await response.json()) as T };
}

export const UT_DALLAS: OnboardingUniversity = { search: "dallas", name: /The University of Texas at Dallas/ };
export const UT_ARLINGTON: OnboardingUniversity = { search: "arlington", name: /The University of Texas at Arlington/ };

/** An unsafe API call with the session's CSRF token and the web Origin (as the app sends it). */
export async function apiSend<T = Record<string, unknown>>(
  page: Page,
  method: "POST" | "PATCH" | "DELETE",
  path: string,
  data?: unknown,
): Promise<{ status: number; body: T | null }> {
  // Stage C: staff paths go to the staff service, which checks its own CSRF token.
  const staff = path.startsWith("/admin") || path.startsWith("/staff");
  const cookie = staff ? "ub_staff_csrf" : "ub_csrf";
  const csrf = (await page.context().cookies()).find((c) => c.name === cookie)?.value ?? "";
  const response = await page.request.fetch(`/api/v1${path}`, {
    method,
    data,
    headers: { [staff ? "X-Staff-CSRF-Token" : "X-CSRF-Token"]: csrf, Origin: WEB_URL },
  });
  const text = await response.text();
  return { status: response.status(), body: text ? (JSON.parse(text) as T) : null };
}

const BACKEND_DIR = path.join(__dirname, "..", "..", "..", "backend");
export const E2E_DATABASE_URL =
  process.env.E2E_DATABASE_URL ?? "postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_e2e";

/**
 * Grant a staff role to a disposable test account through the real provisioning path
 * (`python -m app.scripts.create_admin`), against the E2E database only.
 */
export function grantRole(email: string, role: "moderator" | "admin" | "user") {
  if (/\/unibridge$/.test(E2E_DATABASE_URL)) throw new Error("Refusing to change roles in the development database.");
  execFileSync(
    path.join(BACKEND_DIR, ".venv", "bin", "python"),
    ["-m", "app.scripts.create_admin", "--email", email, "--role", role, "--yes"],
    { cwd: BACKEND_DIR, env: { ...process.env, DATABASE_URL: E2E_DATABASE_URL }, stdio: "pipe" },
  );
}

/** Current staff in the E2E database, as `create_admin --list` prints them ("<role> <masked email>  <name>"). */
export function staffList(): string[] {
  if (/\/unibridge$/.test(E2E_DATABASE_URL)) throw new Error("Refusing to read the development database.");
  const out = execFileSync(path.join(BACKEND_DIR, ".venv", "bin", "python"), ["-m", "app.scripts.create_admin", "--list"], {
    cwd: BACKEND_DIR,
    env: { ...process.env, DATABASE_URL: E2E_DATABASE_URL },
    encoding: "utf8",
  });
  return out.split("\n").map((line) => line.trim()).filter(Boolean);
}

/**
 * Record "my school uses this domain" requests through the real service
 * (`app.services.domains.request_domain`), against the E2E database only. Members get an API for
 * this in D4c; until then the staff request queue is exercised with requests made this way.
 */
export function requestDomain(emails: string[], universityId: string, domain: string) {
  if (/\/unibridge$/.test(E2E_DATABASE_URL)) throw new Error("Refusing to write to the development database.");
  const script = `
import asyncio, sys, uuid
from sqlalchemy import select
from app.db.session import get_engine, get_sessionmaker
from app.models.user import User
from app.services.domains import request_domain

async def main():
    university_id, domain, *emails = sys.argv[1:]
    async with get_sessionmaker()() as db:
        for email in emails:
            user = await db.scalar(select(User).where(User.email == email))
            await request_domain(db, user, uuid.UUID(university_id), domain)
        await db.commit()
    await get_engine().dispose()

asyncio.run(main())
`;
  execFileSync(path.join(BACKEND_DIR, ".venv", "bin", "python"), ["-c", script, universityId, domain, ...emails], {
    cwd: BACKEND_DIR,
    env: { ...process.env, DATABASE_URL: E2E_DATABASE_URL },
    stdio: "pipe",
  });
}

/**
 * A fictional district or system group (``institution_groups``), against the E2E database only.
 * Real groups come from the IPEDS import; the E2E database has none, so shared-domain tests make
 * one, recorded as administrator-entered so its name may appear on badges.
 */
export function createGroup(name: string): string {
  if (/\/unibridge$/.test(E2E_DATABASE_URL)) throw new Error("Refusing to write to the development database.");
  const script = `
import asyncio, sys
from app.core.enums import DataSource, InstitutionGroupKind
from app.db.session import get_engine, get_sessionmaker
from app.models.directory import InstitutionGroup

async def main():
    async with get_sessionmaker()() as db:
        group = InstitutionGroup(name=sys.argv[1], kind=InstitutionGroupKind.DISTRICT, data_source=DataSource.ADMIN)
        db.add(group)
        await db.commit()
        print(group.id)
    await get_engine().dispose()

asyncio.run(main())
`;
  return execFileSync(path.join(BACKEND_DIR, ".venv", "bin", "python"), ["-c", script, name], {
    cwd: BACKEND_DIR,
    env: { ...process.env, DATABASE_URL: E2E_DATABASE_URL },
    stdio: ["ignore", "pipe", "pipe"],
  })
    .toString()
    .trim();
}

/**
 * Destructive, platform-wide E2E steps (the verification switch) run only against a disposable,
 * local target: a database whose name ends in "_e2e" on localhost, and a local API and web app.
 * Anything else (a staging or production URL, the development database) is refused.
 */
export function assertDisposableE2ETarget() {
  const env = (process.env.ENVIRONMENT ?? "").toLowerCase();
  if (env === "staging" || env === "production") throw new Error(`Refusing destructive E2E steps with ENVIRONMENT=${env}.`);
  const db = new URL(E2E_DATABASE_URL.replace(/^postgresql\+asyncpg:/, "postgresql:"));
  const local = (host: string) => ["localhost", "127.0.0.1", "::1", "[::1]"].includes(host);
  if (!local(db.hostname) || !/_e2e$/.test(db.pathname.slice(1))) {
    throw new Error(`Refusing destructive E2E steps against ${db.hostname}/${db.pathname.slice(1)}: not a local *_e2e database.`);
  }
  for (const url of [API_URL, WEB_URL]) {
    if (!local(new URL(url).hostname)) throw new Error(`Refusing destructive E2E steps against ${url}.`);
  }
}

/**
 * Set the verification switch directly in the E2E database (an appended history row, as the
 * service writes). Used only to repair state left by an interrupted switch test.
 */
export function setVerificationSwitchDirectly(paused: boolean, reason: string) {
  assertDisposableE2ETarget();
  const script = `
import asyncio, sys
from app.db.session import get_engine, get_sessionmaker
from app.models.verification_controls import VerificationControlEvent

async def main():
    async with get_sessionmaker()() as db:
        db.add(VerificationControlEvent(paused=sys.argv[1] == "1", reason=sys.argv[2]))
        await db.commit()
    await get_engine().dispose()

asyncio.run(main())
`;
  execFileSync(path.join(BACKEND_DIR, ".venv", "bin", "python"), ["-c", script, paused ? "1" : "0", reason], {
    cwd: BACKEND_DIR,
    env: { ...process.env, DATABASE_URL: E2E_DATABASE_URL },
    stdio: "pipe",
  });
}

/** Where the switch test records the state to restore if it's interrupted (see global-setup). */
export const SWITCH_MARKER = path.join(__dirname, "..", "..", ".e2e-state", "verification-switch.json");

/**
 * D4d: move a membership's current verification into the past (expired `daysAgo` days ago),
 * against the disposable E2E database only. The database allows rewriting a verification's dates
 * only with the transaction-local test clock in a database its owner marked not deployed (never in
 * staging or production), which is what this sets.
 */
export function backdateVerification(membershipId: string, daysAgo: number) {
  assertDisposableE2ETarget();
  const script = `
import asyncio, sys
from sqlalchemy import text
from app.db.session import get_engine, get_sessionmaker

async def main():
    membership_id, days = sys.argv[1], int(sys.argv[2])
    async with get_sessionmaker()() as db:
        await db.execute(text("SELECT set_config('unibridge.test_clock', 'on', true)"))
        params = {"m": membership_id, "d": days}
        await db.execute(text(
            "UPDATE membership_verifications SET expires_at = now() - make_interval(days => :d), "
            "verified_at = now() - make_interval(days => :d + 365) "
            "WHERE id = (SELECT current_verification_id FROM university_memberships WHERE id = :m)"
        ), params)
        await db.execute(text(
            "UPDATE university_memberships SET verification_expires_at = now() - make_interval(days => :d), "
            "verified_at = now() - make_interval(days => :d + 365) WHERE id = :m"
        ), params)
        await db.commit()
    await get_engine().dispose()

asyncio.run(main())
`;
  execFileSync(path.join(BACKEND_DIR, ".venv", "bin", "python"), ["-c", script, membershipId, String(daysAgo)], {
    cwd: BACKEND_DIR,
    env: { ...process.env, DATABASE_URL: E2E_DATABASE_URL },
    stdio: "pipe",
  });
}

/**
 * Stage C: a one-time passkey enrollment through the real CLI (as the migration identity),
 * against the E2E database only. Returns the token from the printed link.
 */
export function issueStaffEnrollment(email: string): string {
  if (/\/unibridge$/.test(E2E_DATABASE_URL)) throw new Error("Refusing to write to the development database.");
  const out = execFileSync(
    path.join(BACKEND_DIR, ".venv", "bin", "python"),
    ["-m", "app.scripts.staff_access", "enroll", "--email", email],
    { cwd: BACKEND_DIR, env: { ...process.env, DATABASE_URL: E2E_DATABASE_URL, FRONTEND_URL: WEB_URL }, stdio: "pipe" },
  ).toString();
  return out.split("#token=")[1]!.trim();
}

/**
 * Make a signed-in member a staff member the way it happens for real: the role through the
 * provisioning CLI, a passkey through a one-time enrollment link, then a passkey sign-in to the
 * staff tools (the browser's authenticator is the test-only software passkey).
 */
export async function grantStaff(page: Page, email: string, role: "moderator" | "admin") {
  grantRole(email, role);
  await addSoftPasskey(page.context());
  await page.goto(`/staff/enroll#token=${issueStaffEnrollment(email)}`);
  await page.getByRole("button", { name: "Create passkey" }).click();
  await expect(page.getByText("Passkey added")).toBeVisible();
  await page.goto("/admin");
  await page.getByRole("button", { name: "Sign in with passkey" }).click();
  await expect(page.getByRole("button", { name: "Sign in with passkey" })).toHaveCount(0);
}

/** Age a staff member's last passkey check past the five-minute step-up window (E2E only). */
export function ageStaffStepUp(email: string) {
  if (/\/unibridge$/.test(E2E_DATABASE_URL)) throw new Error("Refusing to write to the development database.");
  const script = `
import asyncio, sys
from sqlalchemy import text
from app.db.session import get_engine, get_sessionmaker

async def main(email):
    async with get_sessionmaker()() as db:
        await db.execute(text("SET LOCAL ROLE unibridge_owner"))
        await db.execute(text(
            "UPDATE staff_sessions SET step_up_at = now() - interval '6 minutes' "
            "WHERE user_id = (SELECT id FROM users WHERE email = :e)"), {"e": email})
        await db.commit()
    await get_engine().dispose()

asyncio.run(main(sys.argv[1]))
`;
  execFileSync(path.join(BACKEND_DIR, ".venv", "bin", "python"), ["-c", script, email], {
    cwd: BACKEND_DIR,
    env: { ...process.env, DATABASE_URL: E2E_DATABASE_URL },
    stdio: "pipe",
  });
}
