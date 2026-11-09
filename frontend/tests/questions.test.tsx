import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { ReportDetailView } from "@/components/admin/report-detail-view";
import { AskQuestionForm } from "@/components/questions/ask-question-form";
import { ContributionsCard } from "@/components/questions/contributions";
import { QuestionCard } from "@/components/questions/question-card";
import { QuestionDetailView } from "@/components/questions/question-detail";
import { QuestionsDirectory } from "@/components/questions/questions-directory";
import { UniversityQuestions } from "@/components/questions/university-questions";
import { TooltipProvider } from "@/components/ui/tooltip";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { AnswerOut, Me, PublicAuthor, QuestionCard as QuestionCardData, QuestionDetail, UniversityDetail } from "@/lib/api/types";

const push = vi.fn();
const replace = vi.fn();
let searchParams = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace, prefetch: vi.fn(), back: vi.fn() }),
  usePathname: () => "/questions",
  useSearchParams: () => searchParams,
}));

// Radix Select and Checkbox use pointer capture, scrollIntoView and ResizeObserver, which jsdom
// doesn't implement.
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

beforeEach(() => {
  searchParams = new URLSearchParams();
  push.mockReset();
  replace.mockReset();
});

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

function failure(status: number, code: string, message: string, details?: unknown) {
  return Promise.resolve({ error: { error: { code, message, details } }, response: new Response(null, { status }) }) as never;
}

const UTD = { id: "uni1", slug: "ut-dallas", name: "The University of Texas at Dallas", short_name: "UT Dallas" };

const alex: PublicAuthor = { id: "u1", display_name: "Alex", is_demo: false, masked: false, profile_visible: true, academic_context: null };
const taylor: PublicAuthor = {
  id: "u2",
  display_name: "Taylor",
  is_demo: false,
  masked: false,
  profile_visible: true,
  academic_context: {
    university_id: "uni1",
    university_name: UTD.name,
    university_short_name: UTD.short_name,
    university_slug: UTD.slug,
    relationship: "enrolled",
    is_transfer: false,
    verified: true,
    verification_current: true,
    verified_domain: "utdallas.edu",
    verified_at: "2026-09-01T10:00:00Z",
  },
};

function card(overrides: Partial<QuestionCardData> = {}): QuestionCardData {
  return {
    id: "q1",
    title: "How demanding is Computer Science at UT Dallas?",
    excerpt: "I'm comparing programs and want to know about the weekly workload.",
    category: "academics",
    university: UTD,
    author: alex,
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

function answer(overrides: Partial<AnswerOut> = {}): AnswerOut {
  return {
    id: "a1",
    question_id: "q1",
    body: "Heavy in the second year, but the tutoring center helps.",
    author: taylor,
    share_academic_context: true,
    is_accepted: false,
    accepted_at: null,
    helpful_count: 2,
    created_at: "2026-10-20T11:00:00Z",
    edited_at: null,
    status: "visible",
    viewer: { is_author: false, voted: false, can_vote: true, can_edit: false, can_accept: false },
    ...overrides,
  };
}

function detail(overrides: Partial<QuestionDetail> = {}): QuestionDetail {
  return {
    id: "q1",
    title: "How demanding is Computer Science at UT Dallas?",
    body: "I'm comparing programs and want to know about the weekly workload.",
    category: "academics",
    university: UTD,
    major: null,
    course: null,
    author: alex,
    share_academic_context: false,
    status: "visible",
    created_at: "2026-10-20T10:00:00Z",
    edited_at: null,
    answer_count: 1,
    accepted_answer_id: null,
    answers: [answer()],
    answers_has_more: false,
    viewer: { is_author: false, is_saved: false, can_answer: true, can_edit: false },
    ...overrides,
  };
}

const preferences = {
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
};

type Init = { params?: { path?: Record<string, string>; query?: Record<string, unknown> }; body?: unknown };

/** GET by path; anything unexpected fails the test. `calls` records what was requested. */
function mockGet(routes: Record<string, (init?: Init) => unknown>) {
  const calls: Array<[string, Init | undefined]> = [];
  vi.spyOn(api, "GET").mockImplementation(((path: string, init?: Init) => {
    calls.push([path, init]);
    const route = routes[path];
    if (!route) throw new Error(`unexpected GET ${path}`);
    return route(init);
  }) as never);
  return { calls };
}

function mockQuestion(question: QuestionDetail | (() => unknown)) {
  return mockGet({
    "/api/v1/questions/{question_id}": () => (typeof question === "function" ? question() : ok(question)),
    "/api/v1/preferences": () => ok(preferences),
  });
}

describe("question cards", () => {
  it("shows category, university, counts and the accepted state without calling any answer correct", () => {
    setup(<QuestionCard question={card({ answer_count: 1, helpful_count: 3, has_accepted_answer: true })} />);
    expect(screen.getByText("Academics")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "UT Dallas" })).toHaveAttribute("href", "/universities/ut-dallas");
    expect(screen.getByRole("link", { name: "How demanding is Computer Science at UT Dallas?" })).toHaveAttribute("href", "/questions/q1");
    expect(screen.getByText("1 answer")).toBeInTheDocument();
    expect(screen.getByText("3 helpful votes")).toBeInTheDocument();
    expect(screen.getByText("Accepted answer")).toBeInTheDocument();
    expect(screen.queryByText(/correct|official/i)).toBeNull();
    expect(screen.getByRole("link", { name: "Alex" })).toHaveAttribute("href", "/students/u1");
  });

  it("links an author only when the API allows it, and masks former and hidden members", () => {
    const { rerender } = setup(<QuestionCard question={card({ author: { ...alex, id: null, profile_visible: false } })} />);
    expect(screen.getByText("Alex")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Alex" })).toBeNull();

    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <QuestionCard question={card({ author: { display_name: "UniBridge member", masked: true, is_demo: false, profile_visible: false } })} />
      </QueryClientProvider>,
    );
    expect(screen.getByText("UniBridge member")).toBeInTheDocument();
    expect(screen.queryAllByRole("link").map((link) => link.getAttribute("href"))).not.toContain("/students/u1");

    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <QuestionCard question={card({ author: null })} />
      </QueryClientProvider>,
    );
    expect(screen.getByText("Former member")).toBeInTheDocument();
  });

  it("says exactly what was verified: a university email, or self-reported", () => {
    const selfReported: PublicAuthor = {
      ...taylor,
      academic_context: { ...taylor.academic_context!, relationship: "prospective", verified: false, verified_domain: null, verified_at: null },
    };
    const { rerender } = setup(<QuestionCard question={card({ author: taylor })} />);
    expect(screen.getByText(/Current student at UT Dallas/)).toBeInTheDocument();
    expect(screen.getByText("Verified email")).toBeInTheDocument();

    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <TooltipProvider>
          <QuestionCard question={card({ author: selfReported })} />
        </TooltipProvider>
      </QueryClientProvider>,
    );
    expect(screen.getByText(/Prospective at UT Dallas/)).toBeInTheDocument();
    expect(screen.getByText("Self-reported")).toBeInTheDocument();
    expect(screen.queryByText(/Verified/)).toBeNull();
  });

  it("shows an unanswered question plainly, not like an error", () => {
    setup(<QuestionCard question={card({ answer_count: 0 })} />);
    const unanswered = screen.getByText("No answers yet");
    expect(unanswered.className).not.toMatch(/coral|destructive|warning/);
    expect(unanswered).toHaveClass("text-muted-foreground");
  });

  it("makes the whole card open the question, while author and university links stay separate", () => {
    setup(<QuestionCard question={card()} />);
    const title = screen.getByRole("link", { name: "How demanding is Computer Science at UT Dallas?" });
    expect(title).toHaveAttribute("href", "/questions/q1");
    expect(title.className).toMatch(/after:absolute/); // stretched over the card
    expect(title.closest("article")).toHaveClass("relative");
    // The other links sit above the stretched link, so they stay clickable on their own.
    expect(screen.getByRole("link", { name: "UT Dallas" })).toHaveClass("relative", "z-10");
    expect(screen.getByRole("link", { name: "Alex" }).closest("p")!.className).toMatch(/\[&_a\]:z-10/);
  });

  it("renders titles and excerpts as text, never HTML", () => {
    const { container } = setup(<QuestionCard question={card({ title: "<img src=x onerror=alert(1)> title", excerpt: "<script>x</script>" })} />);
    expect(screen.getByText("<img src=x onerror=alert(1)> title")).toBeInTheDocument();
    expect(container.querySelector("img, script")).toBeNull();
  });
});

describe("questions directory", () => {
  const page = (items: QuestionCardData[], total = items.length) => ok({ items, total, limit: 20, offset: 0 });

  it("asks the API for exactly what the URL says", async () => {
    searchParams = new URLSearchParams("q=workload&university=ut-dallas&category=academics&sort=helpful&unanswered=true&offset=20");
    const get = mockGet({
      "/api/v1/questions": () => ok({ items: [card()], total: 21, limit: 20, offset: 20 }),
      "/api/v1/universities/{slug}": () => ok(UTD),
    });
    setup(<QuestionsDirectory />, null);
    expect(await screen.findByText("21 questions")).toBeInTheDocument();
    const listCall = get.calls.find(([path]) => path === "/api/v1/questions")!;
    expect(listCall[1]?.params?.query).toEqual({
      q: "workload",
      university: "ut-dallas",
      category: ["academics"],
      sort: "helpful",
      unanswered: true,
      mine: undefined,
      limit: 20,
      offset: 20,
    });
    // Filtered to one university: the card doesn't repeat it, and Ask preselects it.
    expect(screen.queryByRole("link", { name: "UT Dallas" })).toBeNull();
    expect(screen.getAllByRole("link", { name: "Ask a question" })[0]).toHaveAttribute("href", "/questions/ask?university=ut-dallas");
  });

  it("keeps search and filters in the URL and starts again from the first page", async () => {
    searchParams = new URLSearchParams("offset=40");
    mockGet({ "/api/v1/questions": () => page([card()], 60) });
    const { user } = setup(<QuestionsDirectory />, null);
    await screen.findByText("60 questions");

    await user.type(screen.getByRole("searchbox", { name: "Search questions" }), "  housing costs  {Enter}");
    expect(replace).toHaveBeenLastCalledWith("/questions?q=housing+costs", { scroll: false });

    await user.click(screen.getByRole("combobox", { name: "Category" }));
    await user.click(screen.getByRole("option", { name: "Costs & financial aid" }));
    expect(replace).toHaveBeenLastCalledWith("/questions?category=financial_aid", { scroll: false });

    await user.click(screen.getByRole("checkbox", { name: "Unanswered only" }));
    expect(replace).toHaveBeenLastCalledWith("/questions?unanswered=true", { scroll: false });

    await user.click(screen.getByRole("combobox", { name: "Sort by" }));
    // "Best match" needs search words.
    expect(screen.queryByRole("option", { name: "Best match" })).toBeNull();
    await user.click(screen.getByRole("option", { name: "Most answered" }));
    expect(replace).toHaveBeenLastCalledWith("/questions?sort=answers", { scroll: false });
  });

  it("explains empty results and offers asking; failures can be retried", async () => {
    searchParams = new URLSearchParams("q=zzz");
    let fail = true;
    const get = mockGet({ "/api/v1/questions": () => (fail ? failure(500, "internal_error", "Server error") : page([])) });
    const { user } = setup(<QuestionsDirectory />, null);
    expect(await screen.findByText("Questions didn't load")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No questions match")).toBeInTheDocument();
    expect(get.calls.filter(([path]) => path === "/api/v1/questions")).toHaveLength(2);
  });
});

describe("question page", () => {
  it("is readable signed out, with counts but no voting, reporting or saving, and a sign-in prompt", async () => {
    // What the API sends signed-out visitors: no permissions.
    mockQuestion(detail({ viewer: undefined, answers: [answer({ author: { ...taylor, id: null, profile_visible: false }, viewer: undefined })] }));
    setup(<QuestionDetailView questionId="q1" />, null);
    expect(await screen.findByRole("heading", { level: 1, name: "How demanding is Computer Science at UT Dallas?" })).toBeInTheDocument();
    expect(screen.getByText("Heavy in the second year, but the tutoring center helps.")).toBeInTheDocument();
    expect(screen.getByText(/aren't official information from the university/)).toBeInTheDocument();
    expect(screen.getByText("2 helpful votes")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Helpful/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Report/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Save question/ })).toBeNull();
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login?next=%2Fquestions%2Fq1");
    expect(screen.queryByRole("link", { name: "Taylor" })).toBeNull();
  });

  it("says when a question isn't available instead of showing an error", async () => {
    mockQuestion(() => failure(404, "not_found", "Not found"));
    setup(<QuestionDetailView questionId="q1" />, null);
    expect(await screen.findByText("This question isn't available")).toBeInTheDocument();
  });

  it("votes and unvotes with the server's count, and keeps the state when a vote fails", async () => {
    mockQuestion(detail());
    let next: unknown = ok({ answer_id: "a1", helpful_count: 3, voted: true });
    const post = vi.spyOn(api, "POST").mockImplementation(() => next as never);
    const del = vi.spyOn(api, "DELETE").mockImplementation(() => ok({ answer_id: "a1", helpful_count: 2, voted: false }));
    const { user } = setup(<QuestionDetailView questionId="q1" />);
    const helpful = await screen.findByRole("button", { name: /^Helpful · 2/ });
    expect(helpful).toHaveAttribute("aria-pressed", "false");

    await user.click(helpful);
    await waitFor(() => expect(helpful).toHaveAttribute("aria-pressed", "true"));
    expect(helpful).toHaveAccessibleName("Helpful · 3, you voted (press to remove your vote)");
    expect(post).toHaveBeenCalledWith("/api/v1/answers/{answer_id}/vote", { params: { path: { answer_id: "a1" } } });

    await user.click(helpful);
    await waitFor(() => expect(helpful).toHaveAttribute("aria-pressed", "false"));
    expect(helpful).toHaveAccessibleName("Helpful · 2");
    expect(del).toHaveBeenCalledOnce();

    next = failure(429, "rate_limited", "Too many votes. Try again later.");
    await user.click(helpful);
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(helpful).toHaveAttribute("aria-pressed", "false");
    expect(helpful).toHaveAccessibleName("Helpful · 2");
  });

  it("lets the asker accept an answer and take the acceptance back", async () => {
    mockQuestion(
      detail({
        author: { ...alex, id: "me" },
        viewer: { is_author: true, is_saved: false, can_answer: true, can_edit: true },
        answers: [answer({ viewer: { is_author: false, voted: false, can_vote: true, can_edit: false, can_accept: true } })],
      }),
    );
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok({ question_id: "q1", accepted_answer_id: "a1" }));
    const del = vi.spyOn(api, "DELETE").mockImplementation(() => ok({ question_id: "q1", accepted_answer_id: null }));
    const { user } = setup(<QuestionDetailView questionId="q1" />);
    // The asker can't report their own question.
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("button", { name: "Report question" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Accept this answer" }));
    expect(await screen.findByText("Accepted by the person who asked")).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/v1/answers/{answer_id}/accept", { params: { path: { answer_id: "a1" } } });

    await user.click(screen.getByRole("button", { name: "Remove acceptance" }));
    await waitFor(() => expect(screen.queryByText("Accepted by the person who asked")).toBeNull());
    expect(del).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", { name: "Accept this answer" })).toBeInTheDocument();
  });

  it("hides voting, accepting and reporting on your own answer, and offers edit and delete", async () => {
    mockQuestion(
      detail({ answers: [answer({ author: { ...taylor, id: "me" }, viewer: { is_author: true, voted: false, can_vote: false, can_edit: true, can_accept: false } })] }),
    );
    const patch = vi.spyOn(api, "PATCH").mockImplementation(() => ok(answer({ body: "Updated: still heavy.", edited_at: "2026-10-21T09:00:00Z" })));
    const { user } = setup(<QuestionDetailView questionId="q1" />);
    const item = await screen.findByRole("article", { name: "Answer by Taylor" });
    expect(within(item).queryByRole("button", { name: /Helpful/ })).toBeNull();
    expect(within(item).queryByRole("button", { name: /Report/ })).toBeNull();
    expect(within(item).queryByRole("button", { name: /Accept/ })).toBeNull();
    expect(within(item).getByRole("button", { name: "Delete your answer" })).toBeInTheDocument();

    await user.click(within(item).getByRole("button", { name: "Edit your answer" }));
    const box = within(item).getByRole("textbox", { name: "Edit your answer" });
    await user.clear(box);
    await user.type(box, "Updated: still heavy.");
    await user.click(within(item).getByRole("button", { name: "Save" }));
    expect(await within(item).findByText("Updated: still heavy.")).toBeInTheDocument();
    expect(patch).toHaveBeenCalledWith("/api/v1/answers/{answer_id}", { params: { path: { answer_id: "a1" } }, body: { body: "Updated: still heavy." } });
  });

  it("posts an answer only once it's stored, keeps the text on failure, and focuses the new answer", async () => {
    mockQuestion(detail());
    const post = vi
      .spyOn(api, "POST")
      .mockImplementationOnce(() => failure(503, "service_unavailable", "Try again in a moment."))
      .mockImplementationOnce(() =>
        ok(answer({ id: "a2", body: "It's manageable with good planning.", author: { ...alex, id: "me", display_name: "Me" }, helpful_count: 0 }), 201),
      );
    const { user } = setup(<QuestionDetailView questionId="q1" />);
    const box = await screen.findByRole("textbox", { name: "Your answer" });
    // Defaults to the member's privacy preference.
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Show my public affiliation with UT Dallas on this answer" })).toBeChecked());

    await user.click(screen.getByRole("button", { name: "Post answer" }));
    expect(screen.getByText("Write your answer first.")).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();

    await user.type(box, "  It's manageable with good planning.  ");
    await user.click(screen.getByRole("button", { name: "Post answer" }));
    expect(await screen.findByText("Something went wrong on our side. Please try again in a moment.")).toBeInTheDocument();
    expect(box).toHaveValue("  It's manageable with good planning.  ");
    expect(screen.queryByRole("article", { name: "Answer by Me" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Post answer" }));
    const posted = await screen.findByRole("article", { name: "Answer by Me" });
    expect(post).toHaveBeenLastCalledWith("/api/v1/questions/{question_id}/answers", {
      params: { path: { question_id: "q1" } },
      body: { body: "It's manageable with good planning.", share_academic_context: true },
    });
    expect(box).toHaveValue("");
    expect(screen.getByRole("heading", { name: "2 answers" })).toBeInTheDocument();
    await waitFor(() => expect(posted).toHaveFocus());
  });

  it("explains why the composer is missing: unconfirmed email, or a hidden question", async () => {
    mockQuestion(detail({ viewer: { is_author: false, is_saved: false, can_answer: false, can_edit: false } }));
    setup(<QuestionDetailView questionId="q1" />, { email_verified: false });
    expect(await screen.findByText("Confirm your email address to answer questions.")).toBeInTheDocument();
  });

  it("shows the author their own hidden question with its status and no composer", async () => {
    mockQuestion(detail({ status: "hidden", answers: [], answer_count: 0, viewer: { is_author: true, is_saved: false, can_answer: false, can_edit: false } }));
    setup(<QuestionDetailView questionId="q1" />);
    expect(await screen.findByText("Hidden by moderators")).toBeInTheDocument();
    expect(screen.getByText("This question is hidden by moderators, so it can't be answered.")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Your answer" })).toBeNull();
  });

  it("saves and unsaves a question", async () => {
    mockQuestion(detail());
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok(undefined, 204));
    const { user } = setup(<QuestionDetailView questionId="q1" />);
    const save = await screen.findByRole("button", { name: "Save question" });
    expect(save).toHaveAttribute("aria-pressed", "false");
    await user.click(save);
    await waitFor(() => expect(save).toHaveAttribute("aria-pressed", "true"));
    expect(save).toHaveAccessibleName("Saved");
    expect(post).toHaveBeenCalledWith("/api/v1/questions/{question_id}/save", { params: { path: { question_id: "q1" } } });
  });

  it("validates edits to your question and deletes it after confirmation", async () => {
    mockQuestion(detail({ viewer: { is_author: true, is_saved: false, can_answer: true, can_edit: true } }));
    const patch = vi
      .spyOn(api, "PATCH")
      .mockImplementation(() => ok(detail({ title: "How hard is CS at UT Dallas, really?", viewer: { is_author: true, is_saved: false, can_answer: true, can_edit: true } })));
    const del = vi.spyOn(api, "DELETE").mockImplementation(() => ok(undefined, 204));
    const { user } = setup(<QuestionDetailView questionId="q1" />);
    await user.click(await screen.findByRole("button", { name: "Edit question" }));
    const title = screen.getByRole("textbox", { name: "Title" });
    await user.clear(title);
    await user.type(title, "Too short");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(screen.getByText("Use at least 10 characters.")).toBeInTheDocument();
    expect(patch).not.toHaveBeenCalled();

    await user.clear(title);
    await user.type(title, "How hard is CS at UT Dallas, really?");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("heading", { level: 1, name: "How hard is CS at UT Dallas, really?" })).toBeInTheDocument();
    expect(patch).toHaveBeenCalledWith("/api/v1/questions/{question_id}", {
      params: { path: { question_id: "q1" } },
      body: { title: "How hard is CS at UT Dallas, really?", body: detail().body, category: "academics" },
    });

    await user.click(screen.getByRole("button", { name: "Delete question" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Delete your question?" });
    await user.click(within(dialog).getByRole("button", { name: "Delete question" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/questions"));
    expect(del).toHaveBeenCalledWith("/api/v1/questions/{question_id}", { params: { path: { question_id: "q1" } } });
  });

  it("reports an answer with only that answer shown, privately and without offering a block", async () => {
    mockQuestion(detail());
    let next: unknown = ok({ id: "r1", created_at: "2026-10-21T10:00:00Z" }, 201);
    const post = vi.spyOn(api, "POST").mockImplementation(() => next as never);
    const { user } = setup(<QuestionDetailView questionId="q1" />);
    await user.click(await screen.findByRole("button", { name: "Report this answer" }));
    const dialog = await screen.findByRole("dialog", { name: "Report this answer" });
    expect(within(dialog).getByText("Heavy in the second year, but the tutoring center helps.")).toBeInTheDocument();
    expect(within(dialog).getByText(/Taylor isn't told who reported them/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("combobox", { name: "What's wrong?" }));
    await user.click(screen.getByRole("option", { name: "Harassment or bullying" }));
    await user.click(within(dialog).getByRole("button", { name: "Send report" }));
    expect(await screen.findByRole("heading", { name: "Thanks, we received your report" })).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/v1/reports", {
      body: { target_type: "answer", target_id: "a1", reason: "harassment", details: null },
    });
    expect(screen.queryByRole("button", { name: /Block/ })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Done" }));
    next = failure(409, "report_already_open", "You already reported this.");
    await user.click(screen.getByRole("button", { name: "Report this answer" }));
    const again = await screen.findByRole("dialog", { name: "Report this answer" });
    await user.click(within(again).getByRole("combobox", { name: "What's wrong?" }));
    await user.click(screen.getByRole("option", { name: "Harassment or bullying" }));
    await user.click(within(again).getByRole("button", { name: "Send report" }));
    expect(await screen.findByRole("heading", { name: "You've already reported this answer" })).toBeInTheDocument();
  });
});

describe("asking a question", () => {
  function mockAsk() {
    searchParams = new URLSearchParams("university=ut-dallas");
    return mockGet({
      "/api/v1/universities/{slug}": () => ok(UTD),
      "/api/v1/preferences": () => ok({ ...preferences, show_academic_context: false }),
    });
  }

  async function fill(user: ReturnType<typeof userEvent.setup>) {
    await user.click(screen.getByRole("combobox", { name: "Category" }));
    await user.click(screen.getByRole("option", { name: "Academics" }));
    await user.type(screen.getByRole("textbox", { name: "Question" }), "How demanding is Computer Science at UT Dallas?");
    await user.type(screen.getByRole("textbox", { name: "Details" }), "I'm comparing programs and want to know the weekly workload.");
  }

  it("validates every field without sending, then posts and opens the new question", async () => {
    mockAsk();
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok(detail({ id: "q9" }), 201));
    const { user } = setup(<AskQuestionForm />);
    // Preselected from the university page link.
    expect(await screen.findByText("The University of Texas at Dallas")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Post question" }));
    expect(screen.getByText("Choose a category.")).toBeInTheDocument();
    expect(screen.getByText("Write a title of at least 10 characters.")).toBeInTheDocument();
    expect(screen.getByText("Add a few details (at least 20 characters).")).toBeInTheDocument();
    expect(screen.queryByText("Choose the university your question is about.")).toBeNull();
    expect(post).not.toHaveBeenCalled();

    await fill(user);
    expect(screen.getByRole("checkbox", { name: /Show my public affiliation/ })).not.toBeChecked();
    await user.click(screen.getByRole("button", { name: "Post question" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/questions/q9"));
    // The author comes from the session, never from the form.
    expect(post).toHaveBeenCalledWith("/api/v1/questions", {
      body: {
        university_id: "uni1",
        category: "academics",
        title: "How demanding is Computer Science at UT Dallas?",
        body: "I'm comparing programs and want to know the weekly workload.",
        share_academic_context: false,
      },
    });
  });

  it("links to the existing question on a duplicate and keeps what was typed", async () => {
    mockAsk();
    vi.spyOn(api, "POST").mockImplementation(() =>
      failure(409, "duplicate_question", "You just asked this question.", { question_id: "q1" }),
    );
    const { user } = setup(<AskQuestionForm />);
    await screen.findByText("The University of Texas at Dallas");
    await fill(user);
    await user.click(screen.getByRole("button", { name: "Post question" }));
    expect(await screen.findByRole("link", { name: "Open your question" })).toHaveAttribute("href", "/questions/q1");
    expect(screen.getByRole("textbox", { name: "Question" })).toHaveValue("How demanding is Computer Science at UT Dallas?");
    expect(push).not.toHaveBeenCalled();
  });
});

describe("university and profile sections", () => {
  const university = { ...UTD, city: "Richardson", state: "TX" } as unknown as UniversityDetail;

  it("lists a university's recent questions with links to all of them and to ask", async () => {
    const get = mockGet({ "/api/v1/questions": () => ok({ items: [card(), card({ id: "q2", category: "housing", title: "Is on-campus housing worth it?" })], total: 7, limit: 5, offset: 0 }) });
    setup(<UniversityQuestions university={university} />, null);
    expect(await screen.findByRole("link", { name: "View all 7 questions" })).toHaveAttribute("href", "/questions?university=ut-dallas");
    expect(screen.getByRole("link", { name: "Ask a question" })).toHaveAttribute("href", "/questions/ask?university=ut-dallas");
    expect(screen.getByRole("link", { name: "Housing" })).toHaveAttribute("href", "/questions?university=ut-dallas&category=housing");
    expect(get.calls[0][1]?.params?.query).toMatchObject({ university: "ut-dallas", limit: 5, sort: "newest" });
    expect(screen.getByText(/aren't official university/)).toBeInTheDocument();
  });

  it("invites the first question when there are none", async () => {
    mockGet({ "/api/v1/questions": () => ok({ items: [], total: 0, limit: 5, offset: 0 }) });
    setup(<UniversityQuestions university={university} />, null);
    expect(await screen.findByText("No questions about UT Dallas yet")).toBeInTheDocument();
  });

  it("shows a member's public contributions, and nothing for someone without any", async () => {
    mockGet({
      "/api/v1/profiles/{user_id}/contributions": ({ params } = {}) =>
        params?.path?.user_id === "u2"
          ? ok({
              questions: 1,
              answers: 2,
              accepted_answers: 1,
              helpful_votes: 4,
              recent_questions: [card()],
              recent_answers: [
                { id: "a1", question_id: "q1", question_title: "How demanding is Computer Science at UT Dallas?", university: UTD, excerpt: "Heavy", is_accepted: true, helpful_count: 4, created_at: "2026-10-20T11:00:00Z" },
              ],
            })
          : ok({ questions: 0, answers: 0, accepted_answers: 0, helpful_votes: 0, recent_questions: [], recent_answers: [] }),
    });
    const { rerender } = setup(<ContributionsCard userId="u2" name="Taylor" />);
    expect(await screen.findByText("Taylor's public contributions.")).toBeInTheDocument();
    expect(screen.getByText("4").closest("dd")).toHaveTextContent("4 helpful votes");
    const links = screen.getAllByRole("link", { name: "How demanding is Computer Science at UT Dallas?" });
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/questions/q1", "/questions/q1#answer-a1"]);
    expect(screen.getByText("Accepted")).toBeInTheDocument();

    rerender(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ContributionsCard userId="u3" name="Sam" />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(screen.queryByText(/contributions/)).toBeNull());
    expect(screen.queryByText("Questions & answers")).toBeNull();
  });
});

describe("moderating a reported post", () => {
  const staff = { id: "s1", display_name: "Mo Staff", role: "moderator", status: "active", deleted: false, is_demo: false };

  function report(content: Record<string, unknown> | null) {
    return {
      id: "r1",
      target_type: "answer",
      target_id: "a1",
      reason: "harassment",
      status: "open",
      reporter: { id: "u1", display_name: "Alex", status: "active", deleted: false, is_demo: false },
      target_user: { id: "u2", display_name: "Taylor", status: "active", deleted: false, is_demo: false },
      note_count: 0,
      created_at: "2026-10-21T10:00:00Z",
      updated_at: "2026-10-21T10:00:00Z",
      details: null,
      evidence: {
        kind: "answer",
        answer: { id: "a1", body: "Original answer text", question_id: "q1", question_title: "How demanding is CS?" },
        captured_at: "2026-10-21T10:00:00Z",
      },
      content,
      notes: [],
      actions: [],
      target_history: [],
      target_open_reports: 1,
      target_total_reports: 1,
    };
  }

  it("shows the snapshot and current state, and hides the post with a staff-only reason", async () => {
    let current = report({ content_type: "answer", id: "a1", question_id: "q1", status: "visible", deleted: false, is_accepted: true });
    mockGet({ "/api/v1/admin/reports/{report_id}": () => ok(current) });
    const post = vi.spyOn(api, "POST").mockImplementation(() => {
      current = report({ content_type: "answer", id: "a1", question_id: "q1", status: "hidden", deleted: false, is_accepted: false });
      return ok({ id: "m1", action: "content_hidden", target_type: "answer", target_id: "a1", moderator: staff, created_at: "2026-10-21T10:05:00Z" }, 201);
    });
    const { user } = setup(<ReportDetailView reportId="r1" />, { id: "s1", role: "moderator" });
    expect(await screen.findByText("Original answer text")).toBeInTheDocument();
    expect(screen.getByText("Public answer")).toBeInTheDocument();
    expect(screen.getByText("Post author")).toBeInTheDocument();
    expect(screen.getByText(/Visible · accepted answer/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the post" })).toHaveAttribute("href", "/questions/q1#answer-a1");

    await user.click(screen.getByRole("button", { name: "Hide post" }));
    const confirm = screen.getByRole("button", { name: "Confirm" });
    expect(confirm).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "Reason for hiding (staff only)" }), "Personal attack");
    await user.click(confirm);
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/admin/content/{content_type}/{content_id}/actions", {
        params: { path: { content_type: "answer", content_id: "a1" } },
        body: { action: "hide", reason: "Personal attack", report_id: "r1" },
      }),
    );
    expect(await screen.findByText(/Hidden by moderators/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Restore post" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open the post" })).toBeNull();
  });

  it("offers no content actions once the author deleted the post", async () => {
    mockGet({
      "/api/v1/admin/reports/{report_id}": () =>
        ok(report({ content_type: "answer", id: "a1", question_id: "q1", status: "visible", deleted: true, is_accepted: false })),
    });
    setup(<ReportDetailView reportId="r1" />, { id: "s1", role: "moderator" });
    expect(await screen.findByText(/Deleted by its author/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /post$/ })).toBeNull();
  });
});

describe("question page: who answered", () => {
  it("shows the full verification on answers (domain and date), and just 'Self-reported' otherwise", async () => {
    const riley: PublicAuthor = {
      ...taylor,
      id: "u3",
      display_name: "Riley",
      academic_context: { ...taylor.academic_context!, verified: false, verified_domain: null, verified_at: null },
    };
    mockQuestion(detail({ answer_count: 2, answers: [answer(), answer({ id: "a2", author: riley })] }));
    setup(<QuestionDetailView questionId="q1" />);
    expect(await screen.findByText("Verified utdallas.edu email · Sep 2026")).toBeInTheDocument();
    expect(screen.getByText("Self-reported")).toBeInTheDocument();
    expect(screen.queryByText("Verified email")).toBeNull(); // the short form is for lists only
  });
});
