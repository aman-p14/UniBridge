import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { ConnectionActions } from "@/components/connections/connection-actions";
import { ConnectionsView } from "@/components/connections/connections-view";
import { TooltipProvider } from "@/components/ui/tooltip";
import { profileWithConnectionState, withConnectionState } from "@/hooks/use-connections";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ConnectionOut, ConnectionRequestOut, ConnectionState, PublicProfile, StudentCard } from "@/lib/api/types";

let searchParams = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/connections",
  useSearchParams: () => searchParams,
}));

// Radix Select uses pointer capture and scrollIntoView, which jsdom doesn't implement.
beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
});

function setup(node: ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return { client, user: userEvent.setup(), ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>) };
}

/** What openapi-fetch resolves with, for `unwrap`. */
function ok<T>(data: T, status = 200) {
  return Promise.resolve({ data, response: new Response(null, { status }) }) as never;
}

const state = (overrides: Partial<ConnectionState> = {}): ConnectionState => ({
  user_id: "maya",
  connection_status: "none",
  can_request: true,
  can_ask_question: true,
  ...overrides,
});

describe("connection cache helpers", () => {
  const card = (id: string): StudentCard =>
    ({ user: { id, display_name: id, is_demo: false, masked: false }, match_score: 10, can_request: true, can_ask_question: true, connection_status: "none" }) as StudentCard;

  it("updates only the matching member's card and keeps other data untouched", () => {
    const page = { items: [card("maya"), card("sam")], total: 2, limit: 20, offset: 0 };
    const next = withConnectionState(page, state({ connection_status: "pending_outgoing", pending_request_id: "r1", can_request: false, cannot_request_reason: "request_pending" }));
    expect(next).not.toBe(page);
    expect(next.items[0]).toMatchObject({ connection_status: "pending_outgoing", pending_request_id: "r1", can_request: false });
    expect(next.items[1]).toBe(page.items[1]);
    expect(withConnectionState(page, state({ user_id: "nobody" }))).toBe(page);
    const universities = { items: [{ id: "maya", slug: "ut-dallas" }] }; // not student cards
    expect(withConnectionState(universities, state())).toBe(universities);
    expect(withConnectionState(undefined, state())).toBeUndefined();
  });

  it("updates an open profile's viewer context", () => {
    const profile = { id: "maya", viewer_context: { connection_status: "pending_incoming", pending_request_id: "r1", is_saved: true } } as unknown as PublicProfile;
    const next = profileWithConnectionState(profile, state({ connection_status: "connected", connection_id: "c1", can_request: false }));
    expect(next?.viewer_context).toMatchObject({ connection_status: "connected", connection_id: "c1", pending_request_id: null, is_saved: true });
    expect(profileWithConnectionState(profile, state({ user_id: "sam" }))).toBe(profile);
  });
});

describe("ConnectionActions", () => {
  it("offers Connect and validates the reason before sending", async () => {
    const post = vi.spyOn(api, "POST");
    const { user } = setup(<ConnectionActions userId="maya" name="Maya" state={state({ can_ask_question: false })} />);
    await user.click(screen.getByRole("button", { name: "Connect with Maya" }));
    const dialog = await screen.findByRole("dialog", { name: "Connect with Maya" });
    await user.click(within(dialog).getByRole("button", { name: "Send request" }));
    expect(within(dialog).getByText("Choose why you'd like to connect.")).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("combobox", { name: "Reason" }));
    expect(screen.queryByRole("option", { name: "Ask a question" })).not.toBeInTheDocument(); // not accepted from you
    expect(screen.getByRole("option", { name: "Study partner" })).toBeInTheDocument();
  });

  it("sends the request and then shows the server's new state", async () => {
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok({ id: "r1" }, 201));
    vi.spyOn(api, "GET").mockImplementation(() =>
      ok(state({ connection_status: "pending_outgoing", pending_request_id: "r1", can_request: false, cannot_request_reason: "request_pending" })),
    );
    const client = new QueryClient();
    const searchKey = qk.students.search({ q: "maya" });
    client.setQueryData(searchKey, {
      items: [{ user: { id: "maya", display_name: "Maya", is_demo: false, masked: false }, match_score: 1, connection_status: "none", can_request: true, can_ask_question: true }],
    });
    const { user } = setup(<ConnectionActions userId="maya" name="Maya" state={state()} universityId="utd" />, client);
    await user.click(screen.getByRole("button", { name: "Connect with Maya" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("combobox", { name: "Reason" }));
    await user.click(screen.getByRole("option", { name: "Study partner" }));
    await user.type(within(dialog).getByLabelText("Note (optional)"), "  Hi Maya!  ");
    await user.click(within(dialog).getByRole("button", { name: "Send request" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(post).toHaveBeenCalledWith("/api/v1/connections/requests", {
      body: { recipient_id: "maya", reason: "study_partner", message: "Hi Maya!", question: null, university_id: "utd" },
    });
    const cached = client.getQueryData<{ items: StudentCard[] }>(searchKey);
    expect(cached?.items[0]).toMatchObject({ connection_status: "pending_outgoing", pending_request_id: "r1" });
  });

  it("shows the server's message when sending fails", async () => {
    vi.spyOn(api, "POST").mockImplementation(() =>
      Promise.resolve({
        error: { error: { code: "cooldown", message: "You can't send this member another request yet." } },
        response: new Response(null, { status: 409 }),
      }) as never,
    );
    vi.spyOn(api, "GET").mockImplementation(() => ok(state()));
    const { user } = setup(<ConnectionActions userId="maya" name="Maya" state={state()} />);
    await user.click(screen.getByRole("button", { name: "Connect with Maya" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("combobox", { name: "Reason" }));
    await user.click(screen.getByRole("option", { name: "Networking" }));
    await user.click(within(dialog).getByRole("button", { name: "Send request" }));
    expect(await within(dialog).findByText("You can't send this member another request yet.")).toBeInTheDocument();
  });

  it("pending outgoing: Request sent, cancel asks first", async () => {
    const patch = vi.spyOn(api, "PATCH").mockImplementation(() => ok({ id: "r1", status: "canceled" }));
    vi.spyOn(api, "GET").mockImplementation(() => ok(state({ can_request: false, cannot_request_reason: "cooldown" })));
    const { user } = setup(
      <ConnectionActions userId="maya" name="Maya" state={{ connection_status: "pending_outgoing", pending_request_id: "r1" }} />,
    );
    expect(screen.getByText("Request sent")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel request to Maya" }));
    const confirm = await screen.findByRole("alertdialog", { name: "Cancel your request to Maya?" });
    await user.click(within(confirm).getByRole("button", { name: "Keep request" }));
    expect(patch).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Cancel request to Maya" }));
    await user.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Cancel request" }));
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith("/api/v1/connections/requests/{request_id}", {
        params: { path: { request_id: "r1" } },
        body: { action: "cancel" },
      }),
    );
  });

  it("pending incoming, next to its note (the requests list): Accept right away, Decline after confirming", async () => {
    const patch = vi.spyOn(api, "PATCH").mockImplementation(() => ok({ id: "r1" }));
    vi.spyOn(api, "GET").mockImplementation(() => ok(state({ connection_status: "connected", connection_id: "c1", can_request: false })));
    const { user } = setup(
      <ConnectionActions userId="maya" name="Maya" noteShown state={{ connection_status: "pending_incoming", pending_request_id: "r1" }} />,
    );
    await user.click(screen.getByRole("button", { name: "Decline Maya's request" }));
    expect(await screen.findByRole("alertdialog", { name: "Decline Maya's request?" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Keep request" }));
    await user.click(screen.getByRole("button", { name: "Accept Maya's request" }));
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith("/api/v1/connections/requests/{request_id}", {
        params: { path: { request_id: "r1" } },
        body: { action: "accept" },
      }),
    );
    expect(patch).toHaveBeenCalledTimes(1);
  });

  it("pending incoming on a card or profile: the note is shown before Accept is offered", async () => {
    const patch = vi.spyOn(api, "PATCH").mockImplementation(() => ok({ id: "r1" }));
    vi.spyOn(api, "GET").mockImplementation(((path: string, init?: { params?: { query?: { direction?: string } } }) => {
      if (path === "/api/v1/connections/requests" && init?.params?.query?.direction === "incoming") {
        return ok({
          items: [
            {
              id: "r1",
              direction: "incoming",
              status: "pending",
              reason: "study_partner",
              message: "Want to study for CS 3345 together?",
              question: null,
              university: null,
              user: { id: "maya", display_name: "Maya", is_demo: false, masked: false },
              created_at: new Date().toISOString(),
              responded_at: null,
              connection_id: null,
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        });
      }
      return ok(state({ connection_status: "connected", connection_id: "c1", can_request: false }));
    }) as never);
    const { user } = setup(
      <ConnectionActions compact userId="maya" name="Maya" state={{ connection_status: "pending_incoming", pending_request_id: "r1" }} />,
    );
    // No one-click accept: the request has to be opened first.
    expect(screen.queryByRole("button", { name: "Accept Maya's request" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Review request from Maya" }));
    let request = await screen.findByRole("region", { name: "Maya's request" });
    expect(within(request).getByText("Maya wants to connect")).toBeInTheDocument();
    expect(await within(request).findByText("Want to study for CS 3345 together?")).toBeInTheDocument();
    expect(within(request).getByText(/Study partner/)).toBeInTheDocument();
    expect(request).toHaveFocus();
    // It can be put away again, and focus returns to where it was opened.
    await user.click(within(request).getByRole("button", { name: "Hide request" }));
    expect(screen.queryByRole("region", { name: "Maya's request" })).toBeNull();
    expect(screen.getByRole("button", { name: "Review request from Maya" })).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Review request from Maya" }));
    request = await screen.findByRole("region", { name: "Maya's request" });
    await user.click(within(request).getByRole("button", { name: "Accept Maya's request" }));
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith("/api/v1/connections/requests/{request_id}", {
        params: { path: { request_id: "r1" } },
        body: { action: "accept" },
      }),
    );
  });

  it("keeps Connect quiet on cards (outline) and primary on profiles", () => {
    const { rerender } = setup(<ConnectionActions compact userId="maya" name="Maya" state={state()} />);
    expect(screen.getByRole("button", { name: "Connect with Maya" })).toHaveAttribute("data-variant", "outline");
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <ConnectionActions userId="maya" name="Maya" state={state()} />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("button", { name: "Connect with Maya" })).toHaveAttribute("data-variant", "default");
  });

  it("connected: removal needs confirmation and isn't offered on compact cards", async () => {
    const remove = vi.spyOn(api, "DELETE").mockImplementation(() => ok(undefined, 204));
    vi.spyOn(api, "GET").mockImplementation(() => ok(state()));
    const connected = { connection_status: "connected" as const, connection_id: "c1" };
    const { user, unmount } = setup(<ConnectionActions userId="maya" name="Maya" state={connected} />);
    expect(screen.getByText("Connected")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove connection with Maya" }));
    const confirm = await screen.findByRole("alertdialog", { name: "Remove Maya from your connections?" });
    await user.click(within(confirm).getByRole("button", { name: "Remove connection" }));
    await waitFor(() =>
      expect(remove).toHaveBeenCalledWith("/api/v1/connections/{connection_id}", { params: { path: { connection_id: "c1" } } }),
    );
    unmount();
    setup(<ConnectionActions compact userId="maya" name="Maya" state={connected} />);
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remove/ })).not.toBeInTheDocument();
  });

  it("explains why you can't connect, but never hints at hidden profiles", () => {
    const { unmount } = setup(
      <ConnectionActions userId="maya" name="Maya" state={state({ can_request: false, cannot_request_reason: "not_accepting_requests" })} />,
    );
    expect(screen.getByText("Not accepting requests right now")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    unmount();
    const { container } = setup(
      <ConnectionActions userId="maya" name="Maya" state={state({ can_request: false, cannot_request_reason: "unavailable" })} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

describe("ConnectionsView: what was verified, where you decide", () => {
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
  const maya = { id: "maya", display_name: "Maya", headline: null, is_demo: false, masked: false, affiliation: verified };
  const sam = {
    id: "sam",
    display_name: "Sam",
    headline: null,
    is_demo: false,
    masked: false,
    affiliation: { ...verified, university_short_name: "UT Arlington", verified: false, verified_domain: null, verified_at: null },
  };
  const request = {
    id: "r1",
    direction: "incoming",
    status: "pending",
    reason: "ask_question",
    message: "How heavy is the CS workload?",
    question: null,
    university: null,
    user: maya,
    created_at: "2026-10-20T10:00:00Z",
    responded_at: null,
    connection_id: null,
  } as ConnectionRequestOut;
  const connection = { id: "c1", user: sam, created_at: "2026-10-01T10:00:00Z", conversation_id: null } as ConnectionOut;

  function show(tab: string | null) {
    searchParams = new URLSearchParams(tab ? { tab } : {});
    vi.spyOn(api, "GET").mockImplementation(((path: string, init?: { params?: { query?: { direction?: string } } }) => {
      if (path === "/api/v1/connections/requests") {
        const items = init?.params?.query?.direction === "incoming" ? [request] : [];
        return ok({ items, total: items.length, limit: 10, offset: 0 });
      }
      if (path === "/api/v1/connections") return ok({ items: [connection], total: 1, limit: 10, offset: 0 });
      throw new Error(`unexpected GET ${path}`);
    }) as never);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(qk.me, { id: "me", role: "user", status: "active", email_verified: true });
    return setup(<TooltipProvider><ConnectionsView /></TooltipProvider>, client);
  }

  it("shows the full verification of whoever sent a request", async () => {
    show("received");
    expect(await screen.findByText("Verified utdallas.edu email · Mar 2026")).toBeInTheDocument();
    expect(screen.getByText("Current student · UT Dallas · Computer Science · Class of 2027")).toBeInTheDocument();
    expect(screen.getByText("How heavy is the CS workload?")).toBeInTheDocument();
  });

  it("labels an unverified connection as self-reported", async () => {
    show(null);
    expect(await screen.findByText("Self-reported · Current student")).toBeInTheDocument();
    expect(screen.queryByText(/^Verified/)).toBeNull();
  });
});
