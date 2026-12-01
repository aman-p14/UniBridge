import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import type { ReactNode } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { AffiliationsSettings } from "@/components/settings/affiliations-settings";
import { TooltipProvider } from "@/components/ui/tooltip";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { MembershipOut, VerificationDeliveryStatus } from "@/lib/api/types";
import { deliveryNotice, deliveryStillMoving } from "@/lib/verification";

// D4e-5 · the member learns, neutrally, when a code couldn't be delivered. Fictional data only.

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/settings/affiliations",
  useSearchParams: () => new URLSearchParams(),
}));

beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(() => vi.restoreAllMocks());

function setup(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(qk.me, { id: "me", role: "user", status: "active", email_verified: true });
  return {
    user: userEvent.setup(),
    ...render(
      <QueryClientProvider client={client}>
        <TooltipProvider>{node}</TooltipProvider>
      </QueryClientProvider>,
    ),
  };
}

function ok<T>(data: T, status = 200) {
  return Promise.resolve({ data, response: new Response(null, { status }) }) as never;
}

const membership = {
  id: "m1",
  university: { id: "u1", slug: "fictional-valley-college", name: "Fictional Valley College", short_name: "FVC" },
  relationship: "student",
  is_primary: true,
  is_public: true,
  is_transfer: false,
  verification_status: "unverified",
  verification_detail: "unverified",
  verified_at: null,
  verified_domain: null,
  verification_expires_at: null,
  verification_scope: null,
  created_at: "2026-11-01T10:00:00Z",
  updated_at: "2026-11-01T10:00:00Z",
} as unknown as MembershipOut;

function mockApi(statuses: VerificationDeliveryStatus[]) {
  const queue = [...statuses];
  const get = vi.spyOn(api, "GET").mockImplementation(((path: string) => {
    if (path === "/api/v1/memberships") return ok([membership]);
    if (path === "/api/v1/verification/availability") return ok({ paused: false });
    if (path === "/api/v1/universities/{slug}") return ok({ accepted_email_domains: ["valley.example.net"] });
    if (path === "/api/v1/verifications/{verification_id}/delivery") return ok({ status: queue.shift() ?? statuses.at(-1) });
    return ok({});
  }) as never);
  const post = vi.spyOn(api, "POST").mockImplementation((() =>
    ok({ verification_id: "v1", masked_email: "ca•••@valley.example.net", expires_at: "2026-11-29T12:30:00Z" }, 201)) as never);
  return { get, post };
}

async function sendCode(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: /Verify school email/ }));
  await user.type(await screen.findByLabelText("School email"), "casey@valley.example.net");
  await user.click(screen.getByRole("button", { name: /Send code/ }));
}

describe("D4e-5 · delivery status in the verify dialog", () => {
  it("says a code is being sent, then sent", async () => {
    mockApi(["sent"]);
    const { user } = setup(<AffiliationsSettings />);
    await sendCode(user);
    expect(await screen.findByText(/We sent/)).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("explains an undeliverable address neutrally and offers to change it", async () => {
    const { get } = mockApi(["undeliverable"]);
    const { user } = setup(<AffiliationsSettings />);
    await sendCode(user);
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent("We couldn't deliver a code to that address. Check it, or try another address.");
    expect(status).not.toHaveTextContent(/bounce|reject|block|complain|spam/i);
    expect(screen.getByRole("button", { name: /Use a different email/ })).toBeEnabled();
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith("/api/v1/verifications/{verification_id}/delivery", {
        params: { path: { verification_id: "v1" } },
      }),
    );
  });

  it("offers a new code when we couldn't send it", async () => {
    const { post } = mockApi(["not_sent"]);
    const { user } = setup(<AffiliationsSettings />);
    await sendCode(user);
    await user.click(await screen.findByRole("button", { name: /Send a new code/ }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  });
});

describe("accessibility", () => {
  it("the undeliverable state has no axe violations and is announced", async () => {
    mockApi(["undeliverable"]);
    const { user } = setup(<AffiliationsSettings />);
    await sendCode(user);
    const status = await screen.findByRole("status");
    const dialog = screen.getByRole("dialog");
    expect(dialog).toContainElement(status);
    // jsdom can't compute colors; contrast is covered by the design tokens and visual review.
    const results = await axe.run(dialog, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);
  });
});

describe("deliveryNotice", () => {
  it("is silent while sending and once sent", () => {
    expect(deliveryNotice("sending")).toBeNull();
    expect(deliveryNotice("sent")).toBeNull();
    expect(deliveryNotice("closed")).toBeNull();
    expect(deliveryNotice(undefined)).toBeNull();
  });

  it("polls only while the email is moving", () => {
    expect(deliveryStillMoving(undefined)).toBe(true);
    expect(deliveryStillMoving("sending")).toBe(true);
    expect(deliveryStillMoving("delayed")).toBe(true);
    for (const settled of ["sent", "undeliverable", "not_sent", "closed"] as const) {
      expect(deliveryStillMoving(settled)).toBe(false);
    }
  });
});
