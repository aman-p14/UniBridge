import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { AppFooter } from "@/components/layout/app-footer";
import { SiteHeader } from "@/components/layout/site-header";
import { ContributionsCard } from "@/components/questions/contributions";
import { TooltipProvider } from "@/components/ui/tooltip";
import { api } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { DEFAULT_SUPPORT_EMAIL, productionConfigProblems } from "@/lib/deploy-config";
import { siteConfig } from "@/lib/site";

// Hardening batch 5: launch-critical application gaps.

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/dashboard",
  useSearchParams: () => new URLSearchParams(),
}));

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(() => vi.restoreAllMocks());

function wrap(node: ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return render(
    <QueryClientProvider client={client}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("5A · support address in production", () => {
  it("local and E2E builds (no ENVIRONMENT) keep the development default", () => {
    expect(productionConfigProblems({})).toEqual([]);
    expect(productionConfigProblems({ NODE_ENV: "production" })).toEqual([]);
    expect(siteConfig.supportEmail).toBe(DEFAULT_SUPPORT_EMAIL);
  });

  it("a production deployment refuses a missing, placeholder or malformed address", () => {
    expect(productionConfigProblems({ ...DEPLOYED, NEXT_PUBLIC_SUPPORT_EMAIL: undefined })).toHaveLength(1);
    expect(productionConfigProblems({ ...DEPLOYED, NEXT_PUBLIC_SUPPORT_EMAIL: "  " })).toHaveLength(1);
    expect(productionConfigProblems({ ...DEPLOYED, NEXT_PUBLIC_SUPPORT_EMAIL: "support@unibridge.example" })[0]).toMatch(/real address/);
    expect(productionConfigProblems({ ...DEPLOYED, NEXT_PUBLIC_SUPPORT_EMAIL: "not-an-email" })).toHaveLength(1);
  });

  it("staging is checked like production", () => {
    const staging = { ...DEPLOYED, ENVIRONMENT: "staging", STAGING_ACCESS_CREDENTIALS: `team:${"p".repeat(24)}` };
    expect(productionConfigProblems(staging)).toEqual([]);
    expect(productionConfigProblems({ ...staging, NEXT_PUBLIC_SUPPORT_EMAIL: undefined })).toHaveLength(1);
    expect(productionConfigProblems({ ENVIRONMENT: "development" })).toEqual([]);
  });

  it("a complete configuration with a real address passes", () => {
    expect(productionConfigProblems(DEPLOYED)).toEqual([]);
  });
});

// A complete, well-formed deployed web configuration (fictional values).
const DEPLOYED = {
  ENVIRONMENT: "production",
  NEXT_PUBLIC_SUPPORT_EMAIL: "help@unibridge.org",
  API_PROXY_SECRET: "x".repeat(48),
  API_PROXY_TARGET: "http://unibridge-api:8000",
  STAFF_API_PROXY_TARGET: "http://unibridge-staff-api:8000",
  API_INTERNAL_URL: "http://unibridge-api:8000",
  NEXT_PUBLIC_SITE_URL: "https://unibridge.org",
};

describe("production web configuration", () => {
  it("names every missing setting, and no secret value", () => {
    const problems = productionConfigProblems({ ENVIRONMENT: "production", NEXT_PUBLIC_SUPPORT_EMAIL: "help@unibridge.org" });
    expect(problems.map((p) => p.split(" ")[0])).toEqual(["API_PROXY_SECRET", "API_PROXY_TARGET", "STAFF_API_PROXY_TARGET", "API_INTERNAL_URL", "NEXT_PUBLIC_SITE_URL"]);
  });

  it("requires a proxy secret as long as the API's", () => {
    const short = productionConfigProblems({ ...DEPLOYED, API_PROXY_SECRET: "too-short-secret" });
    expect(short).toHaveLength(1);
    expect(short[0]).toMatch(/^API_PROXY_SECRET/);
    expect(short[0]).not.toContain("too-short-secret");
  });

  it("requires real API addresses, and a staff target separate from the public API", () => {
    expect(productionConfigProblems({ ...DEPLOYED, API_PROXY_TARGET: "unibridge-api:8000" })[0]).toMatch(/^API_PROXY_TARGET/);
    expect(productionConfigProblems({ ...DEPLOYED, API_INTERNAL_URL: "ftp://unibridge-api" })[0]).toMatch(/^API_INTERNAL_URL/);
    expect(productionConfigProblems({ ...DEPLOYED, STAFF_API_PROXY_TARGET: "http://unibridge-api:8000/" })[0]).toMatch(/must be the staff service/);
  });

  it("keeps staging behind its access gate, and production open", () => {
    const staging = { ...DEPLOYED, ENVIRONMENT: "staging" };
    expect(productionConfigProblems(staging)[0]).toMatch(/^STAGING_ACCESS_CREDENTIALS .* required on staging/);
    expect(productionConfigProblems({ ...staging, STAGING_ACCESS_CREDENTIALS: "team:short" })).toHaveLength(1);
    expect(productionConfigProblems({ ...staging, STAGING_ACCESS_CREDENTIALS: `team:${"p".repeat(24)}` })).toEqual([]);
    const locked = productionConfigProblems({ ...DEPLOYED, STAGING_ACCESS_CREDENTIALS: `team:${"p".repeat(24)}` });
    expect(locked).toHaveLength(1);
    expect(locked[0]).toMatch(/must not be set in production/);
    expect(locked[0]).not.toContain("p".repeat(24));
  });

  it("requires an https site address and a numeric proxy-hop count", () => {
    expect(productionConfigProblems({ ...DEPLOYED, NEXT_PUBLIC_SITE_URL: "http://unibridge.org" })[0]).toMatch(/^NEXT_PUBLIC_SITE_URL/);
    expect(productionConfigProblems({ ...DEPLOYED, TRUSTED_PROXY_HOPS: "1" })).toEqual([]);
    expect(productionConfigProblems({ ...DEPLOYED, TRUSTED_PROXY_HOPS: "one" })[0]).toMatch(/^TRUSTED_PROXY_HOPS/);
  });
});

describe("5C · footer on signed-in pages", () => {
  it("links the policies, guidelines and the configured support address", () => {
    render(<AppFooter />);
    const footer = screen.getByRole("contentinfo");
    for (const [name, href] of [
      ["Privacy", "/privacy"],
      ["Terms", "/terms"],
      ["Community guidelines", "/guidelines"],
      ["How verification works", "/how-it-works#verification"],
    ]) {
      expect(within(footer).getByRole("link", { name })).toHaveAttribute("href", href);
    }
    expect(within(footer).getByRole("link", { name: siteConfig.supportEmail })).toHaveAttribute("href", `mailto:${siteConfig.supportEmail}`);
    expect(footer).toHaveClass("group-has-[[data-thread-open]]/app:max-lg:hidden");
  });
});

describe("5D · outage notice", () => {
  const NOTICE = /^We can't reach UniBridge right now, so some things won't load\. If you were signed in, your session hasn't been cleared\. We'll keep trying\.$/;

  it("appears only when the sign-in state is unknown, and claims neither signed in nor out", async () => {
    vi.spyOn(api, "GET").mockImplementation((() => Promise.reject(new ApiError(0, undefined, "unreachable"))) as never);
    const client = new QueryClient({ defaultOptions: { queries: { retry: 1, retryDelay: 60_000 } } });
    wrap(<SiteHeader />, client);
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent(NOTICE);
  });

  it("is absent while the first check is pending and for a confirmed member", async () => {
    vi.spyOn(api, "GET").mockImplementation((() => new Promise(() => {})) as never);
    const { unmount } = wrap(<SiteHeader />);
    expect(screen.queryByText(NOTICE)).toBeNull();
    unmount();
    vi.restoreAllMocks();
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      path === "/api/v1/auth/me"
        ? Promise.resolve({ data: { id: "me", display_name: "Avery", email: "a@x.org", role: "user", status: "active", email_verified: true, onboarding_completed: true }, response: new Response(null, { status: 200 }) })
        : new Promise(() => {})) as never);
    const { container } = wrap(<SiteHeader />);
    await waitFor(() => expect(container.querySelector("[data-auth-state]")).toHaveAttribute("data-auth-state", "signed-in"));
    expect(screen.queryByText(NOTICE)).toBeNull();
  });
});

describe("5F · profile contributions", () => {
  it("recent questions and answers render no literal separators (nothing can dangle when wrapping)", async () => {
    vi.spyOn(api, "GET").mockImplementation((() =>
      Promise.resolve({
        data: {
          questions: 2,
          answers: 1,
          accepted_answers: 1,
          helpful_votes: 0,
          recent_questions: [
            { id: "q1", title: "Does UT Dallas accept transfer credit for Calculus I taken at a community college?", university: { id: "u", slug: "ut-dallas", name: "The University of Texas at Dallas", short_name: "UT Dallas" }, created_at: "2026-11-01T10:00:00Z" },
            { id: "q2", title: "A question with no university", university: null, created_at: "2026-11-01T10:00:00Z" },
          ],
          recent_answers: [{ id: "a1", question_id: "q3", question_title: "How heavy is first-year CS?", is_accepted: true, created_at: "2026-11-02T10:00:00Z" }],
        },
        response: new Response(null, { status: 200 }),
      })) as never);
    wrap(<ContributionsCard userId="me" name="Avery" own />);
    const list = await screen.findByRole("heading", { name: "Recent questions" });
    const card = list.closest("[data-slot=card]")!;
    expect(card.textContent).not.toContain("·");
    expect(within(card as HTMLElement).getByText("UT Dallas")).toBeInTheDocument();
    expect(within(card as HTMLElement).getByText("Accepted")).toBeInTheDocument();
  });
});
