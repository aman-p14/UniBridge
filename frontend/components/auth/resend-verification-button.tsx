"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { MailCheck } from "lucide-react";
import type { ComponentProps } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import { toastError } from "@/lib/forms";

/** Sends a fresh account-verification link to the signed-in member (earlier links stop working). */
export function ResendVerificationButton({
  email,
  ...props
}: { email?: string } & Omit<ComponentProps<typeof Button>, "onClick">) {
  const queryClient = useQueryClient();
  const resend = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/resend-verification")),
    onSuccess: (result) => {
      if (result.status === "already_verified") {
        toast.success("Your email is already verified.");
        void queryClient.invalidateQueries({ queryKey: qk.me });
      } else {
        toast.success(email ? `We sent a new link to ${email}.` : "We sent you a new verification link.");
      }
    },
    onError: (error) => toastError(error, "We couldn't send a new link. Please try again."),
  });
  return (
    <Button variant="outline" disabled={resend.isPending} onClick={() => resend.mutate()} {...props}>
      {resend.isPending ? <Spinner /> : <MailCheck />}
      Resend verification email
    </Button>
  );
}
