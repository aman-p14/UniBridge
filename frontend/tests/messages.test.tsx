import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { ConversationList } from "@/components/messages/conversation-list";
import { ConversationView } from "@/components/messages/conversation-view";
import { MessageButton } from "@/components/messages/message-button";
import { UnreadMessagesBadge } from "@/components/messages/unread-badge";
import { TooltipProvider } from "@/components/ui/tooltip";
import { mergeMessages, newClientMessageId, type Thread } from "@/hooks/use-messages";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ConversationDetail, ConversationSummary, MessageOut } from "@/lib/api/types";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/messages",
  useSearchParams: () => new URLSearchParams(),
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

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

function setup(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(qk.me, { id: "me", role: "user", status: "active", email_verified: true });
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

function failure(status: number, code: string, message: string) {
  return Promise.resolve({ error: { error: { code, message } }, response: new Response(null, { status }) }) as never;
}

const taylor = { id: "u2", display_name: "Taylor", headline: "CS at UT Dallas", is_demo: false, masked: false, affiliation: null };

function conversation(overrides: Partial<ConversationDetail> = {}): ConversationDetail {
  return {
    id: "c1",
    other_user: taylor,
    last_message: null,
    last_message_at: "2026-10-20T10:00:00Z",
    unread_count: 0,
    can_send: true,
    cannot_send_reason: null,
    last_message_seq: 2,
    last_read_seq: 2,
    context: null,
    created_at: "2026-10-19T10:00:00Z",
    ...overrides,
  };
}

function message(seq: number, overrides: Partial<MessageOut> = {}): MessageOut {
  const mine = seq % 2 === 0;
  return {
    id: `m${seq}`,
    conversation_id: "c1",
    seq,
    sender_id: mine ? "me" : "u2",
    is_mine: mine,
    body: `Message ${seq}`,
    created_at: `2026-10-20T10:0${seq}:00Z`,
    client_message_id: mine ? `client-${seq}` : null,
    ...overrides,
  };
}

type Init = { params?: { query?: Record<string, unknown> } };

/** GET by path: the conversation detail and its messages (`pages` answers in order). */
function mockConversation(detail: ConversationDetail, pages: Array<{ items: MessageOut[]; has_more?: boolean }>) {
  const calls: Array<Record<string, unknown> | undefined> = [];
  let index = 0;
  const get = vi.spyOn(api, "GET").mockImplementation(((path: string, init?: Init) => {
    if (path === "/api/v1/conversations/{conversation_id}") return ok(detail);
    if (path === "/api/v1/conversations/{conversation_id}/messages") {
      calls.push(init?.params?.query);
      const page = pages[Math.min(index, pages.length - 1)];
      index += 1;
      return ok({ items: page.items, has_more: page.has_more ?? false, next_cursor: null });
    }
    throw new Error(`unexpected GET ${path}`);
  }) as never);
  return { get, calls };
}

describe("message merging and ids", () => {
  it("keeps one copy per seq, in order, whatever arrives twice or late", () => {
    const merged = mergeMessages([message(1), message(2)], [message(3), message(2, { body: "retry" }), message(1)]);
    expect(merged.map((m) => m.seq)).toEqual([1, 2, 3]);
    const current = [message(1)];
    expect(mergeMessages(current, [])).toBe(current);
  });

  it("generates RFC 4122 v4 ids, also without crypto.randomUUID", () => {
    expect(newClientMessageId()).toMatch(UUID);
    const original = crypto.randomUUID;
    Object.defineProperty(crypto, "randomUUID", { value: undefined, configurable: true });
    try {
      expect(newClientMessageId()).toMatch(UUID);
    } finally {
      Object.defineProperty(crypto, "randomUUID", { value: original, configurable: true });
    }
  });
});

describe("conversation view", () => {
  it("names the conversation, tells sent from received and renders text, never HTML", async () => {
    mockConversation(conversation(), [{ items: [message(1, { body: "<b>bold?</b> & <script>x</script>" }), message(2)] }]);
    vi.spyOn(api, "POST").mockImplementation(() => ok({ last_read_seq: 2, unread_count: 0 }));
    const { container } = setup(<ConversationView conversationId="c1" />);
    expect(await screen.findByRole("heading", { name: "Conversation with Taylor" })).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "Messages with Taylor" });
    expect(within(list).getByText("<b>bold?</b> & <script>x</script>")).toBeInTheDocument();
    expect(container.querySelector("b, script")).toBeNull();
    expect(within(list).getByText(/^You:/).parentElement).toHaveTextContent("You: Message 2");
    expect(within(list).getByText(/^Taylor:/).parentElement).toHaveTextContent("Taylor: <b>bold?</b> & <script>x</script>");
    expect(screen.getByRole("link", { name: "Taylor" })).toHaveAttribute("href", "/students/u2");
  });

  it("sends on Enter with an idempotency key, keeps Shift+Enter for new lines, and clears after storing", async () => {
    mockConversation(conversation(), [{ items: [message(1)] }]);
    const post = vi.spyOn(api, "POST").mockImplementation(((path: string, init: { body: { body: string; client_message_id: string } }) => {
      if (path.endsWith("/read")) return ok({ last_read_seq: 1, unread_count: 0 });
      return ok(message(2, { body: init.body.body, client_message_id: init.body.client_message_id }), 201);
    }) as never);
    const { user } = setup(<ConversationView conversationId="c1" />);
    const box = await screen.findByRole("textbox", { name: "Message Taylor" });
    const send = screen.getByRole("button", { name: "Send message" });
    expect(send).toBeDisabled();
    await user.type(box, "   ");
    expect(send).toBeDisabled(); // blank never sends

    await user.clear(box);
    await user.type(box, "First line{Shift>}{Enter}{/Shift}second line");
    expect(box).toHaveValue("First line\nsecond line");
    expect(post).not.toHaveBeenCalledWith("/api/v1/conversations/{conversation_id}/messages", expect.anything());
    await user.type(box, "  {Enter}");
    await waitFor(() => expect(box).toHaveValue(""));
    const calls = post.mock.calls as unknown as Array<[string, { body: { body: string; client_message_id: string } }]>;
    const sent = calls.find(([path]) => path.endsWith("/messages"));
    expect(sent?.[1]).toMatchObject({ params: { path: { conversation_id: "c1" } }, body: { body: "First line\nsecond line" } });
    expect(sent?.[1].body.client_message_id).toMatch(UUID);
    expect(await screen.findByText(/First line\s+second line/)).toBeInTheDocument();
  });

  it("keeps the draft after a failure and retries with the same key (no duplicate on the server)", async () => {
    mockConversation(conversation(), [{ items: [] }]);
    const keys: string[] = [];
    let attempt = 0;
    vi.spyOn(api, "POST").mockImplementation(((path: string, init: { body: { client_message_id: string } }) => {
      if (path.endsWith("/read")) return ok({ last_read_seq: 0, unread_count: 0 });
      keys.push(init.body.client_message_id);
      attempt += 1;
      if (attempt === 1) return Promise.reject(new TypeError("Failed to fetch"));
      return ok(message(2, { body: "Are you free?" }), 201);
    }) as never);
    const { user } = setup(<ConversationView conversationId="c1" />);
    const box = await screen.findByRole("textbox", { name: "Message Taylor" });
    await user.type(box, "Are you free?{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("won't be sent twice");
    expect(box).toHaveValue("Are you free?");
    await user.click(screen.getByRole("button", { name: "Send message" }));
    await waitFor(() => expect(box).toHaveValue(""));
    expect(keys).toHaveLength(2);
    expect(keys[1]).toBe(keys[0]);
  });

  it("switches to read-only with an explanation when a send is refused", async () => {
    const { get } = mockConversation(conversation(), [{ items: [message(1)] }]);
    let detailCalls = 0;
    get.mockImplementation(((path: string) => {
      if (path.endsWith("/messages")) return ok({ items: [message(1)], has_more: false, next_cursor: null });
      detailCalls += 1; // the connection is removed after the first load
      return ok(detailCalls === 1 ? conversation() : conversation({ can_send: false, cannot_send_reason: "not_connected" }));
    }) as never);
    vi.spyOn(api, "POST").mockImplementation(((path: string) => {
      if (path.endsWith("/read")) return ok({ last_read_seq: 1, unread_count: 0 });
      return failure(409, "not_connected", "You can't send messages here anymore because you're no longer connected.");
    }) as never);
    const { user } = setup(<ConversationView conversationId="c1" />);
    await user.type(await screen.findByRole("textbox", { name: "Message Taylor" }), "Hello?{Enter}");
    // The refusal refreshes the conversation, and the composer gives way to the explanation.
    expect(await screen.findByRole("note")).toHaveTextContent("You're no longer connected");
    expect(screen.queryByRole("textbox", { name: "Message Taylor" })).not.toBeInTheDocument();
  });

  it("shows unavailable conversations read-only, masked, with reporting still possible", async () => {
    const masked = { id: "u2", display_name: "UniBridge member", headline: null, is_demo: false, masked: true, affiliation: null };
    mockConversation(conversation({ other_user: masked, can_send: false, cannot_send_reason: "unavailable" }), [{ items: [message(1)] }]);
    vi.spyOn(api, "POST").mockImplementation(() => ok({ last_read_seq: 1, unread_count: 0 }));
    setup(<ConversationView conversationId="c1" />);
    expect(await screen.findByRole("note")).toHaveTextContent("This conversation is unavailable");
    expect(screen.queryByRole("link", { name: "UniBridge member" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /More actions/ })).not.toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Report this message" })).toBeInTheDocument();
  });

  it("loads older history on demand with before_seq and marks the newest message read", async () => {
    const { calls } = mockConversation(conversation({ last_read_seq: 4 }), [
      { items: [message(5), message(6)], has_more: true },
      { items: [message(3), message(4)], has_more: false },
    ]);
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok({ last_read_seq: 6, unread_count: 0 }));
    const { user } = setup(<ConversationView conversationId="c1" />);
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/conversations/{conversation_id}/read", {
        params: { path: { conversation_id: "c1" } },
        body: { up_to_seq: 6 },
      }),
    );
    expect(screen.getByText("New messages")).toBeInTheDocument(); // before message 5 (unread at open)
    await user.click(screen.getByRole("button", { name: "Load earlier messages" }));
    expect(await screen.findByText("Message 3", { exact: false })).toBeInTheDocument();
    expect(calls.at(-1)).toEqual({ before_seq: 5, limit: 30 });
    const list = screen.getByRole("list", { name: "Messages with Taylor" });
    expect(within(list).getAllByText(/Message \d/).map((node) => node.textContent)).toEqual([
      "Taylor: Message 3",
      "You: Message 4",
      "Taylor: Message 5",
      "You: Message 6",
    ]);
    expect(screen.queryByRole("button", { name: "Load earlier messages" })).not.toBeInTheDocument();
  });

  it("refreshes the unread badge (and notifications) once the conversation is read", async () => {
    let read = false;
    const get = vi.spyOn(api, "GET").mockImplementation(((path: string) => {
      if (path === "/api/v1/conversations/unread-count") {
        return ok(read ? { unread_conversations: 0, unread_messages: 0 } : { unread_conversations: 1, unread_messages: 2 });
      }
      if (path === "/api/v1/conversations/{conversation_id}") return ok(conversation({ last_read_seq: 0, unread_count: 2 }));
      if (path.endsWith("/messages")) return ok({ items: [message(1), message(3)], has_more: false, next_cursor: null });
      throw new Error(`unexpected GET ${path}`);
    }) as never);
    const post = vi.spyOn(api, "POST").mockImplementation(() => {
      read = true;
      return ok({ last_read_seq: 3, unread_count: 0 });
    });
    const { client } = setup(
      <>
        <UnreadMessagesBadge />
        <ConversationView conversationId="c1" />
      </>,
    );
    const invalidate = vi.spyOn(client, "invalidateQueries");
    expect(await screen.findByText(", 2 unread messages")).toBeInTheDocument();
    await waitFor(() => expect(post).toHaveBeenCalledWith("/api/v1/conversations/{conversation_id}/read", expect.anything()));
    await waitFor(() => expect(screen.queryByText(", 2 unread messages")).not.toBeInTheDocument());
    const paths = (get.mock.calls as unknown as Array<[string]>).map(([path]) => path);
    expect(paths.filter((path) => path === "/api/v1/conversations/unread-count").length).toBeGreaterThanOrEqual(2);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: qk.notifications.all }); // the bell refreshes too
  });

  it("reports one received message, only with consent, through the existing report endpoint", async () => {
    mockConversation(conversation(), [{ items: [message(1, { body: "Something abusive" }), message(2)] }]);
    const post = vi.spyOn(api, "POST").mockImplementation(((path: string) =>
      path === "/api/v1/reports" ? ok({ id: "r1", created_at: "2026-10-20T10:00:00Z" }, 201) : ok({ last_read_seq: 2, unread_count: 0 })) as never);
    const { user } = setup(<ConversationView conversationId="c1" />);
    const reportButtons = await screen.findAllByRole("button", { name: "Report this message" });
    expect(reportButtons).toHaveLength(1); // your own messages can't be reported
    await user.click(reportButtons[0]);
    const dialog = await screen.findByRole("dialog", { name: "Report a message from Taylor" });
    expect(within(dialog).getByText("Something abusive")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("combobox", { name: "What's wrong?" }));
    await user.click(screen.getByRole("option", { name: "Harassment or bullying" }));
    await user.click(within(dialog).getByRole("button", { name: "Send report" }));
    expect(within(dialog).getByText("Confirm that we may show this message to moderators.")).toBeInTheDocument();
    expect(post).not.toHaveBeenCalledWith("/api/v1/reports", expect.anything());
    await user.click(within(dialog).getByRole("checkbox", { name: "Share this message with UniBridge moderators" }));
    await user.click(within(dialog).getByRole("button", { name: "Send report" }));
    expect(await screen.findByRole("heading", { name: "Thanks, we received your report" })).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/v1/reports", {
      body: {
        target_type: "conversation",
        target_id: "c1",
        reason: "harassment",
        details: null,
        message_ids: ["m1"],
        share_messages: true,
      },
    });
  });

  it("says when a conversation doesn't exist or isn't yours", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => failure(404, "not_found", "We couldn't find that conversation."));
    setup(<ConversationView conversationId="nope" />);
    expect(await screen.findByText("We couldn't find that conversation")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "All conversations" })).toHaveAttribute("href", "/messages");
  });
});

describe("inbox", () => {
  const row = (overrides: Partial<ConversationSummary>): ConversationSummary => ({
    id: "c1",
    other_user: taylor,
    last_message: { seq: 3, preview: "See you there", is_mine: false, created_at: "2026-10-20T10:00:00Z" },
    last_message_at: "2026-10-20T10:00:00Z",
    unread_count: 0,
    can_send: true,
    cannot_send_reason: null,
    ...overrides,
  });

  it("lists conversations with previews, unread counts and the open one marked", async () => {
    vi.spyOn(api, "GET").mockImplementation(() =>
      ok({
        items: [
          row({ id: "c1", unread_count: 2 }),
          row({
            id: "c2",
            other_user: { ...taylor, id: "u3", display_name: "UniBridge member", masked: true },
            last_message: { seq: 1, preview: "Thanks!", is_mine: true, created_at: "2026-10-19T10:00:00Z" },
          }),
        ],
        has_more: false,
        next_cursor: null,
      }),
    );
    setup(<ConversationList selectedId="c2" />);
    const first = await screen.findByRole("link", { name: /Taylor/ });
    expect(first).toHaveAttribute("href", "/messages/c1");
    expect(first).toHaveTextContent("See you there");
    expect(within(first).getByText("2 unread messages")).toBeInTheDocument();
    const second = screen.getByRole("link", { name: /UniBridge member/ });
    expect(second).toHaveTextContent("You: Thanks!");
    expect(second).toHaveAttribute("aria-current", "page");
  });

  it("has empty, search-empty and error states", async () => {
    const get = vi.spyOn(api, "GET").mockImplementation(() => ok({ items: [], has_more: false, next_cursor: null }));
    const { user, unmount } = setup(<ConversationList selectedId={null} />);
    expect(await screen.findByText("No conversations yet")).toBeInTheDocument();
    await user.type(screen.getByRole("searchbox", { name: "Search conversations" }), "Zed");
    expect(await screen.findByText("No conversations match")).toBeInTheDocument();
    await waitFor(() =>
      expect(get).toHaveBeenLastCalledWith("/api/v1/conversations", { params: { query: { q: "Zed", cursor: undefined, limit: 20 } } }),
    );
    unmount();
    vi.spyOn(api, "GET").mockImplementation(() => failure(500, "internal_error", "boom"));
    setup(<ConversationList selectedId={null} />);
    expect(await screen.findByText("Your conversations didn't load")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows the unread badge with a readable count", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok({ unread_conversations: 2, unread_messages: 3 }));
    setup(<UnreadMessagesBadge />);
    expect(await screen.findByText("3")).toBeInTheDocument();
    expect(screen.getByText(", 3 unread messages")).toBeInTheDocument();
  });
});

describe("message button", () => {
  it("links to a known conversation, or opens one first and then navigates", async () => {
    const { user, unmount } = setup(<MessageButton userId="u2" name="Taylor" conversationId="c1" />);
    expect(screen.getByRole("link", { name: "Message Taylor" })).toHaveAttribute("href", "/messages/c1");
    unmount();
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok(conversation({ id: "c9" })));
    const second = setup(<MessageButton userId="u2" name="Taylor" />);
    await second.user.click(screen.getByRole("button", { name: "Message Taylor" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/messages/c9"));
    expect(post).toHaveBeenCalledWith("/api/v1/conversations", { body: { user_id: "u2" } });
    expect(user).toBeDefined();
  });
});

describe("conversation view: who you're talking to, and updates everyone can follow", () => {
  const verified = {
    university_id: "uni1",
    university_name: "The University of Texas at Dallas",
    university_short_name: "UT Dallas",
    university_slug: "ut-dallas",
    relationship: "enrolled" as const,
    major_name: "Computer Science",
    graduation_year: 2027,
    is_transfer: false,
    verified: true,
    verification_current: true,
    verified_domain: "utdallas.edu",
    verified_at: "2026-03-14T12:00:00Z",
  };

  it("shows exactly what was verified about the other member, next to their name", async () => {
    mockConversation(conversation({ other_user: { ...taylor, affiliation: verified } }), [{ items: [message(1)] }]);
    vi.spyOn(api, "POST").mockImplementation(() => ok({ last_read_seq: 1, unread_count: 0 }));
    setup(<ConversationView conversationId="c1" />);
    const header = (await screen.findByRole("heading", { name: "Conversation with Taylor" })).closest("header")!;
    expect(within(header).getByText("Verified utdallas.edu email · Mar 2026")).toBeInTheDocument();
  });

  it("keeps the message list valid: day labels and the unread divider are plain list items", async () => {
    mockConversation(conversation({ last_read_seq: 0 }), [{ items: [message(1), message(2)] }]);
    vi.spyOn(api, "POST").mockImplementation(() => ok({ last_read_seq: 2, unread_count: 0 }));
    setup(<ConversationView conversationId="c1" />);
    const list = await screen.findByRole("list", { name: "Messages with Taylor" });
    expect(within(list).getByText("New messages")).toBeInTheDocument();
    const children = Array.from(list.children);
    expect(children).toHaveLength(4); // day, divider, two messages
    for (const child of children) {
      expect(child.tagName).toBe("LI");
      expect(child).not.toHaveAttribute("role");
    }
  });

  it("starts the first line of a message at the edge (no stray space before it)", async () => {
    mockConversation(conversation(), [{ items: [message(1, { body: "Line one\nLine two" })] }]);
    vi.spyOn(api, "POST").mockImplementation(() => ok({ last_read_seq: 1, unread_count: 0 }));
    setup(<ConversationView conversationId="c1" />);
    const list = await screen.findByRole("list", { name: "Messages with Taylor" });
    const bubble = within(list).getByText(/^Taylor:/).parentElement!;
    // Under pre-wrap, a text node starting with a space would render as an indent.
    const visibleText = Array.from(bubble.childNodes).filter((node) => node.nodeType === Node.TEXT_NODE);
    expect(visibleText.map((node) => node.textContent)).toEqual(["Line one\nLine two"]);
  });

  it("announces messages that arrive while the conversation is open, but not the history", async () => {
    mockConversation(conversation({ last_read_seq: 1 }), [{ items: [message(1)] }]);
    vi.spyOn(api, "POST").mockImplementation(() => ok({ last_read_seq: 3, unread_count: 0 }));
    const { client } = setup(<ConversationView conversationId="c1" />);
    await screen.findByRole("list", { name: "Messages with Taylor" });
    const status = screen.getByRole("status");
    expect(status).toBeEmptyDOMElement();

    // The next poll brings a reply.
    act(() => {
      client.setQueryData<Thread>(qk.conversations.messages("c1"), (old) => ({
        hasOlder: old?.hasOlder ?? false,
        messages: [...(old?.messages ?? []), message(3, { body: "Are you around tomorrow?" })],
      }));
    });
    await waitFor(() => expect(status).toHaveTextContent("New message from Taylor: Are you around tomorrow?"));
  });
});
