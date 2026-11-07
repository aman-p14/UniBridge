"use client";

import { useSyncExternalStore } from "react";

/**
 * The current time as a shared, minute-resolution store. With Cache Components the clock may not
 * be read during prerendering, so the server snapshot is `null` and callers render a stable
 * fallback until hydration, then the live value (no setState-in-effect, no hydration mismatch).
 */
const TICK_MS = 60_000;

let now: number | null = null;
let timer: number | undefined;
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  if (timer === undefined) {
    timer = window.setInterval(() => {
      now = Date.now();
      for (const notify of listeners) notify();
    }, TICK_MS);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && timer !== undefined) {
      window.clearInterval(timer);
      timer = undefined;
    }
  };
}

function getSnapshot(): number {
  now ??= Date.now();
  return now;
}

function getServerSnapshot(): number | null {
  return null;
}

/** Milliseconds since the epoch (updates every minute), or `null` before hydration. */
export function useNow(): number | null {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}
