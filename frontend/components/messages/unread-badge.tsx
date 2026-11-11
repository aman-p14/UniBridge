"use client";

import { useHydrated } from "@/hooks/use-hydrated";
import { useMe } from "@/hooks/use-me";
import { useUnreadMessages } from "@/hooks/use-messages";
import { cn } from "@/lib/utils";

/**
 * Unread-message count for the Messages nav item (polled; hidden when zero). The nav links
 * hydrate inside Suspense boundaries, possibly after this count already loaded elsewhere, so
 * nothing renders until hydration is done (the server HTML never has a count).
 */
export function UnreadMessagesBadge({ className }: { className?: string }) {
  const hydrated = useHydrated();
  const { data: me } = useMe();
  const unread = useUnreadMessages(Boolean(me?.email_verified));
  const count = unread.data?.unread_messages ?? 0;
  if (!hydrated || !count) return null;
  return (
    <span
      className={cn(
        "flex min-w-[1.125rem] items-center justify-center rounded-full bg-primary px-1 text-[0.6875rem] leading-[1.125rem] font-semibold text-primary-foreground tabular-nums",
        className,
      )}
    >
      <span aria-hidden="true">{count > 9 ? "9+" : count}</span>
      <span className="sr-only">, {count === 1 ? "1 unread message" : `${count} unread messages`}</span>
    </span>
  );
}
