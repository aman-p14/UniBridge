import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { Bell, Lock, UserCog } from "lucide-react";
import type { ReactNode } from "react";
import { renderToString } from "react-dom/server";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { FooterLinks } from "@/components/layout/footer-links";
import { SiteHeader } from "@/components/layout/site-header";
import { SubNav, type SubNavItem } from "@/components/layout/sub-nav";
import { TooltipProvider } from "@/components/ui/tooltip";
import { api } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";

// Hardening batch 4: shared layout and usability.

let pathname = "/settings/privacy";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => pathname,
  useSearchParams: () => new URLSearchParams(),
}));

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(() => {
  vi.restoreAllMocks();
  pathname = "/settings/privacy";
});

function wrap(node: ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return render(
    <QueryClientProvider client={client}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );
}

const me = { id: "me", display_name: "Avery Morales", email: "a@example.com", role: "user", status: "active", email_verified: true, onboarding_completed: true };

describe("4B · shared sub-navigation", () => {
  const items: SubNavItem[] = [
    { href: "/settings/account", label: "Account", icon: UserCog },
    { href: "/settings/privacy", label: "Privacy", icon: Lock },
    { href: "/settings/notifications", label: "Notifications", icon: Bell },
  ];

  it("lists every item, marks only the current page, and wraps instead of scrolling sideways", () => {
    wrap(<SubNav label="Settings" items={items} vertical />);
    const nav = screen.getByRole("navigation", { name: "Settings" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((l) => l.textContent)).toEqual(["Account", "Privacy", "Notifications"]);
    expect(within(nav).getByRole("link", { name: "Privacy" })).toHaveAttribute("aria-current", "page");
    expect(links.filter((l) => l.hasAttribute("aria-current"))).toHaveLength(1);
    const list = within(nav).getByRole("list");
    expect(list).toHaveClass("flex-wrap");
    expect(list.className).not.toMatch(/overflow-x-auto/);
  });

  it("prefix items stay current on deeper pages (a report under Reports)", () => {
    pathname = "/admin/reports/123";
    wrap(
      <SubNav
        label="Moderation"
        items={[
          { href: "/admin", label: "Overview", icon: UserCog },
          { href: "/admin/reports", label: "Reports", icon: Lock, prefix: true },
        ]}
      />,
    );
    expect(screen.getByRole("link", { name: "Reports" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute("aria-current");
  });
});

describe("4D · footer account links", () => {
  const links = [{ href: "/guidelines", label: "Community guidelines" }];

  it("signed out: Create an account and Sign in", () => {
    const client = new QueryClient();
    client.setQueryData(qk.me, null);
    wrap(<FooterLinks links={links} account />, client);
    expect(screen.getByRole("link", { name: "Create an account" })).toHaveAttribute("href", "/register");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
    expect(screen.getByRole("link", { name: "Community guidelines" })).toBeInTheDocument();
  });

  it("signed in: the dashboard and profile instead, never Create an account", async () => {
    const client = new QueryClient();
    client.setQueryData(qk.me, me);
    wrap(<FooterLinks links={links} account />, client);
    expect(await screen.findByRole("link", { name: "Your dashboard" })).toHaveAttribute("href", "/dashboard");
    expect(screen.getByRole("link", { name: "Your profile" })).toHaveAttribute("href", "/profile");
    expect(screen.queryByRole("link", { name: "Create an account" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
  });

  it("server HTML is the signed-out set even when the member is known (no hydration mismatch)", () => {
    const client = new QueryClient();
    client.setQueryData(qk.me, me);
    const html = renderToString(
      <QueryClientProvider client={client}>
        <FooterLinks links={links} account />
      </QueryClientProvider>,
    );
    expect(html).toContain("Create an account");
    expect(html).not.toContain("Your dashboard");
  });
});

describe("4E · header while the sign-in check can't complete", () => {
  it("first check: a placeholder, no account controls", () => {
    vi.spyOn(api, "GET").mockImplementation((() => new Promise(() => {})) as never);
    const { container } = wrap(<SiteHeader />);
    expect(container.querySelector("[data-auth-state]")).toHaveAttribute("data-auth-state", "checking");
    expect(screen.queryByRole("link", { name: "Get started" })).toBeNull();
  });

  it("after a failed check (API unreachable): visitor controls, no member UI, nothing cleared", async () => {
    const get = vi.spyOn(api, "GET").mockImplementation((() => Promise.reject(new ApiError(0, undefined, "We couldn't reach UniBridge."))) as never);
    // One retry, far in the future: the query stays "loading" with one failure, as in production.
    const client = new QueryClient({ defaultOptions: { queries: { retry: 1, retryDelay: 60_000 } } });
    const { container } = wrap(<SiteHeader />, client);
    await waitFor(() => expect(container.querySelector("[data-auth-state]")).toHaveAttribute("data-auth-state", "unknown"));
    expect(screen.getByRole("link", { name: "Get started" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Account menu/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Notifications/ })).toBeNull();
    expect(get).toHaveBeenCalledTimes(1);
    // The member's cached state isn't wiped: nothing wrote to the me query.
    expect(client.getQueryData(qk.me)).toBeUndefined();
  });

  it("a confirmed member gets their controls", async () => {
    vi.spyOn(api, "GET").mockImplementation(((path: string) => {
      if (path === "/api/v1/auth/me") return Promise.resolve({ data: me, response: new Response(null, { status: 200 }) });
      return new Promise(() => {});
    }) as never);
    const { container } = wrap(<SiteHeader />);
    await waitFor(() => expect(container.querySelector("[data-auth-state]")).toHaveAttribute("data-auth-state", "signed-in"));
    expect(screen.queryByRole("link", { name: "Get started" })).toBeNull();
    await act(async () => {});
  });
});
