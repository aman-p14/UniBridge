import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { ConnectionActions } from "@/components/connections/connection-actions";
import { InboxSwitch } from "@/components/connections/connections-view";
import { ConversationList } from "@/components/messages/conversation-list";
import { ProfileSections, type ProfileDisplay } from "@/components/profile/profile-sections";
import { QuestionCard } from "@/components/questions/question-card";
import { QuestionDetailView } from "@/components/questions/question-detail";
import { MemberSafetyMenu } from "@/components/safety/member-safety-menu";
import { Card, CardTitle } from "@/components/ui/card";
import { TooltipProvider } from "@/components/ui/tooltip";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ConversationSummary, Me, PublicAuthor, QuestionCard as QuestionCardData, QuestionDetail } from "@/lib/api/types";

// Phase 6: profile actions, profile layout, Q&A rows and metadata, the visitor's next step,
// the phone Messages | Connections switch, verification in the inbox, and real card headings.

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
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

afterEach(() => vi.restoreAllMocks());

/** `me: null` renders signed out. */
function setup(node: ReactNode, me: Partial<Me> | null = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(qk.me, me === null ? null : { id: "me", role: "user", status: "active", email_verified: true, ...me });
  return {
    client,
    user: userEvent.setup(),
    ...render(
      <QueryClientProvider client={client}>
        <TooltipProvider>{node}</TooltipProvider>
      </QueryClientProvider>,
    ),
  };
}

function ok<T>(data: T, status = 200) {
  return Promise.resolve({ data, response: new Response(null, { status }) }) as never;
}

/** GET by path; anything else fails loudly. */
function mockGet(routes: Record<string, () => unknown>) {
  return vi.spyOn(api, "GET").mockImplementation(((path: string) => {
    const route = routes[path];
    if (!route) throw new Error(`Unexpected GET ${path}`);
    return route();
  }) as never);
}

const UTD = { id: "uni1", slug: "ut-dallas", name: "The University of Texas at Dallas", short_name: "UT Dallas" };
const verifiedContext = {
  university_id: "uni1",
  university_name: UTD.name,
  university_short_name: UTD.short_name,
  university_slug: UTD.slug,
  relationship: "enrolled" as const,
  is_transfer: false,
  verified: true,
  verification_current: true,
  verified_domain: "utdallas.edu",
  verified_at: "2026-09-01T10:00:00Z",
};
const taylor: PublicAuthor = { id: "u2", display_name: "Taylor", is_demo: false, masked: false, profile_visible: true, academic_context: verifiedContext };

function card(overrides: Partial<QuestionCardData> = {}): QuestionCardData {
  return {
    id: "q1",
    title: "How demanding is Computer Science at UT Dallas?",
    excerpt: "Weekly workload?",
    category: "academics",
    university: UTD,
    author: taylor,
    answer_count: 0,
    helpful_count: 0,
    has_accepted_answer: false,
    created_at: "2026-10-20T10:00:00Z",
    edited_at: null,
    last_activity_at: "2026-10-20T10:00:00Z",
    is_saved: false,
    status: "visible",
    ...overrides,
  };
}

describe("profile actions", () => {
  const connected = { connection_status: "connected" as const, connection_id: "c1", can_request: false };

  it("on the profile, Connected is plain text and removal is left to the menu", () => {
    setup(<ConnectionActions userId="maya" name="Maya" state={connected} removeInMenu />);
    const status = screen.getByText("Connected");
    expect(status.closest("button")).toBeNull();
    expect(screen.queryByRole("button", { name: /Remove connection/ })).toBeNull();
  });

  it("the connections page keeps its visible Remove button", () => {
    setup(<ConnectionActions userId="maya" name="Maya" state={connected} />);
    expect(screen.getByRole("button", { name: "Remove connection with Maya" })).toBeInTheDocument();
  });

  it("the … menu offers Remove connection first, only when the page passes it", async () => {
    const onRemove = vi.fn();
    const { user, unmount } = setup(<MemberSafetyMenu userId="maya" name="Maya" onRemoveConnection={onRemove} />);
    await user.click(screen.getByRole("button", { name: "More actions for Maya" }));
    const items = await screen.findAllByRole("menuitem");
    expect(items.map((item) => item.textContent?.trim())).toEqual(["Remove connection", "Report Maya", "Block Maya"]);
    await user.click(items[0]!);
    expect(onRemove).toHaveBeenCalledOnce();
    unmount();

    const again = setup(<MemberSafetyMenu userId="maya" name="Maya" />);
    await again.user.click(screen.getByRole("button", { name: "More actions for Maya" }));
    expect((await screen.findAllByRole("menuitem")).map((item) => item.textContent?.trim())).toEqual(["Report Maya", "Block Maya"]);
  });
});

describe("profile layout", () => {
  const profile: ProfileDisplay = {
    bio: "CS junior.",
    mentorship: "none",
    available_to_help: false,
    connection_goals: ["study_partners"],
    clubs: [],
    projects: [],
    interests: [{ id: "i1", name: "Robotics" }] as ProfileDisplay["interests"],
    skills: [],
    courses: null,
  };

  it("puts About and the extra main content in the main column, and short facts in a sidebar", () => {
    setup(<ProfileSections profile={profile} main={<p>Contributions here</p>} />);
    const sidebar = screen.getByRole("complementary", { name: "Profile details" });
    expect(within(sidebar).getByRole("heading", { name: "Open to" })).toBeInTheDocument();
    expect(within(sidebar).getByRole("heading", { name: "Interests" })).toBeInTheDocument();
    expect(within(sidebar).queryByRole("heading", { name: "About" })).toBeNull();
    const about = screen.getByRole("heading", { name: "About" });
    // Contributions follow About, in document order.
    expect(about.compareDocumentPosition(screen.getByText("Contributions here")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("still shows the main content when the profile is otherwise empty, before the empty note", () => {
    const empty = { ...profile, bio: null, connection_goals: [], interests: [] };
    setup(<ProfileSections profile={empty} emptyHint="Nothing yet." main={<p>Contributions here</p>} />);
    const note = screen.getByText("Nothing yet.");
    expect(screen.getByText("Contributions here").compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("renders each column on its own where the page has its own sidebar (my profile)", () => {
    const { unmount } = setup(<ProfileSections profile={profile} part="main" />);
    expect(screen.getByRole("heading", { name: "About" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Interests" })).toBeNull();
    expect(screen.queryByRole("complementary")).toBeNull();
    unmount();
    setup(<ProfileSections profile={profile} part="sidebar" />);
    expect(screen.getByRole("heading", { name: "Interests" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "About" })).toBeNull();
  });
});

describe("question metadata and rows", () => {
  it("draws no literal separators, so a wrapped line can't start or end on one", () => {
    setup(<QuestionCard question={card()} />);
    const article = screen.getByRole("article");
    expect(article.textContent).not.toContain("·");
    expect(within(article).getByText(/Current student at UT Dallas/)).toBeInTheDocument();
    expect(within(article).getByText("Asked by")).toHaveClass("sr-only");
  });

  it("the row variant keeps the heading level and the title link", () => {
    setup(<QuestionCard question={card()} headingLevel={2} variant="row" />);
    const heading = screen.getByRole("heading", { level: 2 });
    expect(within(heading).getByRole("link", { name: "How demanding is Computer Science at UT Dallas?" })).toHaveAttribute("href", "/questions/q1");
    expect(screen.getByRole("article")).not.toHaveClass("border");
  });
});

describe("question page for visitors", () => {
  const detail: QuestionDetail = {
    ...card(),
    body: "Weekly workload?",
    major: null,
    course: null,
    share_academic_context: true,
    answer_count: 0,
    accepted_answer_id: null,
    answers: [],
    answers_has_more: false,
    viewer: undefined,
  } as unknown as QuestionDetail;

  it("offers a free account as the next step, without promising a reply from anyone", async () => {
    mockGet({ "/api/v1/questions/{question_id}": () => ok(detail) });
    setup(<QuestionDetailView questionId="q1" />, null);
    const link = await screen.findByRole("link", { name: "Create a free account" });
    expect(link).toHaveAttribute("href", "/register?next=%2Fquestions%2Fq1");
    expect(link.closest("p")).toHaveTextContent("to ask your own question, or ask to connect with the students who answer.");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login?next=%2Fquestions%2Fq1");
  });
});

describe("phone Messages | Requests switch", () => {
  it("marks the current page and counts pending requests for screen readers too", async () => {
    mockGet({ "/api/v1/connections/requests": () => ok({ items: [], total: 2, limit: 1, offset: 0 }) });
    setup(<InboxSwitch current="messages" />);
    const nav = screen.getByRole("navigation", { name: "Messages and connections" });
    expect(within(nav).getByRole("link", { name: "Messages" })).toHaveAttribute("aria-current", "page");
    const requests = await within(nav).findByRole("link", { name: /^Requests\s*, 2 pending requests$/ });
    expect(requests).toHaveAttribute("href", "/connections?tab=received");
    expect(requests).not.toHaveAttribute("aria-current");
  });

  it("doesn't repeat the count on the connections page, where the Received tab shows it", async () => {
    const get = mockGet({ "/api/v1/connections/requests": () => ok({ items: [], total: 2, limit: 1, offset: 0 }) });
    setup(<InboxSwitch current="requests" />);
    await waitFor(() => expect(get).toHaveBeenCalled());
    const link = screen.getByRole("link", { name: "Requests" });
    expect(link).toHaveAttribute("href", "/connections?tab=received");
    expect(link).toHaveAttribute("aria-current", "page");
  });
});

describe("verification in the inbox", () => {
  it("shows what was verified in each row, as plain text inside the link (no nested control)", async () => {
    const row: ConversationSummary = {
      id: "c1",
      other_user: { id: "u2", display_name: "Taylor", headline: null, is_demo: false, masked: false, affiliation: verifiedContext },
      last_message: { seq: 1, preview: "Hi", is_mine: false, created_at: "2026-10-20T10:00:00Z" },
      last_message_at: "2026-10-20T10:00:00Z",
      unread_count: 0,
      can_send: true,
      cannot_send_reason: null,
    } as ConversationSummary;
    mockGet({ "/api/v1/conversations": () => ok({ items: [row], has_more: false, next_cursor: null }) });
    setup(<ConversationList selectedId={null} />);
    const link = await screen.findByRole("link", { name: /Taylor/ });
    const badge = within(link).getByText("Verified email");
    expect(badge.closest("[tabindex]")).toBeNull();
  });
});

describe("card titles", () => {
  it("are real headings, h2 by default, with the level set where a card sits under a section", () => {
    setup(
      <>
        <Card>
          <CardTitle>Privacy</CardTitle>
        </Card>
        <Card>
          <CardTitle as="h3">Majors offered</CardTitle>
        </Card>
      </>,
    );
    expect(screen.getByRole("heading", { level: 2, name: "Privacy" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Majors offered" })).toBeInTheDocument();
  });
});
