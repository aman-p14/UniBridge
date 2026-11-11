"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { useHydrated } from "@/hooks/use-hydrated";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { Me } from "@/lib/api/types";
import { toastError } from "@/lib/forms";
import { clearOnboardingDraft } from "@/lib/onboarding-draft";

/** The signed-in member, or `null` when signed out. The API is the source of truth. */
export function useMe() {
  return useQuery({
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
    // Unfinished onboarding answers belong to this account only: forget them with the session.
    clearOnboardingDraft();
    queryClient.clear();
    queryClient.setQueryData(qk.me, null);
    router.push("/");
    router.refresh();
  };
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/logout")),
    onSuccess: signedOut,
    onError: (error) => {
      // 401: the session was already gone, so the browser is signed out either way. Anything
      // else (offline, CSRF failure) left the session valid: say so instead of pretending.
      if (isApiError(error) && error.status === 401) signedOut();
      else toastError(error, "We couldn't sign you out. Please try again.");
    },
  });
}
