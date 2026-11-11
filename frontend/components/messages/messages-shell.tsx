"use client";

import { MessagesSquare } from "lucide-react";
import { useSelectedLayoutSegment } from "next/navigation";
import type { ReactNode } from "react";

import { InboxSwitch } from "@/components/connections/connections-view";
import { ConversationList } from "@/components/messages/conversation-list";
import { Container } from "@/components/layout/container";
import { EmptyState } from "@/components/shared/states";
import { VerifyEmailPrompt } from "@/components/students/member-access-gate";
import { useMe } from "@/hooks/use-me";
import { cn } from "@/lib/utils";

/**
 * `/messages` layout. Desktop: inbox and conversation side by side. Phones: the inbox (with the
 * Messages | Connections switch), or the open conversation edge to edge under the site header,
 * with a back button and no bottom tab bar (`data-thread-open`, read by the app layout), so the
 * thread gets the height. The height fills the screen, so the composer stays in view.
 */
export function MessagesShell({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  const selectedId = useSelectedLayoutSegment();
  const threadOpen = Boolean(selectedId) && Boolean(me?.email_verified);
  return (
    <Container
      size="wide"
      data-thread-open={threadOpen || undefined}
      className={cn(
        "flex flex-col lg:h-[calc(100dvh-7rem)] lg:min-h-[30rem] lg:py-6",
        // Phones: an open thread fills the screen; the inbox is as tall as its conversations.
        threadOpen ? "h-[calc(100dvh-4rem)] max-lg:px-0" : "py-4",
      )}
    >
      <h1 className={cn("mb-3 font-heading text-xl font-semibold tracking-tight", selectedId && "max-lg:sr-only")}>Messages</h1>
      {!selectedId ? <InboxSwitch current="messages" className="mb-3" /> : null}
      {me && !me.email_verified ? (
        <VerifyEmailPrompt />
      ) : (
        <div
          className={cn(
            // minmax(0,1fr) on phones: a long preview or search field must not widen the column past the screen.
            "grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] overflow-hidden bg-card lg:grid-cols-[20rem_minmax(0,1fr)] lg:rounded-xl lg:border lg:shadow-xs",
            threadOpen ? "max-lg:border-t" : "rounded-xl border shadow-xs",
          )}
        >
          <div className={cn("min-h-0 min-w-0 flex-col lg:flex lg:border-r", selectedId ? "hidden" : "flex")}>
            <ConversationList selectedId={selectedId} />
          </div>
          <div className={cn("min-h-0 min-w-0 flex-col lg:flex", selectedId ? "flex" : "hidden")}>{children}</div>
        </div>
      )}
    </Container>
  );
}

/** The right-hand pane on desktop when no conversation is open. */
export function NoConversationSelected() {
  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <EmptyState
        icon={MessagesSquare}
        title="Choose a conversation"
        description="Messages are private between you and the member you're talking to."
        className="border-none bg-transparent"
      />
    </div>
  );
}
