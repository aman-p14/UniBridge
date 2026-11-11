/** Small, dependency-free formatting helpers (Intl-based, locale-aware). */

const RELATIVE = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["year", 365 * 24 * 3600],
  ["month", 30 * 24 * 3600],
  ["week", 7 * 24 * 3600],
  ["day", 24 * 3600],
  ["hour", 3600],
  ["minute", 60],
];

export function relativeTime(iso: string | Date, now: Date = new Date()): string {
  const date = typeof iso === "string" ? new Date(iso) : iso;
  const seconds = Math.round((date.getTime() - now.getTime()) / 1000);
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return RELATIVE.format(Math.round(seconds / size), unit);
  }
  return "just now";
}

export function formatDate(iso: string | Date, options?: Intl.DateTimeFormatOptions): string {
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return new Intl.DateTimeFormat("en", options ?? { dateStyle: "medium" }).format(date);
}

/**
 * "Mar 2026" for a stored UTC timestamp, read in UTC: identical on the server and in every browser.
 * Server-rendered text that depends on the reader's time zone fails hydration for anyone outside the
 * server's zone (reproduced in hardening batch 2), and a month is coarse enough to state in UTC.
 */
export function formatMonthYear(iso: string | Date): string {
  return formatDate(iso, { month: "short", year: "numeric", timeZone: "UTC" });
}

export function formatTime(iso: string | Date): string {
  return formatDate(iso, { hour: "numeric", minute: "2-digit" });
}

export function initials(name: string): string {
  // Labels in parentheses aren't part of the name: "Jordan (Demo)" → "J", not "J(".
  const parts = name.replace(/\([^)]*\)/g, " ").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const first = parts[0]?.[0] ?? "";
  const last = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "";
  return `${first}${last}`.toUpperCase();
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

/** Only allow same-origin relative redirects ("/path"), never "//evil" or "/\\evil". */
export function safeNextPath(next: string | null | undefined, fallback = "/dashboard"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) {
    return fallback;
  }
  try {
    const base = "https://unibridge.local";
    const url = new URL(next, base);
    return url.origin === base ? `${url.pathname}${url.search}${url.hash}` : fallback;
  } catch {
    return fallback;
  }
}
