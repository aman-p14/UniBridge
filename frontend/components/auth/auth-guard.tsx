"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Container } from "@/components/layout/container";
import { CardListSkeleton } from "@/components/shared/states";
import { ErrorState } from "@/components/shared/states";
import { useMe } from "@/hooks/use-me";

/**
 * Client-side guard for app pages. `proxy.ts` already redirects visitors without a session
 * cookie; this handles expired/revoked sessions and members who haven't finished onboarding.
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
  const { data: me, isLoading, isError, error, refetch } = useMe();
  const router = useRouter();

  const needsLogin = !isLoading && !isError && !me;
  const needsOnboarding = Boolean(me && requireOnboarding && !me.onboarding_completed);
  const forbidden = Boolean(me && staffOnly && me.role !== "moderator" && me.role !== "admin");

  useEffect(() => {
    if (needsLogin) {
      // Read the location here rather than via `usePathname`, which suspends on dynamic routes.
      // The hash is kept so token links (e.g. /verify-university#token=…) survive signing in.
      const { pathname, search, hash } = window.location;
      router.replace(`/login?next=${encodeURIComponent(`${pathname}${search}`)}${hash}`);
    } else if (needsOnboarding) router.replace("/onboarding");
    else if (forbidden) router.replace("/dashboard");
  }, [needsLogin, needsOnboarding, forbidden, router]);

  if (isError) {
    return (
      <Container className="py-16">
        <ErrorState error={error} onRetry={() => void refetch()} />
      </Container>
    );
  }
  if (isLoading || needsLogin || needsOnboarding || forbidden) {
    return (
      <Container className="py-10">
        <CardListSkeleton count={3} />
      </Container>
    );
  }
  return <>{children}</>;
}
