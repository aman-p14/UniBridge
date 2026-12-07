"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { MailCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { AuthHeader } from "@/components/auth/auth-header";
import { ResendVerificationButton } from "@/components/auth/resend-verification-button";
import { TokenLoading, TokenProblem } from "@/components/auth/token-states";
import { FormError } from "@/components/shared/form-error";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useHashToken, useResetOnNewToken } from "@/hooks/use-hash-token";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage, isApiError } from "@/lib/api/errors";
import { takePostAuthPath } from "@/lib/post-auth-redirect";
import { sessionMutationKey, startSession } from "@/lib/session-ending";

/**
 * `/verify-email#token=…`: confirming signs the member in (new session). Confirmation is an
 * explicit click so link scanners and React's dev double-effects can't spend the single-use token.
 */
export function VerifyEmailView() {
  const token = useHashToken();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data: me, isLoading: meLoading } = useMe();

  const verify = useMutation({
    mutationKey: sessionMutationKey("verify-email"),
    mutationFn: (value: string) => unwrap(api.POST("/api/v1/auth/verify-email", { body: { token: value } })),
    onSuccess: (signedIn) => {
      startSession(queryClient, signedIn);
      // Onboarding (if needed) sends the member on to where they were headed.
      router.replace(signedIn.onboarding_completed ? takePostAuthPath() : "/onboarding");
    },
  });
  useResetOnNewToken(token, verify.reset);

  if (token === undefined || (token === null && meLoading)) return <TokenLoading />;

  const alreadyConfirmed = (
    <TokenProblem
      title="Your email is already confirmed"
      description="There's nothing more to do here."
      action={
        <Button asChild>
          <Link href="/dashboard">Go to your dashboard</Link>
        </Button>
      }
    />
  );

  if (token === null) {
    if (me && me.email_verified) return alreadyConfirmed;
    if (me) {
      return (
        <div className="space-y-6">
          <AuthHeader
            icon={MailCheck}
            title="Confirm your email"
            description={
              <>
                To confirm <span className="font-medium text-foreground">{me.email}</span>, open the link in the
                confirmation email. If it hasn&apos;t arrived after a few minutes, check your spam folder or request a
                new link.
              </>
            }
          />
          <ResendVerificationButton email={me.email} />
          <div className="space-y-2 border-t pt-6">
            <p className="text-sm text-muted-foreground">
              Meanwhile you can explore universities and set up your profile. Asking, answering and contacting
              students need a confirmed email.
            </p>
            <Button variant="outline" asChild>
              <Link href="/dashboard">Continue to UniBridge</Link>
            </Button>
          </div>
        </div>
      );
    }
    return (
      <TokenProblem
        title="This confirmation link is incomplete"
        description="Open the link from your email again. If it has expired, sign in to request a new one."
        action={
          <Button asChild>
            <Link href="/login?next=%2Fverify-email">Sign in</Link>
          </Button>
        }
      />
    );
  }

  if (verify.isError && isApiError(verify.error) && verify.error.code === "invalid_token") {
    // A spent link from a member who has since confirmed isn't a problem: say they're done.
    if (me?.email_verified) return alreadyConfirmed;
    return (
      <TokenProblem
        title="This link is invalid or expired"
        description="Confirmation links work once and expire after 48 hours, and requesting a new link makes earlier ones stop working. If you already confirmed your email, just sign in."
        action={
          me ? (
            <ResendVerificationButton email={me.email} variant="default" />
          ) : (
            <Button asChild>
              <Link href="/login?next=%2Fverify-email">Sign in to get a new link</Link>
            </Button>
          )
        }
      />
    );
  }

  const pending = verify.isPending || verify.isSuccess;
  return (
    <div className="space-y-6">
      <AuthHeader
        icon={MailCheck}
        title="Confirm your email"
        description="Confirm your address to finish creating your account. You'll be signed in on this device."
      />
      <FormError message={verify.isError ? `Your email isn't confirmed yet. ${errorMessage(verify.error)}` : undefined} />
      <Button size="lg" className="w-full" disabled={pending} onClick={() => verify.mutate(token)}>
        {pending ? <Spinner /> : null}
        Confirm my email
      </Button>
    </div>
  );
}
