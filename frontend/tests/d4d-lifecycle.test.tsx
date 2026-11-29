import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { ReviewQueue } from "@/components/admin/domains/queues";
import { NotificationItem } from "@/components/notifications/notification-item";
import { membershipBadge } from "@/components/profile/own-profile-view";
import { AffiliationsSettings } from "@/components/settings/affiliations-settings";
import { VerificationBadge } from "@/components/shared/badges";
import { TooltipProvider } from "@/components/ui/tooltip";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { MembershipOut, NotificationOut } from "@/lib/api/types";
import { canStartVerification, explainVerification } from "@/lib/verification";

// D4d · alumni verification and trust lifecycle. Fictional data only.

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

function setup(node: ReactNode, role: "user" | "admin" = "user") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(qk.me, { id: "me", role, status: "active", email_verified: true });
  return {
    user: userEvent.setup(),
    ...render(
      <QueryClientProvider client={client}>
        <TooltipProvider>{node}</TooltipProvider>
      </QueryClientProvider>,
    ),
  };
}

function ok<T>(data: T) {
  return Promise.resolve({ data, response: new Response(null, { status: 200 }) }) as never;
}

function membership(overrides: Partial<MembershipOut> = {}): MembershipOut {
  return {
    id: "m1",
    university: { id: "u1", slug: "fictional-valley-college", name: "Fictional Valley College", short_name: "FVC" },
    relationship: "alumni",
    is_primary: true,
    is_public: true,
    is_transfer: false,
    verification_status: "expired",
    verification_detail: "extended",
    verified_at: "2024-03-10T10:00:00Z",
    verified_domain: "valley.example.net",
    verification_expires_at: "2025-03-10T10:00:00Z",
    verification_extended_until: "2030-03-10T10:00:00Z",
    verification_scope: "institution",
    created_at: "2024-03-01T10:00:00Z",
    updated_at: "2026-11-20T10:00:00Z",
    ...overrides,
  } as MembershipOut;
}

const base = {
  university_name: "Fictional Valley College",
  university_short_name: "FVC",
  relationship: "alumni",
  verified: true,
  verification_current: false,
  verified_domain: "valley.example.net",
  verified_at: "2024-03-10T10:00:00Z",
};

describe("D4d-3 · a historical alumni verification is labelled as past", () => {
  it("says past verification, never current mailbox control", () => {
    setup(
      <>
        <VerificationBadge affiliation={{ ...base, verification_basis: "historical" }} inert />
        <VerificationBadge affiliation={{ ...base, verification_basis: "historical" }} compact inert />
      </>,
    );
    expect(screen.getByText("Past verification: valley.example.net email · Mar 2024")).toBeInTheDocument();
    expect(screen.getByText("Past email verification")).toBeInTheDocument();
    expect(screen.queryByText(/^Verified /)).not.toBeInTheDocument();
  });

  it("explains what a past verification doesn't show", async () => {
    const { user } = setup(<VerificationBadge affiliation={{ ...base, verification_basis: "historical" }} />);
    await user.tab();
    const tips = await screen.findAllByText(/doesn.t show they still have that mailbox, that they graduated, or which campus/);
    expect(tips.length).toBeGreaterThan(0);
  });

  it("a current verification is unchanged", () => {
    setup(<VerificationBadge affiliation={{ ...base, verification_current: true, verification_basis: "current" }} inert />);
    expect(screen.getByText("Verified valley.example.net email · Mar 2024")).toBeInTheDocument();
  });
});

describe("the member's own badge and card", () => {
  it("shows a badge only for a current or historical verification", () => {
    expect(membershipBadge(membership({ verification_detail: "extended" }))).toMatchObject({
      verified: true,
      verification_current: false,
      verification_basis: "historical",
    });
    expect(membershipBadge(membership({ verification_detail: "verified", verification_status: "verified" }))).toMatchObject({
      verified: true,
      verification_current: true,
      verification_basis: "current",
    });
    // A plain expired claim (e.g. verified as an applicant, now an alum) is self-reported.
    expect(membershipBadge(membership({ verification_detail: "expired" }))).toMatchObject({ verified: false, verification_basis: null });
  });

  it("explains an extended claim with its dates and offers to verify again", () => {
    const note = explainVerification(membership());
    expect(note?.text).toBe(
      "Past verification from Mar 2024. While you're listed as an alum it shows as a past verification until Mar 2030, not as current access to that mailbox. Verify again with a current school address if you have one.",
    );
    expect(canStartVerification("extended")).toBe(true);
  });

  it("the affiliation card shows it", async () => {
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      path === "/api/v1/memberships" ? ok([membership()]) : ok({ paused: false, accepted_email_domains: [] })) as never);
    setup(<AffiliationsSettings />);
    expect(await screen.findByText(/Past verification from Mar 2024/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Renew verification/ })).toBeEnabled();
    expect(screen.getByText(/Past verification: valley\.example\.net email · Mar 2024/)).toBeInTheDocument();
  });
});

describe("D4d-7 · expiry notice", () => {
  it("renders with its own icon and the server's wording", () => {
    const notice = {
      id: "n1",
      type: "verification_expired",
      actor: null,
      data: {},
      title: "Your valley.example.net email verification for FVC has expired",
      body: "Your badge no longer shows.",
      link: "/settings/affiliations",
      read_at: null,
      created_at: "2026-11-29T10:00:00Z",
    } as unknown as NotificationOut;
    setup(
      <ul>
        <NotificationItem notification={notice} />
      </ul>,
    );
    expect(screen.getByText(/has expired/)).toBeInTheDocument();
  });
});

describe("D4d-6 · review-queue finder", () => {
  it("asks only for suspended verifications whose domain and link are approved again", async () => {
    const get = vi.spyOn(api, "GET").mockImplementation(() => ok({ items: [], total: 0, limit: 25, offset: 0 }));
    const { user } = setup(<ReviewQueue />, "admin");
    await user.click(await screen.findByLabelText("Only those whose domain and link are approved again"));
    await waitFor(() =>
      expect(get).toHaveBeenLastCalledWith("/api/v1/admin/verification-reviews", {
        params: { query: { state: "suspended", limit: 25, offset: 0, restorable: true } },
      }),
    );
  });
});
