import { isServer, MutationCache, QueryCache, QueryClient, type QueryKey } from "@tanstack/react-query";

import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";

function makeQueryClient(): QueryClient {
  /**
   * A `not_authenticated` answer anywhere means the session ended while the page was open
   * (expired, revoked from another device, cookie cleared). Re-check who is signed in so the
   * header and AuthGuard react, instead of leaving stale signed-in UI on screen.
   * (`invalid_credentials`, e.g. a wrong current password, is not a lost session.)
   */
  const onError = (error: unknown, key?: QueryKey) => {
    // A suspension that starts while a page is open behaves the same way (useMe → signed out).
    const ended = isApiError(error) && (error.code === "not_authenticated" || error.code === "account_suspended");
    if (ended && key?.[0] !== qk.me[0]) {
      void client.invalidateQueries({ queryKey: qk.me });
    }
  };
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError: (error, query) => onError(error, query.queryKey) }),
    mutationCache: new MutationCache({ onError: (error) => onError(error) }),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: true,
        refetchIntervalInBackground: false,
        retry: (failureCount, error) => {
          // Client errors (401/403/404/422...) won't fix themselves on retry.
          if (isApiError(error) && error.status >= 400 && error.status < 500) return false;
          return failureCount < 2;
        },
      },
      mutations: { retry: false },
    },
  });
  return client;
}

let browserQueryClient: QueryClient | undefined;

/** One client per browser session; a fresh one per server render. */
export function getQueryClient(): QueryClient {
  if (isServer) return makeQueryClient();
  browserQueryClient ??= makeQueryClient();
  return browserQueryClient;
}
