"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Container } from "@/components/layout/container";
import { CardListSkeleton } from "@/components/shared/states";
import { ErrorState } from "@/components/shared/states";
import { useHydrated } from "@/hooks/use-hydrated";
import { useMe } from "@/hooks/use-me";
import { registerAuthGuard, useSessionEnding } from "@/lib/session-ending";

/**
 * Client-side guard for app pages. `proxy.ts` already redirects visitors without a session
 * cookie; this handles expired/revoked sessions and members who haven't finished onboarding.
 *
 * Hydration: the server never has the member, so it always renders the loading skeleton. In the
 * browser the header's own `/auth/me` can fill the shared cache before this section hydrates, so
 * until hydration finishes the guard renders that same skeleton (`useHydrated`, as
 * `useMeAfterHydration` does) instead of what the cache says. Otherwise React finds different
 * HTML and reports #418. Redirects and access decisions are unchanged: they run in effects, after
 * hydration, from the real query state, and nothing guarded renders before the member is known.
 */
export function AuthGuard({
  children,
  requireOnboarding = true,
  staffOnly = false,
}: {
  children: ReactNode;
  requireOnboarding?: boolean;
  staffOnly?: boolean;
}) {
  const hydrated = useHydrated();
  const { data: me, isLoading, isError, error, refetch } = useMe();
  const router = useRouter();
  // Signing out: render the placeholder and go nowhere; the sign-out navigates (lib/session-ending).
  const ending = useSessionEnding();
  useEffect(() => registerAuthGuard(), []);

  const needsLogin = !isLoading && !isError && !me;
  const needsOnboarding = Boolean(me && requireOnboarding && !me.onboarding_completed);
  const forbidden = Boolean(me && staffOnly && me.role !== "moderator" && me.role !== "admin");

  useEffect(() => {
    if (ending) return;
    if (needsLogin) {
      // Read the location here rather than via `usePathname`, which suspends on dynamic routes.
      // The hash is kept so token links (e.g. /verify-university#token=…) survive signing in.
      const { pathname, search, hash } = window.location;
      router.replace(`/login?next=${encodeURIComponent(`${pathname}${search}`)}${hash}`);
    } else if (needsOnboarding) router.replace("/onboarding");
    else if (forbidden) router.replace("/dashboard");
  }, [ending, needsLogin, needsOnboarding, forbidden, router]);

  if (!hydrated || ending) return <GuardSkeleton />;
  if (isError) {
    return (
      <Container className="py-16">
        <ErrorState error={error} onRetry={() => void refetch()} />
      </Container>
    );
  }
  if (isLoading || needsLogin || needsOnboarding || forbidden) return <GuardSkeleton />;
  return <>{children}</>;
}

function GuardSkeleton() {
  return (
    <Container className="py-10">
      <CardListSkeleton count={3} />
    </Container>
  );
}
