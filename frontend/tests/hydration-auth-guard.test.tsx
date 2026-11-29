import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, type ReactNode } from "react";
import { createRoot, hydrateRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthGuard } from "@/components/auth/auth-guard";
import { Container } from "@/components/layout/container";
import { CardListSkeleton } from "@/components/shared/states";
import { useMe } from "@/hooks/use-me";
import { api } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";

/*
 * Hydration reliability (D4c §8b): the server never has the member, so it renders AuthGuard's
 * loading skeleton. In the browser the header's own /auth/me can land in the shared cache before
 * a streamed section hydrates; a guard that reads that cache during hydration renders different
 * HTML (React #418, "HTML"). These tests server-render, then hydrate with the cache in each state
 * a real page can be in, and fail on any recoverable hydration error.
 */

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace, push: vi.fn(), prefetch: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/questions/ask",
  useSearchParams: () => new URLSearchParams(),
}));
// The real routes' own content and chrome, reduced to markers: these tests are about the guard.
vi.mock("@/components/questions/ask-question-form", () => ({ AskQuestionForm: () => <form aria-label="Ask a question" /> }));
vi.mock("@/components/layout/site-header", () => ({ SiteHeader: () => <header>header</header> }));
vi.mock("@/components/layout/app-footer", () => ({ AppFooter: () => <footer>footer</footer> }));
vi.mock("@/components/layout/mobile-tab-bar", () => ({ MobileTabBar: () => null }));
vi.mock("@/components/layout/theme-toggle", () => ({ ThemeToggle: () => null }));
vi.mock("@/components/onboarding/onboarding-exit", () => ({ OnboardingExit: () => null }));

const MEMBER = { id: "me", role: "user", status: "active", onboarding_completed: true, email_verified: true };
const PRIVATE = <section aria-label="Private member content">private</section>;

type CacheState = "empty" | "member" | "signed-out" | "outage" | "needs-onboarding" | "staff";

async function cacheFor(state: CacheState): Promise<QueryClient> {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 60_000 } } });
  if (state === "member") client.setQueryData(qk.me, MEMBER);
  if (state === "staff") client.setQueryData(qk.me, { ...MEMBER, role: "admin" });
  if (state === "needs-onboarding") client.setQueryData(qk.me, { ...MEMBER, onboarding_completed: false });
  if (state === "signed-out") client.setQueryData(qk.me, null); // what useMe stores for a 401
  if (state === "outage") {
    await client.prefetchQuery({ queryKey: qk.me, queryFn: () => Promise.reject(new ApiError(0, undefined, "unreachable")) });
  }
  return client;
}

/** Server render with an empty cache (as in production), then hydrate with `state` already cached. */
async function hydrate(tree: (client: QueryClient) => ReactNode, state: CacheState) {
  const html = renderToString(tree(new QueryClient()));
  const container = document.createElement("div");
  container.innerHTML = html;
  document.body.appendChild(container);
  const client = await cacheFor(state);
  const errors: string[] = [];
  await act(async () => {
    hydrateRoot(container, tree(client), { onRecoverableError: (error) => errors.push(String((error as Error).message)) });
  });
  // Let the post-hydration render and effects settle.
  await act(async () => {
    await Promise.resolve();
  });
  return { html, container, errors };
}

function guarded(children: ReactNode, props: Partial<Parameters<typeof AuthGuard>[0]> = {}) {
  return function GuardedTree(client: QueryClient) {
    return (
      <QueryClientProvider client={client}>
        <AuthGuard {...props}>{children}</AuthGuard>
      </QueryClientProvider>
    );
  };
}

beforeEach(() => {
  replace.mockReset();
  // A refetch on mount must not hit the network; an outage stays an outage.
  vi.spyOn(api, "GET").mockImplementation((() => Promise.reject(new TypeError("offline"))) as never);
});

afterEach(() => {
  document.body.innerHTML = "";
  vi.restoreAllMocks();
});

describe("the test harness detects the original mismatch", () => {
  // The pre-fix guard (plain useMe() read during hydration), kept here only to prove the harness
  // reports the exact error seen in E2E. Not used by the app.
  function PreFixGuard({ children }: { children: ReactNode }) {
    const { data: me, isLoading } = useMe();
    if (isLoading || !me) {
      return (
        <Container className="py-10">
          <CardListSkeleton count={3} />
        </Container>
      );
    }
    return <>{children}</>;
  }

  it("a guard that reads cached member data while hydrating fails hydration", async () => {
    const tree = (client: QueryClient) => (
      <QueryClientProvider client={client}>
        <PreFixGuard>{PRIVATE}</PreFixGuard>
      </QueryClientProvider>
    );
    const { errors } = await hydrate(tree, "member");
    expect(errors.some((m) => /server rendered HTML didn't match the client/.test(m))).toBe(true);
  });
});

describe("AuthGuard hydrates identically to its server render", () => {
  it.each<CacheState>(["empty", "member", "signed-out", "outage", "needs-onboarding", "staff"])(
    "cache state %s: no hydration error",
    async (state) => {
      const { errors } = await hydrate(guarded(PRIVATE), state);
      expect(errors).toEqual([]);
    },
  );

  it("never server-renders private content", () => {
    for (const props of [{}, { requireOnboarding: false }, { staffOnly: true }]) {
      const html = renderToString(guarded(PRIVATE, props)(new QueryClient()));
      expect(html).not.toContain("Private member content");
      expect(html).toContain('aria-busy="true"');
    }
  });

  it("a returning member sees the page right after hydration", async () => {
    const { container } = await hydrate(guarded(PRIVATE), "member");
    expect(container.querySelector('[aria-label="Private member content"]')).not.toBeNull();
    expect(replace).not.toHaveBeenCalled();
  });

  it("a signed-out visitor never sees private content and is sent to sign in", async () => {
    const { container } = await hydrate(guarded(PRIVATE), "signed-out");
    expect(container.querySelector('[aria-label="Private member content"]')).toBeNull();
    expect(replace).toHaveBeenCalledWith(expect.stringMatching(/^\/login\?next=/));
  });

  it("while the member is still loading, the skeleton stays and nothing redirects", async () => {
    vi.spyOn(api, "GET").mockImplementation((() => new Promise(() => {})) as never);
    const { container } = await hydrate(guarded(PRIVATE), "empty");
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="Private member content"]')).toBeNull();
    expect(replace).not.toHaveBeenCalled();
  });

  it("an API outage shows the error state, never private content, and doesn't redirect", async () => {
    const { container } = await hydrate(guarded(PRIVATE), "outage");
    // useMe retries on mount, then settles back on the outage.
    await vi.waitFor(() => expect(container.textContent).toMatch(/couldn't reach UniBridge/));
    expect(container.querySelector('[aria-label="Private member content"]')).toBeNull();
    expect(replace).not.toHaveBeenCalled();
  });

  it("a member who hasn't finished onboarding is sent there", async () => {
    const { container } = await hydrate(guarded(PRIVATE), "needs-onboarding");
    expect(container.querySelector('[aria-label="Private member content"]')).toBeNull();
    expect(replace).toHaveBeenCalledWith("/onboarding");
  });

  it("the onboarding layout's guard lets an unfinished member in", async () => {
    const { container, errors } = await hydrate(guarded(PRIVATE, { requireOnboarding: false }), "needs-onboarding");
    expect(errors).toEqual([]);
    expect(container.querySelector('[aria-label="Private member content"]')).not.toBeNull();
    expect(replace).not.toHaveBeenCalled();
  });

  it("staff-only pages keep members out", async () => {
    const { container } = await hydrate(guarded(PRIVATE, { staffOnly: true }), "member");
    expect(container.querySelector('[aria-label="Private member content"]')).toBeNull();
    expect(replace).toHaveBeenCalledWith("/dashboard");
  });

  it("client-side navigation (no hydration) shows cached content at once", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    const client = await cacheFor("member");
    await act(async () => {
      createRoot(container).render(guarded(PRIVATE)(client));
    });
    expect(container.querySelector('[aria-label="Private member content"]')).not.toBeNull();
  });
});

describe("the guarded routes hydrate cleanly with the member already cached", () => {
  it("/questions/ask", async () => {
    const { default: AskQuestionPage } = await import("@/app/(public)/questions/ask/page");
    const tree = (client: QueryClient) => (
      <QueryClientProvider client={client}>
        <AskQuestionPage />
      </QueryClientProvider>
    );
    const { html, container, errors } = await hydrate(tree, "member");
    expect(errors).toEqual([]);
    expect(html).not.toContain('aria-label="Ask a question"');
    expect(container.querySelector('form[aria-label="Ask a question"]')).not.toBeNull();
  });

  it("authenticated application routes (the (app) layout)", async () => {
    const { default: AppLayout } = await import("@/app/(app)/layout");
    const tree = (client: QueryClient) => (
      <QueryClientProvider client={client}>
        <AppLayout>{PRIVATE}</AppLayout>
      </QueryClientProvider>
    );
    for (const state of ["member", "signed-out", "outage"] as const) {
      const { errors } = await hydrate(tree, state);
      expect(errors, state).toEqual([]);
    }
  });

  it("onboarding routes (the onboarding layout)", async () => {
    const { default: OnboardingLayout } = await import("@/app/onboarding/layout");
    const tree = (client: QueryClient) => (
      <QueryClientProvider client={client}>
        <OnboardingLayout>{PRIVATE}</OnboardingLayout>
      </QueryClientProvider>
    );
    for (const state of ["needs-onboarding", "member", "signed-out"] as const) {
      const { errors } = await hydrate(tree, state);
      expect(errors, state).toEqual([]);
    }
  });
});
