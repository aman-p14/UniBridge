"use client";

import { MessagesSquare } from "lucide-react";
import { useSelectedLayoutSegment } from "next/navigation";
import type { ReactNode } from "react";

import { ConversationList } from "@/components/messages/conversation-list";
import { Container } from "@/components/layout/container";
import { EmptyState } from "@/components/shared/states";
import { VerifyEmailPrompt } from "@/components/students/member-access-gate";
import { useMe } from "@/hooks/use-me";
import { cn } from "@/lib/utils";

/**
 * `/messages` layout. Desktop: inbox and conversation side by side. Phones: the inbox, or the
 * open conversation full width with a back button. The height fills the screen between the
 * header and the bottom tab bar, so the composer stays in view.
 */
export function MessagesShell({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  const selectedId = useSelectedLayoutSegment();
  return (
    <Container size="wide" className="flex h-[calc(100dvh-10rem)] min-h-[30rem] flex-col py-4 lg:h-[calc(100dvh-7rem)] lg:py-6">
      <h1 className={cn("mb-3 font-heading text-xl font-semibold tracking-tight", selectedId && "max-lg:sr-only")}>Messages</h1>
      {me && !me.email_verified ? (
        <VerifyEmailPrompt />
      ) : (
        <div className="grid min-h-0 flex-1 overflow-hidden rounded-xl border bg-card shadow-xs lg:grid-cols-[20rem_minmax(0,1fr)]">
          <div className={cn("min-h-0 flex-col lg:flex lg:border-r", selectedId ? "hidden" : "flex")}>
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
