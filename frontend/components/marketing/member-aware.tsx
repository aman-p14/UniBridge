"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import type { ComponentProps } from "react";

import { Button } from "@/components/ui/button";
import { useMeAfterHydration } from "@/hooks/use-me";

/** Where a university email is added and verified. */
export const AFFILIATIONS_SETTINGS = "/settings/affiliations";

/** Sign-up first, then on to `path` once the account is ready (`/register` honours `next`). */
export const registerThen = (path: string) => `/register?next=${encodeURIComponent(path)}`;

/** Sign-up first, then on to adding and verifying a university email. */
export const REGISTER_THEN_VERIFY = registerThen(AFFILIATIONS_SETTINGS);

/**
 * A link to a page that needs an account: members go straight there, visitors sign up first and land
 * there afterwards (never on a "Welcome back" sign-in screen). Visitors are the default until the
 * session is known, because marketing pages render before it is.
 */
function AccountLink({ to, ...props }: Omit<ComponentProps<typeof Link>, "href"> & { to: string }) {
  const { data: me } = useMeAfterHydration();
  return <Link {...props} href={me ? to : registerThen(to)} />;
}

/** "Verify your university email". */
export function VerifyEmailLink(props: Omit<ComponentProps<typeof Link>, "href">) {
  return <AccountLink {...props} to={AFFILIATIONS_SETTINGS} />;
}

/** "Ask a question": asking in public works even before anyone has verified. */
export function AskQuestionLink(props: Omit<ComponentProps<typeof Link>, "href">) {
  return <AccountLink {...props} to="/questions/ask" />;
}

/** The closing actions: sign-up for visitors, the dashboard for members. Browsing needs neither. */
export function StartActions() {
  const { data: me } = useMeAfterHydration();
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-base text-pretty">
        {me ? "You're signed in. Pick up where you left off." : "Browse without an account, and sign up to ask, answer and connect."}
      </p>
      <div className="flex shrink-0 flex-col gap-3 sm:flex-row">
        <Button size="lg" asChild>
          {me ? (
            <Link href="/dashboard">
              Go to your dashboard <ArrowRight />
            </Link>
          ) : (
            <Link href="/register">
              Create a free account <ArrowRight />
            </Link>
          )}
        </Button>
        <Button size="lg" variant="outline" asChild>
          <Link href="/universities">Explore universities</Link>
        </Button>
      </div>
    </div>
  );
}
