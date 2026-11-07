"use client";

import { MessageSquare } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useOpenConversation } from "@/hooks/use-messages";
import { errorMessage } from "@/lib/api/errors";

/**
 * "Message" for a connected member. Render it only when the API says messaging is allowed
 * (`viewer_context.can_message`, or a live connection card); the server checks again anyway.
 * With a known conversation it's a plain link; otherwise it asks the API to open the pair's
 * conversation (never a second one) and then navigates.
 */
export function MessageButton({
  userId,
  name,
  conversationId,
  size = "default",
  variant = "outline",
}: {
  userId: string;
  name: string;
  conversationId?: string | null;
  size?: "default" | "sm";
  variant?: "outline" | "default";
}) {
  const router = useRouter();
  const open = useOpenConversation();
  // Accessible name "Message Taylor" (the space must sit outside the sr-only span).
  const label = (
    <>
      <MessageSquare /> Message <span className="sr-only">{name}</span>
    </>
  );
  if (conversationId) {
    return (
      <Button variant={variant} size={size} asChild>
        <Link href={`/messages/${conversationId}`}>{label}</Link>
      </Button>
    );
  }
  return (
    <Button
      variant={variant}
      size={size}
      disabled={open.isPending}
      onClick={() =>
        open.mutate(userId, {
          onSuccess: (conversation) => router.push(`/messages/${conversation.id}`),
          onError: (error) => toast.error(errorMessage(error, "We couldn't open this conversation.")),
        })
      }
    >
      {open.isPending ? <Spinner /> : null}
      {label}
    </Button>
  );
}
