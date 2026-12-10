import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { RegisterForm } from "@/components/auth/register-form";
import { MeetStudentsLink } from "@/components/marketing/meet-students-link";
import { PrivacySettings } from "@/components/settings/preference-settings";
import { VerificationBadge } from "@/components/shared/badges";
import { StudentCard } from "@/components/students/student-card";
import { TooltipProvider } from "@/components/ui/tooltip";
import { UniversityCard, universityMonogram } from "@/components/universities/university-card";
import { UniversityDetailView } from "@/components/universities/university-detail";
import { UniversityResults } from "@/components/universities/university-directory";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { Me, StudentCard as StudentCardData, UniversityCard as UniversityCardData, UniversityDetail } from "@/lib/api/types";

let searchParams = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => searchParams,
}));

beforeEach(() => {
  searchParams = new URLSearchParams();
});

// Radix Checkbox measures itself with ResizeObserver, which jsdom doesn't implement.
beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

// Cards include connection controls (TanStack Query mutations), so they need a query client.
const wrap = (node: ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );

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

function ok<T>(data: T) {
  return Promise.resolve({ data, response: new Response(null, { status: 200 }) }) as never;
}

const affiliation = {
  university_id: "u1",
  university_name: "The University of Texas at Dallas",
  university_short_name: "UT Dallas",
  university_slug: "ut-dallas",
  relationship: "enrolled" as const,
  major_name: "Computer Science",
  graduation_year: null,
  is_transfer: false,
  verified: true,
  verification_current: true,
  verified_domain: "utdallas.edu",
  verified_at: "2026-03-14T12:00:00Z",
};

/** A complete course reference, as the API sends it. */
function courseRef(id: string, code: string, title: string) {
  const [subject = "", number = ""] = code.split(" ");
  return { id, code, title, subject, number, university_id: "uni1", data_source: "demo_seed" as const };
}

function card(overrides: Partial<StudentCardData> = {}): StudentCardData {
  return {
    user: { id: "user-1", display_name: "Maya", headline: "CS junior", is_demo: false, masked: false, affiliation },
    affiliation,
    match_score: 60,
    match_explanation: "Recommended because you both study Computer Science.",
    match_reasons: [{ type: "same_major", label: "You both study Computer Science" }],
    can_request: true,
    can_ask_question: true,
    connection_status: "none",
    ...overrides,
  };
}

describe("verification wording (frontend conventions §5)", () => {
  it("states exactly what was verified and when", () => {
    wrap(<VerificationBadge affiliation={affiliation} />);
    expect(screen.getByText("Verified utdallas.edu email · Mar 2026")).toBeInTheDocument();
    expect(screen.queryByText(/verified student/i)).not.toBeInTheDocument();
  });

  it("labels unverified relationships as self-reported", () => {
    wrap(<VerificationBadge affiliation={{ ...affiliation, verified: false, verified_domain: null }} />);
    expect(screen.getByText("Self-reported · Current student")).toBeInTheDocument();
  });
});

describe("StudentCard", () => {
  it("describes what you share in words, never as a score, percentage or compatibility", () => {
    wrap(<StudentCard card={card()} />);
    expect(screen.getByText("1 thing in common")).toBeInTheDocument();
    expect(screen.queryByText(/relevance|60|compatib|%/i)).not.toBeInTheDocument(); // the score only orders results
    expect(screen.getByRole("link", { name: /View profile/ })).toHaveAttribute("href", "/students/user-1");
  });

  it("renders masked members anonymously with no profile link", () => {
    wrap(<StudentCard card={card({ user: { id: "user-2", display_name: "Hidden", is_demo: false, masked: true } })} />);
    expect(screen.getByText("UniBridge member")).toBeInTheDocument();
    expect(screen.queryByText("Hidden")).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("labels demo accounts, quietly (the Students page explains the label once)", () => {
    const { container } = wrap(<StudentCard card={card({ user: { ...card().user, is_demo: true } })} />);
    expect(screen.getByText("Demo account")).toBeInTheDocument();
    expect(container.querySelector('[data-slot="badge"][data-variant="warning"]')).toBeNull();
  });

  it("keeps every reason to connect together in one box", () => {
    wrap(
      <StudentCard
        card={card({
          shared_interests: [{ id: "i1", slug: "ml", name: "Machine Learning", category: "academic" }],
          shared_courses: [courseRef("c1", "CS 3345", "Data Structures")],
        } as Partial<StudentCardData>)}
      />,
    );
    const box = screen.getByText("3 things in common").parentElement!;
    expect(box).toHaveTextContent("Recommended because you both study Computer Science.");
    expect(box).toHaveTextContent("Shared interests: Machine Learning");
    expect(box).toHaveTextContent("Shared courses: CS 3345");
  });

  it("doesn't color a card by the member's id; only a card that leads somewhere reacts to hover", () => {
    const { container } = wrap(
      <>
        <StudentCard card={card()} />
        <StudentCard card={card({ user: { ...card().user, id: "someone-else-entirely", display_name: "Riley" } })} />
        <StudentCard card={card({ user: { id: "user-3", display_name: "Hidden", is_demo: false, masked: true } })} />
      </>,
    );
    const [first, second, masked] = Array.from(container.querySelectorAll("article"));
    expect(first!.className).toBe(second!.className);
    expect(first!.className).toMatch(/hover:/); // the card opens the profile, so the hover is honest
    expect(masked!.className).not.toMatch(/hover:/); // a masked member's card leads nowhere
    expect(container.querySelector('article > [aria-hidden="true"]')).toBeNull(); // no decorative strip
  });

  it("leads with who the person is, and makes their profile the card's destination", () => {
    wrap(<StudentCard card={card()} />);
    const heading = screen.getByRole("heading", { level: 3, name: "Maya" });
    expect(within(heading).getByRole("link", { name: "Maya" })).toHaveAttribute("href", "/students/user-1");
    expect(screen.getByText("Current student · UT Dallas · Computer Science")).toBeInTheDocument();
    // Contact is secondary to reading the profile.
    expect(screen.getByRole("button", { name: "Connect with Maya" })).toHaveAttribute("data-variant", "outline");
  });

  it("counts only what you actually share, from the API's reasons and shared lists", () => {
    const { rerender } = wrap(
      <StudentCard
        card={card({
          match_reasons: [
            { type: "same_major", label: "You both study Computer Science" },
            { type: "shared_courses", label: "2 shared courses: CS 3345 and CS 4349" },
            { type: "same_academic_year", label: "You're both juniors" },
            { type: "mentorship", label: "Offers the mentorship you're looking for" }, // complementary, not shared
          ],
          shared_courses: [courseRef("c1", "CS 3345", "Data Structures"), courseRef("c2", "CS 4349", "Algorithms")],
          shared_interests: [],
        } as Partial<StudentCardData>)}
      />,
    );
    // Major + two courses + year = 4; mentorship isn't something in common.
    expect(screen.getByText("4 things in common")).toBeInTheDocument();
    // Nothing shared (a mentorship match alone, or no reasons): no count is shown at all.
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <TooltipProvider>
          <StudentCard
            card={card({
              match_score: 20,
              match_explanation: null,
              match_reasons: [{ type: "mentorship", label: "Offers the mentorship you're looking for" }],
            })}
          />
        </TooltipProvider>
      </QueryClientProvider>,
    );
    expect(screen.queryByText(/in common/)).toBeNull();
  });

  it("puts the academic year in the affiliation line and leaves out a bare 'Other'", () => {
    const { rerender } = wrap(<StudentCard card={card({ academic_year: "junior" })} />);
    expect(screen.getByText("Current student · UT Dallas · Computer Science · Third year")).toBeInTheDocument();
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <TooltipProvider>
          <StudentCard card={card({ academic_year: "other" })} />
        </TooltipProvider>
      </QueryClientProvider>,
    );
    expect(screen.queryByText(/Other/)).toBeNull();
  });
});

// The ten universities in backend/app/scripts/seed_data.py.
const SEEDED = [
  { slug: "ut-arlington", name: "The University of Texas at Arlington", short_name: "UT Arlington" },
  { slug: "ut-dallas", name: "The University of Texas at Dallas", short_name: "UT Dallas" },
  { slug: "ut-austin", name: "The University of Texas at Austin", short_name: "UT Austin" },
  { slug: "texas-a-and-m", name: "Texas A&M University", short_name: "Texas A&M" },
  { slug: "unt", name: "University of North Texas", short_name: "UNT" },
  { slug: "uh", name: "University of Houston", short_name: "UH" },
  { slug: "rice", name: "Rice University", short_name: "Rice" },
  { slug: "smu", name: "Southern Methodist University", short_name: "SMU" },
  { slug: "texas-tech", name: "Texas Tech University", short_name: "Texas Tech" },
  { slug: "texas-state", name: "Texas State University", short_name: "Texas State" },
];

function universityCard(overrides: Partial<UniversityCardData> = {}): UniversityCardData {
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

function universityDetail(overrides: Partial<UniversityDetail> = {}): UniversityDetail {
  return {
    id: "uni1",
    slug: "ut-dallas",
    name: "The University of Texas at Dallas",
    short_name: "UT Dallas",
    city: "Richardson",
    state: "TX",
    country: "US",
    website_url: null,
    overview: null,
    logo_url: null,
    data_source: "demo_seed",
    source_url: null,
    is_active: true,
    accepted_email_domains: ["utdallas.edu"],
    majors: [],
    counts: { verified_contributors: 0, questions: 0, courses: 0 },
    is_saved: false,
    my_membership: null,
    institution_level: null,
    control: null,
    operating_status: "open",
    closed_on: null,
    aliases: [],
    designations: [],
    group: null,
    source: null,
    ...overrides,
  } as UniversityDetail;
}

/** The university page's own lists (questions, courses), empty. */
function mockUniversityLists(programs: unknown[] = []) {
  vi.spyOn(api, "GET").mockImplementation(((path: string) => {
    if (path === "/api/v1/questions" || path === "/api/v1/universities/{university_id}/courses") {
      return ok({ items: [], total: 0, limit: 10, offset: 0 });
    }
    if (path === "/api/v1/universities/{university_id}/programs") {
      return ok({
        source_release: programs.length ? "C2023_A (final)" : null,
        award_year: programs.length ? "2022-23" : null,
        source: "IPEDS Completions, National Center for Education Statistics",
        total: programs.length,
        items: programs,
      });
    }
    throw new Error(`unexpected GET ${path}`);
  }) as never);
}

describe("university monograms", () => {
  it("uses only confirmed abbreviations or a university's own short name, never invented initials", () => {
    const monograms = Object.fromEntries(SEEDED.map((u) => [u.slug, universityMonogram(u)]));
    expect(monograms).toEqual({
      "ut-arlington": "UTA",
      "ut-dallas": "UTD",
      "ut-austin": null, // pending confirmation; shown as a building icon
      "texas-a-and-m": "TAMU",
      unt: "UNT",
      uh: "UH",
      rice: "Rice",
      smu: "SMU",
      "texas-tech": "TTU",
      "texas-state": null, // pending confirmation
    });
    const shown = Object.values(monograms).filter(Boolean);
    expect(new Set(shown).size).toBe(shown.length); // no two universities share one
  });
});

describe("university pages tell the truth about what's there", () => {
  it("styles every university card the same way: no color or drawing picked per university", () => {
    const { container } = render(
      <>
        <UniversityCard university={universityCard({ slug: "ut-dallas" })} />
        <UniversityCard university={universityCard({ id: "uni2", slug: "rice", name: "Rice University", short_name: "Rice" })} />
      </>,
    );
    const [first, second] = Array.from(container.querySelectorAll("a"));
    expect(first!.className).toBe(second!.className);
    expect(first!.className).not.toMatch(/translate|lifted|scale/); // the hover stays a hint
    const tile = (link: Element) => link.querySelector('[aria-hidden="true"]')!.className;
    expect(tile(first!)).toBe(tile(second!));
    for (const svg of Array.from(container.querySelectorAll("svg"))) expect(svg.getAttribute("class")).toMatch(/lucide/); // icons only, no campus scenes
    expect(within(first as HTMLElement).queryByText(/Demo data/)).toBeInTheDocument();
  });

  it("shows the facts that exist instead of a row of zeros, and says when nobody has asked yet", () => {
    const { container, rerender } = render(<UniversityCard university={universityCard({ major_count: 1, course_count: 0, question_count: 0 })} />);
    expect(screen.getByText("1 major")).toBeInTheDocument();
    expect(screen.getByText(/No questions yet/)).toBeInTheDocument();
    expect(screen.getByText("No email-verified members yet")).toBeInTheDocument();
    expect(container.querySelector("dl")).toBeNull(); // no boxed stat table
    expect(container.textContent).not.toMatch(/\b0\b/); // no zeros anywhere on the card
    rerender(<UniversityCard university={universityCard({ question_count: 3 })} />);
    expect(screen.getByText("19 majors · 13 courses · 3 questions")).toBeInTheDocument();
    expect(screen.queryByText(/No questions yet/)).toBeNull();
  });

  it("marks demo data with a quiet caption, and explains it once for the whole directory", () => {
    const { container } = render(<UniversityCard university={universityCard()} />);
    expect(screen.getByText("Demo data")).toBeInTheDocument();
    expect(container.querySelector('[data-slot="badge"]')).toBeNull(); // a caption, not a warning badge

    const items = [universityCard(), universityCard({ id: "uni2", slug: "rice", name: "Rice University", short_name: "Rice" })];
    const { unmount } = render(<UniversityResults page={{ items, total: 2, limit: 20, offset: 0 }} status={200} />);
    expect(screen.getAllByText(/use sample information that hasn't been checked against official university sources/)).toHaveLength(1);
    expect(screen.queryByRole("link", { name: "Clear filters" })).toBeNull(); // nothing to clear yet
    unmount();
  });

  it("offers Clear filters next to the results once anything is filtered", () => {
    searchParams = new URLSearchParams("state=TX&has_contributors=true");
    render(<UniversityResults page={{ items: [universityCard()], total: 1, limit: 20, offset: 0 }} status={200} />);
    expect(screen.getByText("1 university")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Clear filters" })).toHaveAttribute("href", "/universities");
  });

  it("puts asking first on a university page, with what exists summarized under the name", async () => {
    mockUniversityLists();
    wrapAs(
      null,
      <UniversityDetailView
        university={universityDetail({
          majors: [
            { id: "m1", slug: "cs", name: "Computer Science", field: null },
            { id: "m2", slug: "math", name: "Mathematics", field: null },
          ],
          counts: { verified_contributors: 0, questions: 3, courses: 13 },
        })}
      />,
    );
    expect(await screen.findByRole("link", { name: "Ask a question about UT Dallas" })).toHaveAttribute("href", "/questions/ask?university=ut-dallas");
    expect(screen.getByText("2 majors · 13 courses · 3 questions")).toBeInTheDocument();
    expect(screen.queryByText("At a glance")).toBeNull(); // the old card of big numbers, zeros included
  });

  it("links the verified-student count to those students, and says who is counted", async () => {
    const withVerified = universityDetail({ counts: { verified_contributors: 4, questions: 3, courses: 13 } });
    mockUniversityLists();
    const { unmount } = wrapAs(null, <UniversityDetailView university={withVerified} />);
    // Visitors go to this page's students section (which explains what they need to see them).
    expect(await screen.findByRole("link", { name: "4 email-verified members" })).toHaveAttribute("href", "#students-heading");
    expect(
      screen.getByText(/email-verified members who list themselves here as a current student or alum, chose to appear in student search, and accept connection requests\. Email verification shows only that they control a mailbox at one of this school's email domains\. It doesn't confirm enrollment or graduation\./),
    ).toBeInTheDocument();
    unmount();

    // Verified members go straight to the full list of verified students there.
    vi.spyOn(api, "GET").mockImplementation(((path: string) => {
      if (path === "/api/v1/universities/{slug}") return ok(withVerified);
      if (path.endsWith("/students") || path === "/api/v1/questions" || path.endsWith("/courses")) {
        return ok({ items: [], total: 0, limit: 10, offset: 0 });
      }
      throw new Error(`unexpected GET ${path}`);
    }) as never);
    wrapAs({}, <UniversityDetailView university={withVerified} />);
    expect(await screen.findByRole("link", { name: "4 email-verified members" })).toHaveAttribute(
      "href",
      "/students?tab=search&university=ut-dallas&verified_only=true",
    );
  });

  it("keeps the course list short at first, with a clear way to see them all", async () => {
    const courseRow = (n: number) => ({ course: { id: `c${n}`, code: `CS ${3300 + n}`, title: `Course ${n}`, pending_review: false }, student_count: 0 });
    const limits: number[] = [];
    vi.spyOn(api, "GET").mockImplementation(((path: string, init?: { params?: { query?: { limit?: number } } }) => {
      if (path === "/api/v1/questions") return ok({ items: [], total: 0, limit: 10, offset: 0 });
      if (path.endsWith("/courses")) {
        const limit = init?.params?.query?.limit ?? 0;
        limits.push(limit);
        return ok({ items: Array.from({ length: Math.min(limit, 13) }, (_, i) => courseRow(i + 1)), total: 13, limit, offset: 0 });
      }
      throw new Error(`unexpected GET ${path}`);
    }) as never);
    const { user } = { user: (await import("@testing-library/user-event")).default.setup() };
    wrapAs(null, <UniversityDetailView university={universityDetail()} />);
    const showAll = await screen.findByRole("button", { name: "Show all 13 courses" });
    expect(screen.getAllByText(/^CS 33\d\d$/)).toHaveLength(5);
    await user.click(showAll);
    expect(await screen.findByText("CS 3313")).toBeInTheDocument();
    expect(screen.getAllByText(/^CS 33\d\d$/)).toHaveLength(13);
    expect(limits).toEqual([5, 100]);
    await user.click(screen.getByRole("button", { name: "Show fewer courses" }));
    expect(await screen.findByRole("button", { name: "Show all 13 courses" })).toBeInTheDocument();
  });

  it("says plainly in the summary when nobody has asked or verified yet", async () => {
    mockUniversityLists();
    wrapAs(null, <UniversityDetailView university={universityDetail({ majors: [{ id: "m1", slug: "cs", name: "Computer Science", field: null }] })} />);
    const summary = (await screen.findByText("1 major")).closest("p")!;
    expect(summary).toHaveTextContent("1 major · No questions yet · No email-verified members yet");
  });

  it("doesn't promise students behind the sign-in when nobody has verified yet", async () => {
    mockUniversityLists();
    wrapAs(null, <UniversityDetailView university={universityDetail()} />);
    expect(await screen.findByText("No email-verified members here yet")).toBeInTheDocument();
    expect(screen.queryByText("Sign in to find students here")).toBeNull();
    expect(screen.getByRole("link", { name: "Get started" })).toHaveAttribute("href", "/register?next=%2Funiversities%2Fut-dallas");
  });

  it("asks visitors to sign in when verified students are there", async () => {
    mockUniversityLists();
    wrapAs(null, <UniversityDetailView university={universityDetail({ counts: { verified_contributors: 2, questions: 0, courses: 0 } })} />);
    expect(await screen.findByText("Sign in to find students here")).toBeInTheDocument();
  });

  it("never calls listings the university's catalog, and labels each with its source", async () => {
    mockUniversityLists();
    const { unmount } = wrapAs(null, <UniversityDetailView university={universityDetail()} />);
    expect(await screen.findByText("Demo data, not yet verified against official sources. Members add the courses they took.")).toBeInTheDocument();
    expect(screen.queryByText(/university's catalog|catalog facts|catalog listing/)).toBeNull();
    unmount();

    mockUniversityLists();
    wrapAs(null, <UniversityDetailView university={universityDetail({ data_source: "official" })} />);
    // Courses come from members whatever the university record's source; majors carry the record's label.
    expect(await screen.findByText("Members add the courses they took.")).toBeInTheDocument();
    // Majors on an official record say exactly where they come from (the official programs).
    expect(
      screen.getByText("Matched from the official programs (associate's and bachelor's degrees with awards reported). Used by the major filter."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/university's catalog|official university sources/)).toBeNull();
  });
});

describe("official programs", () => {
  it("say they are awards reported for one year, never that a program is open now", async () => {
    mockUniversityLists([
      { cip_code: "11.0701", title: "Computer Science", award_level: 5, award: "Bachelor's degree", undergraduate: true, completions: 170 },
      { cip_code: "14.0903", title: "Computer Software Engineering", award_level: 7, award: "Master's degree", undergraduate: false, completions: 0 },
    ]);
    wrapAs(null, <UniversityDetailView university={universityDetail({ data_source: "official" })} />);
    expect(await screen.findByText("Computer Science")).toBeInTheDocument();
    expect(screen.getByText(/Programs with awards reported to the U\.S\. Department of Education \(IPEDS\) for 2022-23/)).toBeInTheDocument();
    expect(screen.getByText("No graduates reported in 2022-23")).toBeInTheDocument();
    expect(screen.queryByText(/currently offered|now enrolling|majors offered|programs offered/i)).toBeNull();
  });

  it("show an honest empty state when no official program data is published", async () => {
    mockUniversityLists();
    wrapAs(null, <UniversityDetailView university={universityDetail()} />);
    expect(await screen.findByText("No official program data yet")).toBeInTheDocument();
  });
});

describe("official institution facts (D5)", () => {
  it("names the type, source and system, and says the page is about this institution only", async () => {
    mockUniversityLists();
    wrapAs(
      null,
      <UniversityDetailView
        university={universityDetail({
          data_source: "official",
          name: "Fictional Valley Community College",
          short_name: null,
          institution_level: "two_year",
          control: "public",
          aliases: ["FVCC"],
          designations: ["tribal"],
          group: { name: "Fictional Community College District", kind: "organization" },
          source: {
            provider: "IPEDS (NCES)",
            release: "HD2024",
            unitid: 999902,
            imported_at: "2026-12-01T00:00:00Z",
            validated_at: "2026-12-02T00:00:00Z",
            profile_url: "https://nces.ed.gov/collegenavigator/?id=999902",
          },
        })}
      />,
    );
    const facts = (await screen.findByRole("heading", { name: "Institution facts" })).closest("div[data-slot=card]") as HTMLElement;
    const scoped = within(facts ?? document.body);
    expect(scoped.getByText("Public, 2-year")).toBeInTheDocument();
    expect(scoped.getByText("FVCC")).toBeInTheDocument();
    expect(scoped.getByText("Tribal college or university")).toBeInTheDocument();
    expect(scoped.getByText("Fictional Community College District")).toBeInTheDocument();
    expect(scoped.getByText(/about Fictional Valley Community College only, not the whole organization/)).toBeInTheDocument();
    expect(scoped.getByText(/IPEDS \(NCES\), HD2024 · ID 999902/)).toBeInTheDocument();
    expect(scoped.getByText(/^Release reviewed by UniBridge staff on Dec 2, 2026: a sample/)).toBeInTheDocument();
    expect(scoped.getByRole("link", { name: /College Navigator profile/ })).toHaveAttribute(
      "href",
      "https://nces.ed.gov/collegenavigator/?id=999902",
    );
    expect(screen.queryByText(/has closed/)).toBeNull();
  });

  it("shows no facts for a demo record, and tells visitors when an institution has closed", async () => {
    mockUniversityLists();
    const { unmount } = wrapAs(null, <UniversityDetailView university={universityDetail()} />);
    await screen.findByText(/Members add the courses they took\./);
    expect(screen.queryByRole("heading", { name: "Institution facts" })).toBeNull();
    unmount();

    mockUniversityLists();
    wrapAs(
      null,
      <UniversityDetailView
        university={universityDetail({ institution_level: "four_year", control: "private_nonprofit", operating_status: "closed", closed_on: "2025-06-30" })}
      />,
    );
    expect(await screen.findByText("This institution has closed")).toBeInTheDocument();
    expect(screen.getByText("Closed (Jun 30, 2025)")).toBeInTheDocument();
    expect(screen.getByText("Private non-profit, 4-year")).toBeInTheDocument();
  });
});

describe("getting started honestly", () => {
  it("sends visitors who want to meet students to sign-up, and members straight to students", () => {
    const { unmount } = wrapAs(null, <MeetStudentsLink>Meet Students</MeetStudentsLink>);
    expect(screen.getByRole("link", { name: "Meet Students" })).toHaveAttribute("href", "/register?next=%2Fstudents");
    unmount();
    wrapAs({}, <MeetStudentsLink>Meet Students</MeetStudentsLink>);
    expect(screen.getByRole("link", { name: "Meet Students" })).toHaveAttribute("href", "/students");
  });

  it("states the 18+ rule before the form, and what under-18s can do without an account", () => {
    wrapAs(null, <RegisterForm />);
    const note = screen.getByRole("note");
    expect(note).toHaveTextContent("Accounts are for people 18 and older");
    expect(within(note).getByRole("link", { name: "browse universities" })).toHaveAttribute("href", "/universities");
    expect(within(note).getByRole("link", { name: "read questions" })).toHaveAttribute("href", "/questions");
    const firstField = screen.getByLabelText("Name");
    expect(note.compareDocumentPosition(firstField) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByLabelText("I confirm I am 18 or older.")).toBeInTheDocument(); // still confirmed explicitly
  });

  it("describes who can see your courses in terms of courses", async () => {
    vi.spyOn(api, "GET").mockImplementation(((path: string) => {
      if (path === "/api/v1/preferences") {
        return ok({
          discoverable: true,
          profile_visibility: "members",
          course_visibility: "members",
          accepts_connection_requests: true,
          accepts_prospective_questions: true,
          show_academic_context: true,
          email_connection_requests: true,
          email_connection_accepted: true,
          email_messages: true,
          email_answers: true,
        });
      }
      throw new Error(`unexpected GET ${path}`);
    }) as never);
    wrapAs({}, <PrivacySettings />);
    const courses = (await screen.findByText("Who can see my courses")).closest<HTMLElement>('[data-slot="card"]')!;
    expect(within(courses).getByText("Anyone who can view your profile can see your courses.")).toBeInTheDocument();
    expect(within(courses).getByText("Members verified at one of your universities, and your connections.")).toBeInTheDocument();
    expect(within(courses).queryByText(/can view your profile\.$/)).toBeNull();
    const profile = screen.getByText("Who can view my profile").closest<HTMLElement>('[data-slot="card"]')!;
    expect(within(profile).getByText("Any member with a verified email can view your profile.")).toBeInTheDocument();
  });
});
