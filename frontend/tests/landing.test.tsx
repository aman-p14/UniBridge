import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { BadgeExample } from "@/components/marketing/badge-example";
import { HERO_LEAD } from "@/components/marketing/hero";
import { Journey } from "@/components/marketing/journey";
import { AFFILIATIONS_SETTINGS, REGISTER_THEN_VERIFY, StartActions } from "@/components/marketing/member-aware";
import { answeredFirst, VerificationActions } from "@/components/marketing/sections";
import { coverageLine, PANEL_SIZE, panelContent, UniversityPanelView, type PanelData } from "@/components/marketing/university-panel";
import { TooltipProvider } from "@/components/ui/tooltip";
import { FACT_SEPARATOR } from "@/components/universities/university-card";
import { qk } from "@/lib/api/query-keys";
import type { Me, UniversityCard as UniversityCardData } from "@/lib/api/types";

// The panel and question sections fetch on the server; these tests render what they render.
vi.mock("server-only", () => ({}));
vi.mock("@/lib/api/server", () => ({ serverApi: { GET: vi.fn() }, safeServerData: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

/** `null` renders signed out. */
function wrapAs(me: Partial<Me> | null, node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(qk.me, me === null ? null : { id: "me", role: "user", status: "active", email_verified: true, ...me });
  return render(
    <QueryClientProvider client={client}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );
}

function university(overrides: Partial<UniversityCardData> = {}): UniversityCardData {
  return {
    id: "uni1",
    slug: "ut-dallas",
    name: "The University of Texas at Dallas",
    short_name: "UT Dallas",
    city: "Richardson",
    state: "TX",
    country: "US",
    data_source: "demo_seed",
    verified_contributor_count: 0,
    overview: null,
    website_url: null,
    logo_url: null,
    major_count: 19,
    course_count: 13,
    question_count: 0,
    is_saved: false,
    ...overrides,
  } as UniversityCardData;
}

/** Seven universities in API order, each with a different amount to offer. */
const SEVEN = [
  university({ id: "a", slug: "a", name: "Alpha University", course_count: 2 }),
  university({ id: "b", slug: "b", name: "Beta University", question_count: 4 }),
  university({ id: "c", slug: "c", name: "Gamma University", verified_contributor_count: 1 }),
  university({ id: "d", slug: "d", name: "Delta University", course_count: 30 }),
  university({ id: "e", slug: "e", name: "Epsilon University", question_count: 9 }),
  university({ id: "f", slug: "f", name: "Zeta University", verified_contributor_count: 3 }),
  university({ id: "g", slug: "g", name: "Eta University", course_count: 0, major_count: 0 }),
];

const data = (overrides: Partial<PanelData> = {}): PanelData => ({
  universities: SEVEN,
  universityTotal: 10,
  questionTotal: 328,
  ...overrides,
});

describe("homepage university panel", () => {
  it("lists the universities with the most to offer first: students to talk to, then questions, then courses", () => {
    const { rows } = panelContent(data());
    expect(rows).toHaveLength(PANEL_SIZE);
    expect(rows.map((row) => row.name)).toEqual([
      "Zeta University",
      "Gamma University",
      "Epsilon University",
      "Beta University",
      "Delta University",
    ]);
  });

  it("never adds up verified students, and leaves zero totals out", () => {
    expect(panelContent(data()).summary).toEqual(["10 universities", "328 questions"]);
    expect(panelContent(data({ universityTotal: 1, questionTotal: 0 })).summary).toEqual(["1 university"]);

    wrapAs(null, <UniversityPanelView data={data()} />);
    // Per-university counts are shown where they exist (3 and 1); their sum (4) never is.
    expect(screen.getByText("10 universities · 328 questions")).toBeInTheDocument();
    expect(screen.getByText("3 verified students ready to help")).toBeInTheDocument();
    expect(screen.getByText("1 verified student ready to help")).toBeInTheDocument();
    expect(screen.queryByText(/4 verified/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/ready to help/)).toHaveLength(2);
  });

  it("shows the real listing details and links every row to its university page", () => {
    wrapAs(null, <UniversityPanelView data={data()} />);
    const row = screen.getByRole("link", { name: "Zeta University" });
    expect(row).toHaveAttribute("href", "/universities/f");
    expect(within(row.closest("li")!).getByText("Richardson, TX · 19 majors and 13 courses listed")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Explore all 10 universities" })).toHaveAttribute("href", "/universities");
  });

  it("says demo data once when every listing is demo data, and on each demo row otherwise", () => {
    const { unmount } = wrapAs(null, <UniversityPanelView data={data()} />);
    expect(screen.getByText(/These listings use demo data/)).toBeInTheDocument();
    expect(screen.queryByText("Demo data")).not.toBeInTheDocument();
    unmount();

    const mixed = SEVEN.map((u) => (u.id === "f" ? { ...u, data_source: "official" as UniversityCardData["data_source"] } : u));
    wrapAs(null, <UniversityPanelView data={data({ universities: mixed })} />);
    expect(screen.queryByText(/These listings use demo data/)).not.toBeInTheDocument();
    expect(screen.getAllByText("Demo data")).toHaveLength(PANEL_SIZE - 1);
    expect(within(screen.getByRole("link", { name: "Zeta University" }).closest("li")!).queryByText("Demo data")).not.toBeInTheDocument();
  });

  it("invites current students to verify when nobody can be contacted yet, and only then", () => {
    const empty = SEVEN.map((u) => ({ ...u, verified_contributor_count: 0 }));
    const { unmount } = wrapAs(null, <UniversityPanelView data={data({ universities: empty })} />);
    expect(screen.getByRole("heading", { name: "No verified students to talk to yet" })).toBeInTheDocument();
    expect(screen.getByText(/choose whether to appear in student search/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Verify your university email" })).toHaveAttribute("href", REGISTER_THEN_VERIFY);
    // Prospective students get something that works today: asking in public.
    expect(screen.getByRole("link", { name: "Ask a question" })).toHaveAttribute("href", "/register?next=%2Fquestions%2Fask");
    expect(screen.queryByText(/ready to help/)).not.toBeInTheDocument();
    unmount();

    // Members go straight to their affiliations.
    const member = wrapAs({}, <UniversityPanelView data={data({ universities: empty })} />);
    expect(screen.getByRole("link", { name: "Verify your university email" })).toHaveAttribute("href", AFFILIATIONS_SETTINGS);
    expect(screen.getByRole("link", { name: "Ask a question" })).toHaveAttribute("href", "/questions/ask");
    member.unmount();

    wrapAs(null, <UniversityPanelView data={data()} />);
    expect(screen.queryByRole("heading", { name: "No verified students to talk to yet" })).not.toBeInTheDocument();
  });

  it("points to the directory, not to more universities, when every one is already listed", () => {
    wrapAs(null, <UniversityPanelView data={data({ universities: SEVEN.slice(0, 3), universityTotal: 3 })} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByRole("link", { name: "Open the university directory" })).toHaveAttribute("href", "/universities");
    expect(screen.queryByText(/Explore all/)).not.toBeInTheDocument();
  });

  it("says plainly when the directory didn't load, and never fills in", () => {
    wrapAs(null, <UniversityPanelView data={null} />);
    expect(screen.getByText(/The directory didn.t load just now/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the university directory" })).toHaveAttribute("href", "/universities");
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
  });

  it("words catalog counts as what UniBridge lists, not as the university's totals", () => {
    expect(coverageLine({ major_count: 1, course_count: 0, question_count: 0 })).toBe("1 major listed");
    expect(coverageLine({ major_count: 19, course_count: 13, question_count: 328 })).toBe(`19 majors and 13 courses listed${FACT_SEPARATOR}328 questions`);
    expect(coverageLine({ major_count: 0, course_count: 0, question_count: 0 })).toBeNull();
  });

  it("announces each university's facts with its link", () => {
    wrapAs(null, <UniversityPanelView data={data()} />);
    expect(screen.getByRole("link", { name: "Zeta University" })).toHaveAccessibleDescription(/19 majors and 13 courses listed.*3 verified students ready to help/);
  });
});

describe("verification section actions", () => {
  it("offers to find students only when someone can be contacted", () => {
    const { unmount } = wrapAs(null, <VerificationActions studentsAvailable={false} />);
    expect(screen.queryByRole("link", { name: /Find students to talk to/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Verify your university email/ })).toHaveAttribute("href", REGISTER_THEN_VERIFY);
    expect(screen.getByRole("link", { name: /How verification works/ })).toHaveAttribute("href", "/how-it-works#verification");
    unmount();

    wrapAs(null, <VerificationActions studentsAvailable />);
    expect(screen.getByRole("link", { name: /Find students to talk to/ })).toHaveAttribute("href", "/register?next=%2Fstudents");
  });
});

describe("verification example", () => {
  it("uses the real badge with sample data, labelled as an example, and says what isn't checked", () => {
    const { container } = wrapAs(null, <BadgeExample />);
    expect(screen.getByText("Example · sample data")).toBeInTheDocument();
    expect(screen.getByText("Verified sample.edu email · Mar 2026")).toBeInTheDocument();
    expect(screen.getByText("Self-reported · Current student")).toBeInTheDocument();
    expect(screen.getByText("Not checked")).toBeInTheDocument();
    expect(screen.getByText(/Who they are, or whether they.re still enrolled today/)).toBeInTheDocument();
    expect(screen.getByText(/isn.t affiliated with or endorsed by any university/)).toBeInTheDocument();
    // Only the sample domain appears: no real university is implied.
    expect(container.textContent?.match(/\b[\w-]+\.edu\b/g)?.every((domain) => domain === "sample.edu")).toBe(true);
    // The notes say what a tooltip would, so the example adds no tab stops.
    expect(container.querySelectorAll("[tabindex]")).toHaveLength(0);
  });
});

describe("homepage copy and actions", () => {
  it("doesn't claim verified students already exist", () => {
    expect(HERO_LEAD).not.toMatch(/students who (have )?verified|verified students/i);
    expect(HERO_LEAD).toMatch(/When a student has verified a university email/);
  });

  it("closes with sign-up for visitors and the dashboard for members", () => {
    const { unmount } = wrapAs(null, <StartActions />);
    expect(screen.getByRole("link", { name: "Create a free account" })).toHaveAttribute("href", "/register");
    expect(screen.getByRole("link", { name: "Explore universities" })).toHaveAttribute("href", "/universities");
    unmount();

    wrapAs({}, <StartActions />);
    expect(screen.getByRole("link", { name: "Go to your dashboard" })).toHaveAttribute("href", "/dashboard");
    expect(screen.queryByRole("link", { name: "Create a free account" })).not.toBeInTheDocument();
  });

  it("shows answered questions first, otherwise keeping the API's order", () => {
    const questions = [
      { id: "a", answer_count: 0 },
      { id: "b", answer_count: 2 },
      { id: "c", answer_count: 0 },
      { id: "d", answer_count: 1 },
    ];
    expect(answeredFirst(questions).map((q) => q.id)).toEqual(["b", "d", "a", "c"]);
  });
});

describe("How it works", () => {
  it("sends visitors who want to meet students to sign-up, not to a sign-in wall", () => {
    const { unmount } = wrapAs(null, <Journey />);
    expect(screen.getByRole("link", { name: /Meet students/ })).toHaveAttribute("href", "/register?next=%2Fstudents");
    unmount();

    wrapAs({}, <Journey />);
    expect(screen.getByRole("link", { name: /Meet students/ })).toHaveAttribute("href", "/students");
  });

  it("labels every preview as an example, uses no real people, and keeps them out of the tab order", () => {
    const { container } = wrapAs(null, <Journey />);
    expect(screen.getAllByText("Example · sample data")).toHaveLength(3);
    expect(screen.getByRole("heading", { level: 2, name: /^Step 2: Meet students/ })).toBeInTheDocument();
    expect(container.textContent).toContain("Alex R. (example)");
    expect(container.textContent).not.toMatch(/\(sample\)|\(Demo\)/);
    const hidden = [...container.querySelectorAll('[aria-hidden="true"]')];
    const focusable = hidden.flatMap((node) => [...node.querySelectorAll("a, button, input, [tabindex]")]);
    expect(focusable).toEqual([]);
  });
});
