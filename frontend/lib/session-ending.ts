import type { QueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { flushSync } from "react-dom";

import { qk } from "@/lib/api/query-keys";
import { clearOnboardingDraft } from "@/lib/onboarding-draft";

/**
 * Ending a session without a burst of signed-in requests afterwards.
 *
 * `queryClient.clear()` alone isn't enough while signed-in views are still mounted: their query
 * observers keep running. A polling timer still fires, and any re-render rebuilds the removed
 * query empty and fetches it again (TanStack's QueryObserver.setOptions), with no session, until
 * the navigation away finally unmounts them.
 *
 * So the views go first: `hidePrivateViews` makes `useMe` report "nobody" and `AuthGuard` render
 * its placeholder in one synchronous render (`flushSync`). Every signed-in component unmounts,
 * which unsubscribes its queries and stops their timers. Only then is the cache cleared. The
 * views stay hidden until no `AuthGuard` is mounted (the navigation away has happened), so a page
 * left on screen meanwhile can't redirect elsewhere or fetch; a later sign-in also ends it.
 *
 * Changes still being saved when a session ends (or a new one starts) are detached: their
 * callbacks are removed, so a late answer can't write the old session's data into the cache or act
 * on its behalf. The request itself still completes, and the server may well have accepted it;
 * only the browser's reaction to the answer is dropped.
 */

type Phase = "idle" | "hiding" | "ended";

let phase: Phase = "idle";
let guards = 0;
const listeners = new Set<() => void>();

function setPhase(next: Phase): void {
  if (phase === next) return;
  phase = next;
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** True while a session is ending: signed-in views render as signed out and fetch nothing. */
export function useSessionEnding(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => phase !== "idle",
    () => false,
  );
}

/** Unmount every signed-in view now (synchronously), before the session's data is dropped. */
export function hidePrivateViews(): void {
  flushSync(() => setPhase("hiding"));
}

/** The session is still valid after all (e.g. signing out failed): show the views again. */
export function restorePrivateViews(): void {
  if (phase === "hiding") setPhase("idle");
}

/**
 * Mutations that end or start a session carry this key's first element: their own callbacks
 * finish that change, so they are never detached or waited for.
 */
export const SESSION_MUTATION_SCOPE = "session";
export const sessionMutationKey = (name: string) => [SESSION_MUTATION_SCOPE, name] as const;
export const LOGOUT_MUTATION_KEY = sessionMutationKey("logout");

function isSessionMutation(mutation: { options: { mutationKey?: readonly unknown[] } }): boolean {
  return mutation.options.mutationKey?.[0] === SESSION_MUTATION_SCOPE;
}

/**
 * Changes still in flight from the session that is ending: from now on their answers are ignored.
 * Their callbacks (which write into the cache, roll back, navigate or notify) are removed, and the
 * options can't be set again by a component re-rendering. Correctness doesn't depend on any wait.
 */
function detachInFlightMutations(queryClient: QueryClient): void {
  for (const mutation of queryClient.getMutationCache().getAll()) {
    if (mutation.state.status !== "pending" || isSessionMutation(mutation)) continue;
    mutation.setOptions({ ...mutation.options, onMutate: undefined, onSuccess: undefined, onError: undefined, onSettled: undefined });
    mutation.setOptions = () => undefined;
  }
}

/**
 * The session is over: drop every cached query (member data included) and the unfinished
 * onboarding answers. Call after the server ended the session; then navigate to a public page.
 */
export function finishSessionEnd(queryClient: QueryClient): void {
  hidePrivateViews(); // no-op if already hidden
  detachInFlightMutations(queryClient);
  queryClient.clear();
  queryClient.setQueryData(qk.me, null);
  clearOnboardingDraft();
  setPhase("ended");
  if (guards === 0) setPhase("idle");
}

/**
 * A new session started (signed in) as `me`: nothing of a previous session may reach it, neither
 * cached data nor a late answer to an earlier change; nothing is hidden any more.
 */
export function startSession<T>(queryClient: QueryClient, me: T): void {
  detachInFlightMutations(queryClient);
  queryClient.clear();
  queryClient.setQueryData(qk.me, me);
  setPhase("idle");
}

/** For `AuthGuard`: count mounted guards; the last one leaving ends an ended session's hiding. */
export function registerAuthGuard(): () => void {
  guards += 1;
  return () => {
    guards -= 1;
    if (guards === 0 && phase === "ended") setPhase("idle");
  };
}

/**
 * Before asking the server to end the session: let requests already on their way finish while
 * the session is still valid (up to `limitMs`), so they complete normally rather than being
 * refused. A courtesy, not a guarantee: whatever is still pending afterwards is detached.
 */
export async function settleInFlight(queryClient: QueryClient, limitMs = 3_000): Promise<void> {
  const until = Date.now() + limitMs;
  const busy = () =>
    queryClient.isFetching() > 0 ||
    queryClient.isMutating({ predicate: (mutation) => !isSessionMutation(mutation) }) > 0;
  while (busy() && Date.now() < until) {
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
}
