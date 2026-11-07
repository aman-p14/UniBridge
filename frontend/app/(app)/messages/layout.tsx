import type { Metadata } from "next";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { MessagesShell } from "@/components/messages/messages-shell";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = {
  title: { template: "%s · Messages · UniBridge", default: "Messages · UniBridge" },
  robots: { index: false, follow: false },
};

/** Inbox beside the open conversation (the selected segment is read on the client). */
export default function MessagesLayout({ children }: LayoutProps<"/messages">) {
  return (
    <Suspense
      fallback={
        <Container className="py-8">
          <CardListSkeleton count={3} />
        </Container>
      }
    >
      <MessagesShell>{children}</MessagesShell>
    </Suspense>
  );
}
