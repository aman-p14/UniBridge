import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { contextReason, reasonState, StudentCard, type RecommendationContext } from "@/components/students/student-card";
import { StudentsView } from "@/components/students/students-view";
import { TooltipProvider } from "@/components/ui/tooltip";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { AffiliationBadge, StudentCard as StudentCardData } from "@/lib/api/types";

// Hardening batch 3: every recommended card says why it was suggested, from API evidence only,
// and says so plainly when nothing shared shows up. The relevance score is never shown.

let searchParams = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/students",
  useSearchParams: () => searchParams,
}));

beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(() => {
  vi.restoreAllMocks();
  searchParams = new URLSearchParams();
});

function wrap(node: ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return render(
    <QueryClientProvider client={client}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );
}

function ok<T>(data: T) {
  return Promise.resolve({ data, response: new Response(null, { status: 200 }) }) as never;
}

const UTD = { id: "uni-utd", slug: "ut-dallas", name: "The University of Texas at Dallas", short_name: "UT Dallas" };
const affiliation: AffiliationBadge = {
  university_id: UTD.id,
  university_name: UTD.name,
  university_short_name: UTD.short_name,
  university_slug: UTD.slug,
  relationship: "enrolled",
  is_transfer: false,
  verified: true,
  verification_current: true,
  verified_domain: "utdallas.edu",
  verified_at: "2026-09-15T12:00:00Z",
} as AffiliationBadge;

/** As the API sends a card: matching fields present (empty when nothing is shared). */
function card(id: string, overrides: Partial<StudentCardData> = {}): StudentCardData {
  return {
    user: { id, display_name: `Member ${id}`, is_demo: false, masked: false, affiliation },
    affiliation,
    match_score: 87,
    match_reasons: [],
    match_explanation: null,
    shared_interests: [],
    shared_courses: [],
    can_request: true,
    can_ask_question: true,
    connection_status: "none",
    ...overrides,
  } as StudentCardData;
}

const sharing = card("shares", {
  match_score: 74,
  match_reasons: [
    { type: "same_major", label: "You both study Computer Science" },
    { type: "shared_interests", label: "You share an interest in Robotics" },
  ],
  match_explanation: "Recommended because you both study Computer Science and share an interest in Robotics.",
  shared_interests: [{ id: "i-robotics", slug: "robotics", name: "Robotics" }] as StudentCardData["shared_interests"],
});
const nothing = card("nothing", { match_score: 0 });
const missing = {
  ...card("missing"),
  match_reasons: undefined,
  match_explanation: undefined,
  shared_interests: undefined,
  shared_courses: undefined,
} as StudentCardData;
const overall: RecommendationContext = { scope: null, universities: [] };
const active: RecommendationContext = { scope: "active", universities: [UTD] as RecommendationContext["universities"] };

describe("reason state", () => {
  it("separates real evidence, nothing in common, and data that didn't arrive", () => {
    expect(reasonState(sharing)).toBe("evidence");
    expect(reasonState(nothing)).toBe("none");
    expect(reasonState(missing)).toBe("unavailable");
    // A complementary match (mentorship) is a genuine reason even without a sentence.
    expect(reasonState(card("m", { match_reasons: [{ type: "mentorship", label: "Offers the mentorship you're looking for" }] }))).toBe("evidence");
  });

  it("states the university context only when the API's context includes the card's affiliation", () => {
    expect(contextReason(nothing, active)).toBe("Current student at UT Dallas, from your current context");
    expect(contextReason(nothing, { scope: "considered", universities: active.universities })).toBe(
      "Current student at UT Dallas, from your universities and saved list",
    );
    expect(contextReason(nothing, { scope: null, universities: active.universities })).toBe("Current student at UT Dallas, the university you selected");
    expect(contextReason(nothing, overall)).toBeNull();
    const elsewhere = card("x", { affiliation: { ...affiliation, university_id: "uni-other", university_short_name: "Rice" } });
    expect(contextReason(elsewhere, active)).toBeNull();
  });
});

describe("recommended student cards", () => {
  it("positive match: shows the API's shared evidence, never the numeric score", () => {
    const { container } = wrap(<StudentCard card={sharing} recommendation={overall} />);
    expect(screen.getByText("2 things in common")).toBeInTheDocument();
    expect(screen.getByText(/Recommended because you both study Computer Science/)).toBeInTheDocument();
    expect(screen.getByText("Robotics")).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/\b74\b|Relevance|score/i);
    expect(screen.queryByText(/show up yet/)).toBeNull();
  });

  it("empty match: says plainly that nothing shared shows up, and claims nothing in common", () => {
    const { container } = wrap(<StudentCard card={nothing} recommendation={overall} />);
    expect(screen.getByText("Suggested because they're open to connection requests. No shared majors, courses or interests show up yet.")).toBeInTheDocument();
    expect(screen.queryByText(/in common/)).toBeNull();
    expect(container.textContent).not.toMatch(/\b87\b|Relevance/);
  });

  it("missing data: says the reason couldn't be loaded instead of claiming there's nothing", () => {
    wrap(<StudentCard card={missing} recommendation={overall} />);
    expect(screen.getByText("We couldn't load why this member was suggested.")).toBeInTheDocument();
    expect(screen.queryByText(/show up yet/)).toBeNull();
  });

  it("context is stated as context, not as something in common", () => {
    wrap(<StudentCard card={nothing} recommendation={active} />);
    expect(screen.getByText("Current student at UT Dallas, from your current context.")).toBeInTheDocument();
    expect(screen.getByText(/No shared majors, courses or interests show up yet/)).toBeInTheDocument();
    expect(screen.queryByText(/in common/)).toBeNull();
  });

  it("privacy: a course the API withheld is never claimed", () => {
    // The API drops courses the viewer may not see (backend test_discovery); the card shows only
    // what arrived, so a member whose only overlap is a private course reads as nothing shared.
    wrap(<StudentCard card={card("private-courses", { shared_courses: [] })} recommendation={overall} />);
    expect(screen.queryByText(/Shared courses/)).toBeNull();
    expect(screen.getByText(/No shared majors, courses or interests show up yet/)).toBeInTheDocument();
  });

  it("search results never claim a reason (no fallback outside recommendations)", () => {
    wrap(<StudentCard card={nothing} />);
    expect(screen.queryByText(/show up yet/)).toBeNull();
    expect(screen.queryByText(/couldn't load why/)).toBeNull();
  });
});

describe("recommendations list", () => {
  it("keeps the API's ranking and gives every card a reason or the honest fallback", async () => {
    vi.spyOn(api, "GET").mockImplementation(((path: string) => {
      if (path === "/api/v1/students/recommendations") return ok({ items: [sharing, nothing], scope: null, universities: [] });
      throw new Error(`Unexpected GET ${path}`);
    }) as never);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(qk.me, { id: "me", role: "user", status: "active", email_verified: true, onboarding_completed: true });
    wrap(<StudentsView />, client);
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(2));
    const [first, second] = screen.getAllByRole("article");
    expect(within(first!).getByRole("heading", { name: "Member shares" })).toBeInTheDocument();
    expect(within(first!).getByText("2 things in common")).toBeInTheDocument();
    expect(within(second!).getByRole("heading", { name: "Member nothing" })).toBeInTheDocument();
    expect(within(second!).getByText(/No shared majors, courses or interests show up yet/)).toBeInTheDocument();
  });
});
