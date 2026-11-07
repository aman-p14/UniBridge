import type { Metadata } from "next";
import { Suspense } from "react";

import { ConversationView } from "@/components/messages/conversation-view";
import { LineSkeleton } from "@/components/shared/states";

export const metadata: Metadata = {
  title: "Conversation",
};

export default function ConversationPage({ params }: PageProps<"/messages/[id]">) {
  return (
    <Suspense fallback={<LineSkeleton lines={6} className="p-4" />}>
      {params.then(({ id }) => (
        <ConversationView conversationId={id} />
      ))}
    </Suspense>
  );
}
