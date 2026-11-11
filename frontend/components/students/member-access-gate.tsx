"use client";

import { MailWarning, ShieldAlert } from "lucide-react";

import { ResendVerificationButton } from "@/components/auth/resend-verification-button";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { useMe } from "@/hooks/use-me";
import { isApiError } from "@/lib/api/errors";

/**
 * Browsing other members requires a verified account email and an unrestricted account
 * (API guard `VerifiedUser`). Renders the right explanation for an error from such an endpoint.
 */
export function MemberAccessError({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (isApiError(error) && error.code === "email_not_verified") return <VerifyEmailPrompt />;
  if (isApiError(error) && error.code === "account_restricted") {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Your account is restricted"
        description="While your account is restricted you can't browse members, post or message. Contact support if you think this is a mistake."
      />
    );
  }
  return <ErrorState error={error} onRetry={onRetry} />;
}

/** Shown instead of member data while the account email is unconfirmed. */
export function VerifyEmailPrompt() {
  const { data: me } = useMe();
  return (
    <EmptyState
      icon={MailWarning}
      title="Verify your email to see members"
      description={
        me
          ? `To keep members safe from scraping and spam, browsing profiles needs a confirmed email. Look for the confirmation email for ${me.email}, or request a new link.`
          : "To keep members safe, browsing profiles needs a confirmed email address."
      }
      action={<ResendVerificationButton email={me?.email} />}
    />
  );
}
