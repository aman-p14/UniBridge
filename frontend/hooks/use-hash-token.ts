"use client";

import { useEffect, useSyncExternalStore } from "react";

/**
 * Single-use tokens arrive in the URL *fragment* (`/verify-email#token=…`) so they never reach
 * server logs or the Referer header. This hook reads the token once, then removes it from the
 * address bar with `history.replaceState` (frontend conventions §5).
 *
 * Returns `undefined` before hydration (server render), `null` when the URL had no token, and
 * the token otherwise. The value is remembered per path, so it survives the hash being removed.
 */
let remembered: { path: string; token: string | null } | null = null;

function readToken(): string | null {
  const path = window.location.pathname;
  const fromHash = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (fromHash) {
    if (remembered?.path !== path || remembered.token !== fromHash) {
      remembered = { path, token: fromHash };
    }
    return fromHash;
  }
  return remembered?.path === path ? remembered.token : null;
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

/**
 * Clear a token request's result when the token changes. Opening a newer link in the same tab
 * only changes the #fragment (no page load), so an earlier "expired link" error would linger.
 */
export function useResetOnNewToken(token: string | null | undefined, reset: () => void): void {
  useEffect(() => {
    reset();
  }, [token, reset]);
}

export function useHashToken(): string | null | undefined {
  const token = useSyncExternalStore<string | null | undefined>(subscribe, readToken, () => undefined);
  useEffect(() => {
    if (token && window.location.hash) {
      const { pathname, search } = window.location;
      window.history.replaceState(window.history.state, "", `${pathname}${search}`);
    }
  }, [token]);
  return token;
}
