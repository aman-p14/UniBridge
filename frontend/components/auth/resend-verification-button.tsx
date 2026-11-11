"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { MailCheck } from "lucide-react";
import { useState, type ComponentProps } from "react";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage, isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import { formatTime } from "@/lib/format";
import { cn } from "@/lib/utils";

type Outcome = { kind: "requested" | "already" | "error"; text: string };

/** What happened, in words that don't overclaim: the API accepting a request isn't a delivered email. */
function failureText(error: unknown): string {
  if (isApiError(error) && error.status === 0) {
    return "We couldn't reach UniBridge, so no new link was requested. Check your connection and try again.";
  }
  if (isApiError(error) && error.status >= 500) {
    return "Something went wrong on our side, so no new link was requested. Please try again in a moment.";
  }
  return errorMessage(error, "No new link was requested. Please try again.");
}

/**
 * Asks for a fresh account-confirmation link for the signed-in member (earlier links stop working).
 * The outcome stays on screen in a status line rather than a passing toast, and says only what is
 * known: a new link was requested, not that it arrived.
 */
export function ResendVerificationButton({
  email,
  className,
  ...props
}: { email?: string } & Omit<ComponentProps<typeof Button>, "onClick">) {
  const queryClient = useQueryClient();
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const resend = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/resend-verification")),
    onMutate: () => setOutcome(null),
    onSuccess: (result) => {
      if (result.status === "already_verified") {
        setOutcome({ kind: "already", text: "Your email is already confirmed." });
        void queryClient.invalidateQueries({ queryKey: qk.me });
        return;
      }
      const to = email ? ` for ${email}` : "";
      setOutcome({
        kind: "requested",
        text: `New link requested${to} at ${formatTime(new Date())}. It can take a few minutes to arrive, so check your spam folder too. Earlier links no longer work.`,
      });
    },
    onError: (error) => setOutcome({ kind: "error", text: failureText(error) }),
  });
  return (
    <div className={cn("space-y-2", className)}>
      <Button variant="outline" disabled={resend.isPending} onClick={() => resend.mutate()} {...props}>
        {resend.isPending ? <Spinner /> : <MailCheck />}
        Send a new confirmation link
      </Button>
      <p role="status" className={cn("text-sm text-pretty", outcome?.kind === "error" ? "text-destructive" : "text-muted-foreground", !outcome && "sr-only")}>
        {outcome?.text ?? ""}
      </p>
    </div>
  );
}
