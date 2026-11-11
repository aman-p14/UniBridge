import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ResendVerificationButton } from "@/components/auth/resend-verification-button";
import { VerifyEmailView } from "@/components/auth/verify-email-view";
import { nextSteps } from "@/components/dashboard/next-steps";
import { OnboardingWizard, toPayload, type Draft, type DraftMembership } from "@/components/onboarding/onboarding-wizard";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useLogout } from "@/hooks/use-me";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { Me, MembershipOut, OwnProfile } from "@/lib/api/types";
import { clearOnboardingDraft, loadOnboardingDraft, saveOnboardingDraft } from "@/lib/onboarding-draft";

const replace = vi.fn();
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace, refresh: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

const KEY = "ub_onboarding_draft";

beforeEach(() => {
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});
afterEach(() => {
  vi.restoreAllMocks();
  replace.mockReset();
  push.mockReset();
});

/** The API's answer for a spent, expired or unknown confirmation token. */
function invalidToken() {
  return Promise.resolve({ error: { error: { code: "invalid_token", message: "Invalid or expired link." } }, response: new Response(null, { status: 400 }) }) as never;
}

function ok<T>(data: T, status = 200) {
  return Promise.resolve({ data, response: new Response(null, { status }) }) as never;
}

function client(me: Partial<Me> | null) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(qk.me, me === null ? null : ({ id: "me", email: "pat@example.com", role: "user", status: "active", email_verified: true, onboarding_completed: false, memberships: [], ...me } as Me));
  return qc;
}

function wrap(me: Partial<Me> | null, node: ReactNode) {
  const qc = client(me);
  return {
    qc,
    ...render(
      <QueryClientProvider client={qc}>
        <TooltipProvider>{node}</TooltipProvider>
      </QueryClientProvider>,
    ),
  };
}

const isAnything = (value: unknown): value is { n: number } => typeof value === "object" && value !== null;

describe("onboarding draft storage", () => {
  it("keeps one member's progress in this tab and gives it back", () => {
    saveOnboardingDraft("u1", 3, { n: 1 });
    expect(loadOnboardingDraft("u1", isAnything, 5)).toEqual({ step: 3, draft: { n: 1 } });
  });

  it("never hands one account's answers to another, and deletes them", () => {
    saveOnboardingDraft("u1", 3, { n: 1 });
    expect(loadOnboardingDraft("u2", isAnything, 5)).toBeNull();
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("drops anything unreadable, out of range or of the wrong shape", () => {
    sessionStorage.setItem(KEY, "{not json");
    expect(loadOnboardingDraft("u1", isAnything, 5)).toBeNull();
    saveOnboardingDraft("u1", 9, { n: 1 });
    expect(loadOnboardingDraft("u1", isAnything, 5)).toBeNull();
    saveOnboardingDraft("u1", 2, "a string");
    expect(loadOnboardingDraft("u1", isAnything, 5)).toBeNull();
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("works quietly without storage", () => {
    vi.spyOn(window, "sessionStorage", "get").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(() => saveOnboardingDraft("u1", 1, { n: 1 })).not.toThrow();
    expect(loadOnboardingDraft("u1", isAnything, 5)).toBeNull();
    expect(() => clearOnboardingDraft()).not.toThrow();
  });

  it("stores only the answers: no email address or token", () => {
    saveOnboardingDraft("u1", 1, { goals: ["exploring"] });
    const raw = sessionStorage.getItem(KEY)!;
    expect(raw).not.toMatch(/@|token|password/i);
  });

  it("is forgotten when the member signs out", async () => {
    saveOnboardingDraft("me", 2, { n: 1 });
    vi.spyOn(api, "POST").mockImplementation(() => ok({ status: "ok" }));
    const qc = client({});
    const { result } = renderHook(() => useLogout(), {
      wrapper: ({ children }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>,
    });
    await act(async () => {
      await result.current.mutateAsync();
    });
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });
});

// --- The wizard -------------------------------------------------------------------------

const profile = {
  onboarding_goals: [],
  memberships: [],
  intended_majors: [],
  academic_year: null,
  courses: [],
  interests: [],
  skills: [],
  connection_goals: [],
  mentorship: "none",
  available_to_help: false,
  is_international: false,
  preferences: {
    discoverable: false,
    profile_visibility: "members",
    accepts_connection_requests: true,
    accepts_prospective_questions: true,
    email_connection_requests: true,
    email_messages: true,
    email_answers: true,
  },
} as unknown as OwnProfile;

function draft(overrides: Partial<Draft> = {}): Draft {
  return {
    goals: ["exploring"],
    memberships: [],
    intended_majors: [],
    academic_year: null,
    courses: [],
    interest_ids: [],
    skills: [],
    connection_goals: [],
    mentorship: "none",
    available_to_help: false,
    discoverable: true,
    profile_visibility: "members",
    accepts_connection_requests: true,
    accepts_prospective_questions: true,
    email_connection_requests: true,
    email_messages: true,
    email_answers: true,
    is_international: false,
    ...overrides,
  } as Draft;
}

function mockProfileApi() {
  return vi.spyOn(api, "GET").mockImplementation(((path: string) => (path === "/api/v1/profiles/me" ? ok(profile) : ok({ items: [], total: 0 }))) as never);
}

describe("onboarding wizard", () => {
  it("comes back at the saved step after a refresh", async () => {
    mockProfileApi();
    saveOnboardingDraft("me", 5, draft());
    wrap({}, <OnboardingWizard />);
    expect(await screen.findByRole("heading", { level: 1, name: "Privacy and availability" })).toBeInTheDocument();
  });

  it("starts over for a different account signed in on the same tab", async () => {
    mockProfileApi();
    saveOnboardingDraft("someone-else", 5, draft());
    wrap({}, <OnboardingWizard />);
    expect(await screen.findByRole("heading", { level: 1, name: "What brings you to UniBridge?" })).toBeInTheDocument();
    // The other account's answers are gone; this member's own (fresh) progress is saved in their place.
    await waitFor(() => expect(JSON.parse(sessionStorage.getItem(KEY)!).userId).toBe("me"));
  });

  it("clears the saved answers on completion, and saves international status separately", async () => {
    mockProfileApi();
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok(profile));
    const patch = vi.spyOn(api, "PATCH").mockImplementation(() => ok(profile));
    saveOnboardingDraft("me", 5, draft({ is_international: true }));
    wrap({}, <OnboardingWizard />);
    fireEvent.click(await screen.findByRole("button", { name: "Finish and go to my dashboard" }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/api/v1/onboarding/complete", expect.anything()));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("/api/v1/profiles/me", { body: { is_international: true } }));
    await waitFor(() => expect(sessionStorage.getItem(KEY)).toBeNull());
  });

  it("tells unconfirmed members first, without stopping them", async () => {
    mockProfileApi();
    wrap({ email_verified: false }, <OnboardingWizard />);
    expect(await screen.findByText("Confirm your email to ask, answer and connect")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "What brings you to UniBridge?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send a new confirmation link" })).toBeInTheDocument();
  });

  it("marks the optional steps and keeps step 6 to privacy choices", async () => {
    mockProfileApi();
    saveOnboardingDraft("me", 5, draft());
    wrap({}, <OnboardingWizard />);
    await screen.findByRole("heading", { level: 1, name: "Privacy and availability" });
    expect(screen.queryByText("Email me about")).not.toBeInTheDocument();
    expect(screen.getByText(/email notification settings aren.t changed here/)).toBeInTheDocument();
    expect(screen.queryByText("Optional")).not.toBeInTheDocument();
  });
});

describe("transfer history", () => {
  const membership = (relationship: DraftMembership["relationship"], is_transfer: boolean): DraftMembership => ({
    university: { id: "u", name: "U", slug: "u" } as DraftMembership["university"],
    relationship,
    major: null,
    graduation_year: "",
    is_transfer,
    is_primary: true,
    is_public: null,
  });

  it("is only ever recorded for current students and alumni (a completed transfer)", () => {
    const sent = (relationship: DraftMembership["relationship"]) =>
      toPayload(draft({ memberships: [membership(relationship, true)] })).memberships![0]!.is_transfer;
    expect(sent("enrolled")).toBe(true);
    expect(sent("alumni")).toBe(true);
    expect(sent("prospective")).toBe(false);
    expect(sent("applied")).toBe(false);
    expect(sent("admitted")).toBe(false);
  });
});

// --- Email confirmation -------------------------------------------------------------------

describe("resending the confirmation link", () => {
  it("says a new link was requested, not that it arrived", async () => {
    vi.spyOn(api, "POST").mockImplementation(() => ok({ status: "verification_sent" }, 202));
    wrap({ email_verified: false }, <ResendVerificationButton email="pat@example.com" />);
    fireEvent.click(screen.getByRole("button", { name: "Send a new confirmation link" }));
    const status = await screen.findByText(/^New link requested for pat@example.com at /);
    expect(status).toHaveAttribute("role", "status");
    expect(status.textContent).toMatch(/can take a few minutes to arrive/);
    expect(status.textContent).not.toMatch(/\bsent\b|delivered/i);
  });

  it("reports an already-confirmed email", async () => {
    vi.spyOn(api, "POST").mockImplementation(() => ok({ status: "already_verified" }, 202));
    wrap({ email_verified: false }, <ResendVerificationButton email="pat@example.com" />);
    fireEvent.click(screen.getByRole("button", { name: "Send a new confirmation link" }));
    expect(await screen.findByText("Your email is already confirmed.")).toBeInTheDocument();
  });

  it("says no link was requested when the network fails", async () => {
    vi.spyOn(api, "POST").mockImplementation(() => Promise.reject(new TypeError("Failed to fetch")) as never);
    wrap({ email_verified: false }, <ResendVerificationButton email="pat@example.com" />);
    fireEvent.click(screen.getByRole("button", { name: "Send a new confirmation link" }));
    expect(await screen.findByText(/so no new link was requested/)).toBeInTheDocument();
  });

  it("passes on the API's reason when it refuses (for example, too many requests)", async () => {
    vi.spyOn(api, "POST").mockImplementation(() =>
      Promise.resolve({ error: { error: { code: "rate_limited", message: "Too many requests. Try again in a few minutes." } }, response: new Response(null, { status: 429 }) }) as never,
    );
    wrap({ email_verified: false }, <ResendVerificationButton email="pat@example.com" />);
    fireEvent.click(screen.getByRole("button", { name: "Send a new confirmation link" }));
    expect(await screen.findByRole("status")).not.toBeEmptyDOMElement();
    expect(screen.getByRole("status").textContent).not.toMatch(/requested for/);
  });
});

describe("confirmation link page", () => {
  it("tells a member whose email is already confirmed that they're done, even from a spent link", async () => {
    window.history.replaceState(null, "", "/verify-email#token=spent-token");
    vi.spyOn(api, "POST").mockImplementation(() => invalidToken());
    wrap({ email_verified: true }, <VerifyEmailView />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm my email" }));
    expect(await screen.findByRole("heading", { name: "Your email is already confirmed" })).toBeInTheDocument();
  });

  it("says an expired or invalid link is just that, for a member who hasn't confirmed", async () => {
    window.history.replaceState(null, "", "/verify-email#token=old-token");
    vi.spyOn(api, "POST").mockImplementation(() => invalidToken());
    wrap({ email_verified: false }, <VerifyEmailView />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm my email" }));
    expect(await screen.findByRole("heading", { name: "This link is invalid or expired" })).toBeInTheDocument();
  });

  it("says nothing was confirmed when the network fails", async () => {
    window.history.replaceState(null, "", "/verify-email#token=good-token");
    vi.spyOn(api, "POST").mockImplementation(() => Promise.reject(new TypeError("Failed to fetch")) as never);
    wrap(null, <VerifyEmailView />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm my email" }));
    expect(await screen.findByText(/Your email isn.t confirmed yet\. We couldn.t reach UniBridge/)).toBeInTheDocument();
  });

  it("offers a signed-in, unconfirmed member a new link and a way to carry on", async () => {
    wrap({ email_verified: false }, <VerifyEmailView />);
    expect(await screen.findByRole("heading", { name: "Confirm your email" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send a new confirmation link" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Continue to UniBridge" })).toHaveAttribute("href", "/dashboard");
    expect(screen.queryByText(/We sent/)).not.toBeInTheDocument();
  });
});

// --- First-user dashboard ---------------------------------------------------------------------

const me = (overrides: Partial<Me> = {}) =>
  ({ id: "me", email: "pat@example.com", email_verified: true, memberships: [], ...overrides }) as Me;
const membershipOut = (relationship: string, verification_status: string) =>
  ({ id: relationship, relationship, verification_status, university: { name: "U" } }) as unknown as MembershipOut;
const profileState = (percent: number, missing: string[], discoverable: boolean) =>
  ({
    completion: { percent, missing: missing.map((key) => ({ key, label: `Add ${key}`, hint: `Hint for ${key}.` })) },
    preferences: { discoverable },
  }) as unknown as OwnProfile;

describe("dashboard next steps", () => {
  it("puts email confirmation first, then the university", () => {
    expect(nextSteps(me({ email_verified: false }), null).map((s) => s.key)).toEqual(["email", "university"]);
  });

  it("asks current students and alumni (only) to verify a university email, or renew it", () => {
    expect(nextSteps(me({ memberships: [membershipOut("prospective", "unverified")] }), null).map((s) => s.key)).toEqual([]);
    expect(nextSteps(me({ memberships: [membershipOut("enrolled", "unverified")] }), null)[0]!.title).toBe("Verify your university email");
    expect(nextSteps(me({ memberships: [membershipOut("alumni", "expired")] }), null)[0]!.title).toBe("Renew your university email verification");
    expect(nextSteps(me({ memberships: [membershipOut("enrolled", "verified")] }), null)).toEqual([]);
  });

  it("points the profile step at something the other steps don't cover", () => {
    const steps = nextSteps(me({ memberships: [membershipOut("prospective", "unverified")] }), profileState(40, ["membership", "verification", "headline"], true));
    expect(steps.map((s) => s.key)).toEqual(["profile"]);
    expect(steps[0]!.title).toBe("Complete your profile (40%)");
    expect(steps[0]!.detail).toMatch(/^Next: add headline\./);
  });

  it("offers search visibility as an optional choice, only once email is confirmed", () => {
    const steps = nextSteps(me({ memberships: [membershipOut("prospective", "unverified")] }), profileState(100, [], false));
    expect(steps).toEqual([expect.objectContaining({ key: "discovery", optional: true })]);
    expect(nextSteps(me({ email_verified: false, memberships: [membershipOut("prospective", "unverified")] }), profileState(100, [], false)).map((s) => s.key)).toEqual(["email"]);
  });

  it("has nothing to say for a complete account", () => {
    expect(nextSteps(me({ memberships: [membershipOut("enrolled", "verified")] }), profileState(100, [], true))).toEqual([]);
  });
});
