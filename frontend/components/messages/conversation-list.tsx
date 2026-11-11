"use client";

import { MessageSquare, Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useId, useState } from "react";

import { VerificationBadge } from "@/components/shared/badges";
import { RelativeTime } from "@/components/shared/relative-time";
import { EmptyState, ErrorState, LineSkeleton } from "@/components/shared/states";
import { UserAvatar } from "@/components/shared/user-avatar";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useInbox } from "@/hooks/use-messages";
import type { ConversationSummary } from "@/lib/api/types";
import { cn } from "@/lib/utils";

function unreadLabel(count: number) {
  return count === 1 ? "1 unread message" : `${count} unread messages`;
}

function Row({ conversation, selected }: { conversation: ConversationSummary; selected: boolean }) {
  const { other_user: other, last_message: last, unread_count: unread } = conversation;
  return (
    <li>
      <Link
        href={`/messages/${conversation.id}`}
        aria-current={selected ? "page" : undefined}
        className={cn(
          "flex items-start gap-3 rounded-lg px-3 py-3 transition-colors hover:bg-muted focus-visible:outline-2",
          selected && "bg-brand-soft hover:bg-brand-soft",
        )}
      >
        <UserAvatar name={other.display_name} seed={other.masked ? null : other.id} size="md" />
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-2">
            <span className="flex min-w-0 items-center gap-1.5">
              <span className={cn("truncate text-sm", unread ? "font-semibold" : "font-medium")}>{other.display_name}</span>
              {/* What was verified, at first contact too. Inert: the row is a link, so no tooltip inside it. */}
              {!other.masked && other.affiliation ? (
                <VerificationBadge affiliation={other.affiliation} compact inert className="shrink-0" />
              ) : null}
            </span>
            <RelativeTime value={last?.created_at ?? conversation.last_message_at} className="shrink-0 text-xs text-muted-foreground" />
          </span>
          <span className="mt-0.5 flex items-center justify-between gap-2">
            <span className={cn("truncate text-sm", unread ? "text-foreground" : "text-muted-foreground")}>
              {last ? `${last.is_mine ? "You: " : ""}${last.preview}` : "No messages yet"}
            </span>
            {unread ? (
              <span className="flex min-w-5 shrink-0 items-center justify-center rounded-full bg-primary px-1.5 text-xs leading-5 font-semibold text-primary-foreground tabular-nums">
                <span aria-hidden="true">{unread > 99 ? "99+" : unread}</span>
                <span className="sr-only">{unreadLabel(unread)}</span>
              </span>
            ) : null}
          </span>
        </span>
      </Link>
    </li>
  );
}

/** The inbox: newest activity first, with name search and "load more" (cursor pages). */
export function ConversationList({ selectedId }: { selectedId: string | null }) {
  const searchId = useId();
  const [text, setText] = useState("");
  const q = useDeferredValue(text.trim());
  const inbox = useInbox(q);
  const items = inbox.data?.pages.flatMap((page) => page.items) ?? [];

  let body;
  if (inbox.isLoading) body = <LineSkeleton lines={5} className="p-3" />;
  else if (inbox.isError && !inbox.data) {
    body = <ErrorState error={inbox.error} title="Your conversations didn't load" onRetry={() => void inbox.refetch()} className="m-2" />;
  } else if (items.length === 0) {
    body = q ? (
      <EmptyState icon={Search} title="No conversations match" description={`Nobody you've messaged is called "${q}".`} className="m-2" />
    ) : (
      <EmptyState
        icon={MessageSquare}
        title="No conversations yet"
        description="Once you're connected with someone, open their profile or your connections and choose Message."
        action={
          <Button variant="outline" size="sm" asChild>
            <Link href="/connections">Your connections</Link>
          </Button>
        }
        className="m-2"
      />
    );
  } else {
    body = (
      <>
        <ul className="space-y-0.5 p-1.5" aria-busy={inbox.isFetching}>
          {items.map((conversation) => (
            <Row key={conversation.id} conversation={conversation} selected={conversation.id === selectedId} />
          ))}
        </ul>
        {inbox.hasNextPage ? (
          <div className="p-2">
            <Button variant="ghost" size="sm" className="w-full" disabled={inbox.isFetchingNextPage} onClick={() => void inbox.fetchNextPage()}>
              {inbox.isFetchingNextPage ? <Spinner /> : null}
              Load more conversations
            </Button>
          </div>
        ) : null}
      </>
    );
  }

  return (
    <nav aria-label="Conversations" className="flex min-h-0 flex-1 flex-col">
      <div className="border-b p-3">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <label htmlFor={searchId} className="sr-only">
            Search conversations
          </label>
          <Input
            id={searchId}
            type="search"
            value={text}
            maxLength={100}
            placeholder="Search by name"
            className="pl-8"
            onChange={(event) => setText(event.target.value)}
          />
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">{body}</div>
    </nav>
  );
}
