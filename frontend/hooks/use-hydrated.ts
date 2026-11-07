"use client";

import { useSyncExternalStore } from "react";

const subscribe = () => () => {};

/**
 * `false` while React hydrates server HTML, `true` afterwards (and on client-side navigation).
 *
 * Use it in client components that stream in after the static shell: by the time they
 * hydrate, queries started by the shell (e.g. `useMe` in the header) may already have data the
 * server render didn't have, which would otherwise cause a hydration mismatch.
 */
export function useHydrated(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
}
