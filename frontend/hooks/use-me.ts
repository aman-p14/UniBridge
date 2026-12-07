"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { useHydrated } from "@/hooks/use-hydrated";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { Me } from "@/lib/api/types";
import { toastError } from "@/lib/forms";
import {
  finishSessionEnd,
  hidePrivateViews,
  LOGOUT_MUTATION_KEY,
  restorePrivateViews,
  settleInFlight,
  useSessionEnding,
} from "@/lib/session-ending";

/**
 * The signed-in member, or `null` when signed out. The API is the source of truth. While a
 * session is ending (`lib/session-ending`), it is `null` at once, so signed-in views unmount
 * before the session's data is dropped.
 */
export function useMe() {
  const ending = useSessionEnding();
  const query = useQuery({
    queryKey: qk.me,
    queryFn: async (): Promise<Me | null> => {
      try {
        return await unwrap(api.GET("/api/v1/auth/me"));
      } catch (error) {
        if (isApiError(error) && (error.status === 401 || error.code === "account_suspended")) {
          return null;
        }
        throw error;
      }
    },
    staleTime: 60_000,
  });
  return ending ? { ...query, data: null } : query;
}

/**
 * `useMe` for components inside server-streamed Suspense boundaries: reports "loading" until
 * hydration finishes so the first client render matches the server HTML (see `useHydrated`).
 */
export function useMeAfterHydration(): { data: Me | null | undefined; isLoading: boolean } {
  const hydrated = useHydrated();
  const { data, isLoading } = useMe();
  return hydrated ? { data, isLoading } : { data: undefined, isLoading: true };
}

export function useIsStaff(me: Me | null | undefined): boolean {
  return me?.role === "moderator" || me?.role === "admin";
}

export function useLogout() {
  const queryClient = useQueryClient();
  const router = useRouter();
  const signedOut = () => {
    // Every cached query and the unfinished onboarding answers belong to this account only.
    finishSessionEnd(queryClient);
    // Only a navigation: no server component reads the session, so there is nothing to refresh.
    // A refresh here fetched the home page a second time, overlapping the push, and nothing
    // signals when that second load ends; leaving the page during it is reported as a failed load.
    router.push("/");
  };
  return useMutation({
    mutationKey: LOGOUT_MUTATION_KEY,
    mutationFn: async () => {
      // Signed-in views unmount first (nothing of theirs can fetch any more), and requests already
      // on their way finish while the session is still valid.
      hidePrivateViews();
      await settleInFlight(queryClient);
      return unwrap(api.POST("/api/v1/auth/logout"));
    },
    onSuccess: signedOut,
    onError: (error) => {
      // 401: the session was already gone, so the browser is signed out either way. Anything
      // else (offline, CSRF failure) left the session valid: say so instead of pretending.
      if (isApiError(error) && error.status === 401) signedOut();
      else {
        restorePrivateViews();
        toastError(error, "We couldn't sign you out. Please try again.");
      }
    },
  });
}
