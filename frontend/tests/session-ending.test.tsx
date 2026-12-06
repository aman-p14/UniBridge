import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { qk } from "@/lib/api/query-keys";
import {
  finishSessionEnd,
  hidePrivateViews,
  registerAuthGuard,
  restorePrivateViews,
  LOGOUT_MUTATION_KEY,
  sessionMutationKey,
  settleInFlight,
  startSession,
  useSessionEnding,
} from "@/lib/session-ending";

// Signing out must not leave signed-in queries running against a session that is gone
// (lib/session-ending.ts). TanStack rebuilds and refetches a removed query whenever a still-mounted
// observer re-renders, and polling timers keep firing until the view unmounts.

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false, refetchIntervalInBackground: true } } });
}

/** A signed-in view with a polling query, shown only while no session is ending (as `useMe` does). */
function PrivatePoll({ fetcher }: { fetcher: () => Promise<number> }) {
  const unread = useQuery({ queryKey: ["unread"], queryFn: fetcher, refetchInterval: 30_000 });
  return <p>unread {unread.data ?? "…"}</p>;
}

/** As `useMe` + `AuthGuard`: signed-in views need a member, and none while a session is ending. */
function Gate({ children }: { children: ReactNode }) {
  const ending = useSessionEnding();
  const me = useQuery({ queryKey: qk.me, queryFn: () => null, staleTime: Infinity });
  return ending || !me.data ? <p>signed out</p> : <>{children}</>;
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  startSession(newClient(), null); // module state back to "no session ending"
});

/** A change being saved whose answer the test releases: success writes private data, as the profile save does. */
function heldSave(client: QueryClient, onSuccess: () => void) {
  let release!: (value: { bio: string }) => void;
  const mutation = client.getMutationCache().build(client, {
    mutationFn: () => new Promise<{ bio: string }>((resolve) => (release = resolve)),
    onSuccess: (saved) => {
      client.setQueryData(["profile", "me"], saved);
      onSuccess();
    },
  });
  const done = mutation.execute(undefined).catch(() => undefined);
  // The request starts asynchronously; answer it once it is on its way.
  const answer = async (value: { bio: string }) => {
    await vi.waitFor(() => expect(release).toBeTypeOf("function"));
    release(value);
  };
  return { release: answer, done };
}
afterEach(() => {
  vi.useRealTimers();
});

describe("ending a session", () => {
  it("control: clearing the cache under a mounted view refetches on its next render (the original race)", async () => {
    const client = newClient();
    const fetcher = vi.fn().mockResolvedValue(3);
    const { rerender } = render(
      <QueryClientProvider client={client}>
        <PrivatePoll fetcher={fetcher} />
      </QueryClientProvider>,
    );
    await screen.findByText("unread 3");
    expect(fetcher).toHaveBeenCalledTimes(1);
    client.clear();
    rerender(
      <QueryClientProvider client={client}>
        <PrivatePoll fetcher={fetcher} />
      </QueryClientProvider>,
    );
    await act(async () => {});
    expect(fetcher).toHaveBeenCalledTimes(2); // a request with no session behind it
  });

  it("unmounts signed-in views first: no refetch on re-render and no poll after the cache is cleared", async () => {
    const client = newClient();
    const fetcher = vi.fn().mockResolvedValue(3);
    const tree = () => (
      <QueryClientProvider client={client}>
        <Gate>
          <PrivatePoll fetcher={fetcher} />
        </Gate>
      </QueryClientProvider>
    );
    client.setQueryData(qk.me, { id: "member-a" });
    const { rerender } = render(tree());
    await screen.findByText("unread 3");

    act(() => hidePrivateViews());
    // Synchronous: by the time hidePrivateViews returns, the view and its observer are gone.
    expect(screen.getByText("signed out")).toBeInTheDocument();
    expect(client.getQueryCache().find({ queryKey: ["unread"] })?.getObserversCount()).toBe(0);

    act(() => finishSessionEnd(client));
    rerender(tree());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(120_000); // four poll intervals
    });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("drops every cached query, leaves the member signed out and forgets the onboarding draft", () => {
    const client = newClient();
    client.setQueryData(qk.me, { id: "member-a", display_name: "Alex Example" });
    client.setQueryData(["profile", "me"], { bio: "private" });
    sessionStorage.setItem("ub_onboarding_draft", JSON.stringify({ v: 1, step: 1, draft: {} }));
    finishSessionEnd(client);
    expect(client.getQueryData(qk.me)).toBeNull();
    expect(client.getQueryData(["profile", "me"])).toBeUndefined();
    expect(client.getQueryCache().getAll().map((q) => q.queryKey)).toEqual([qk.me]);
    expect(sessionStorage.getItem("ub_onboarding_draft")).toBeNull();
  });

  it("keeps views hidden while a guarded page is still on screen, then ends it when the page leaves", () => {
    const client = newClient();
    const leave = registerAuthGuard();
    hidePrivateViews();
    finishSessionEnd(client);
    const seen: boolean[] = [];
    function Probe() {
      seen.push(useSessionEnding());
      return null;
    }
    render(<Probe />);
    expect(seen.at(-1)).toBe(true);
    act(() => leave()); // the navigation to a public page unmounted the guard
    expect(seen.at(-1)).toBe(false);
  });

  it("shows the views again when signing out failed (the session is still valid)", () => {
    const seen: boolean[] = [];
    function Probe() {
      seen.push(useSessionEnding());
      return null;
    }
    render(<Probe />);
    act(() => hidePrivateViews());
    expect(seen.at(-1)).toBe(true);
    act(() => restorePrivateViews());
    expect(seen.at(-1)).toBe(false);
  });

  it("control: a change answered after the cache was cleared writes the old member's data back (the late-response race)", async () => {
    const client = newClient();
    const onSuccess = vi.fn();
    const save = heldSave(client, onSuccess);
    client.clear(); // what signing out did before: clear, but the change still runs its callbacks
    client.setQueryData(qk.me, null);
    await save.release({ bio: "Alex's private bio" });
    await save.done;
    expect(onSuccess).toHaveBeenCalledTimes(1);
    expect(client.getQueryData(["profile", "me"])).toEqual({ bio: "Alex's private bio" });
  });

  it("a change answered after the session ended, however late, writes nothing and runs no callback", async () => {
    const client = newClient();
    const onSuccess = vi.fn();
    const save = heldSave(client, onSuccess);
    hidePrivateViews();
    await settleInFlight(client, 3_000); // the courtesy wait runs out: still pending
    finishSessionEnd(client);
    await vi.advanceTimersByTimeAsync(10_000); // long after any wait
    await save.release({ bio: "Alex's private bio" });
    await save.done;
    expect(onSuccess).not.toHaveBeenCalled();
    expect(client.getQueryData(["profile", "me"])).toBeUndefined();
    expect(client.getQueryData(qk.me)).toBeNull();
  });

  it("the next member never receives a late answer to the previous member's change", async () => {
    const client = newClient();
    const onSuccess = vi.fn();
    const save = heldSave(client, onSuccess); // started by member A
    startSession(client, { id: "member-b" }); // member B signs in (A's session ended some other way)
    await save.release({ bio: "Alex's private bio" });
    await save.done;
    expect(onSuccess).not.toHaveBeenCalled();
    expect(client.getQueryData(["profile", "me"])).toBeUndefined();
    expect(client.getQueryData(qk.me)).toEqual({ id: "member-b" });
  });

  it("changes finishing while the session is active run their callbacks as usual", async () => {
    const client = newClient();
    const onSuccess = vi.fn();
    const save = heldSave(client, onSuccess);
    await save.release({ bio: "saved" });
    await save.done;
    expect(onSuccess).toHaveBeenCalledTimes(1);
    expect(client.getQueryData(["profile", "me"])).toEqual({ bio: "saved" });
  });

  it("the mutation that ends the session keeps its own callbacks (it finishes the sign-out)", async () => {
    const client = newClient();
    let release!: () => void;
    const finished = vi.fn();
    const logout = client.getMutationCache().build(client, {
      mutationKey: [...sessionMutationKey("logout")],
      mutationFn: () => new Promise<void>((resolve) => (release = resolve)),
      onSuccess: finished,
    });
    const done = logout.execute(undefined);
    await vi.waitFor(() => expect(release).toBeTypeOf("function"));
    finishSessionEnd(client);
    release();
    await done;
    expect(finished).toHaveBeenCalledTimes(1);
  });

  it("a new sign-in ends any hiding, even if a guard never unmounted", () => {
    const leave = registerAuthGuard();
    hidePrivateViews();
    finishSessionEnd(newClient());
    startSession(newClient(), { id: "member-b" });
    const seen: boolean[] = [];
    function Probe() {
      seen.push(useSessionEnding());
      return null;
    }
    render(<Probe />);
    expect(seen.at(-1)).toBe(false);
    leave();
  });

  it("waits for requests already on their way, but not forever", async () => {
    const client = newClient();
    let release!: (value: number) => void;
    void client.fetchQuery({ queryKey: ["slow"], queryFn: () => new Promise<number>((resolve) => (release = resolve)) });
    let settled = false;
    const waiting = settleInFlight(client, 3_000).then(() => (settled = true));
    await vi.advanceTimersByTimeAsync(500);
    expect(settled).toBe(false);
    release(1);
    await vi.advanceTimersByTimeAsync(50);
    await waiting;
    expect(settled).toBe(true);

    // A change still being saved is waited for too (its success writes into the cache), but not
    // the sign-out request itself.
    let saved!: () => void;
    const save = client.getMutationCache().build(client, { mutationFn: () => new Promise<void>((resolve) => (saved = resolve)) });
    void save.execute(undefined);
    const logout = client.getMutationCache().build(client, { mutationKey: [...LOGOUT_MUTATION_KEY], mutationFn: () => new Promise<void>(() => {}) });
    void logout.execute(undefined);
    let afterSave = false;
    const waitingForSave = settleInFlight(client, 3_000).then(() => (afterSave = true));
    await vi.advanceTimersByTimeAsync(500);
    expect(afterSave).toBe(false);
    saved();
    await vi.advanceTimersByTimeAsync(50);
    await waitingForSave;
    expect(afterSave).toBe(true);

    void client.fetchQuery({ queryKey: ["never"], queryFn: () => new Promise<number>(() => {}) });
    let capped = false;
    const capping = settleInFlight(client, 1_000).then(() => (capped = true));
    await vi.advanceTimersByTimeAsync(1_100);
    await capping;
    expect(capped).toBe(true);
  });
});
