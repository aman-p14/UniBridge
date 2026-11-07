"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, MailCheck } from "lucide-react";
import Link from "next/link";

import { AuthHeader } from "@/components/auth/auth-header";
import { TokenLoading, TokenProblem } from "@/components/auth/token-states";
import { FormError } from "@/components/shared/form-error";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useHashToken, useResetOnNewToken } from "@/hooks/use-hash-token";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage, isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";

/** `/confirm-email-change#token=…`: switches the account's sign-in email (no session needed). */
export function ConfirmEmailChangeView() {
  const token = useHashToken();
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const confirm = useMutation({
    mutationFn: (value: string) =>
      unwrap(api.POST("/api/v1/auth/confirm-email-change", { body: { token: value } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.me }),
  });
  useResetOnNewToken(token, confirm.reset);

  if (token === undefined) return <TokenLoading />;
  const settingsLink = (
    <Button asChild>
      <Link href={me ? "/settings/account" : "/login"}>{me ? "Back to account settings" : "Sign in"}</Link>
    </Button>
  );
  if (token === null) {
    return (
      <TokenProblem
        title="This confirmation link is incomplete"
        description="Open the link from the email we sent to your new address."
        action={settingsLink}
      />
    );
  }
  if (confirm.isError && isApiError(confirm.error) && confirm.error.code === "invalid_token") {
    return (
      <TokenProblem
        title="This link is invalid or expired"
        description="Email-change links work once and expire after 24 hours. Start the change again from account settings."
        action={settingsLink}
      />
    );
  }
  if (confirm.isSuccess) {
    return (
      <div className="space-y-6">
        <AuthHeader
          icon={CircleCheck}
          title="Email updated"
          description="Use your new address the next time you sign in. We let your previous address know about the change."
        />
        {settingsLink}
      </div>
    );
  }
  return (
    <div className="space-y-6">
      <AuthHeader
        icon={MailCheck}
        title="Confirm your new email"
        description="This address will become your UniBridge sign-in and notification email."
      />
      <FormError message={confirm.isError ? errorMessage(confirm.error) : undefined} />
      <Button size="lg" className="w-full" disabled={confirm.isPending} onClick={() => confirm.mutate(token)}>
        {confirm.isPending ? <Spinner /> : null}
        Confirm new email
      </Button>
    </div>
  );
}
