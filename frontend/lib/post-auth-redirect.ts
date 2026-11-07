import { safeNextPath } from "@/lib/format";

/**
 * Where to send a new member after they register, confirm their email (from a link that can't
 * carry `?next=`) and finish onboarding. Stored per browser; read only in event handlers.
 */
const KEY = "ub_post_auth_next";
const MAX_AGE_MS = 48 * 3600 * 1000; // the verification link's lifetime

export function rememberPostAuthPath(next: string | null): void {
  try {
    if (!next) {
      window.localStorage.removeItem(KEY);
      return;
    }
    window.localStorage.setItem(KEY, JSON.stringify({ path: safeNextPath(next), at: Date.now() }));
  } catch {
    // Storage unavailable (private mode, blocked): fall back to the dashboard.
  }
}

/** The remembered destination (validated again), removed once used. */
export function takePostAuthPath(fallback = "/dashboard"): string {
  try {
    const raw = window.localStorage.getItem(KEY);
    window.localStorage.removeItem(KEY);
    if (raw) {
      const { path, at } = JSON.parse(raw) as { path?: unknown; at?: unknown };
      if (typeof path === "string" && typeof at === "number" && Date.now() - at < MAX_AGE_MS) {
        return safeNextPath(path, fallback);
      }
    }
  } catch {
    // Unreadable or blocked storage: use the fallback.
  }
  return fallback;
}
