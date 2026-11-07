"use client";

import { useNow } from "@/hooks/use-now";

/**
 * Current year, read after hydration: with Cache Components, `new Date()` may not run during
 * prerendering because the value would be frozen into the static shell.
 */
export function CurrentYear({ fallback = "2026" }: { fallback?: string }) {
  const now = useNow();
  return <span>{now === null ? fallback : String(new Date(now).getFullYear())}</span>;
}
