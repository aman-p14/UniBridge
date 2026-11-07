"use client";

import { useNow } from "@/hooks/use-now";
import { formatDate, relativeTime } from "@/lib/format";

/** "3 hours ago" with the full date on hover; re-renders every minute. */
export function RelativeTime({ value, className }: { value: string; className?: string }) {
  const now = useNow();
  return (
    <time
      dateTime={value}
      title={formatDate(value, { dateStyle: "medium", timeStyle: "short" })}
      className={className}
      suppressHydrationWarning
    >
      {now === null ? formatDate(value) : relativeTime(value, new Date(now))}
    </time>
  );
}
