import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { VerificationSwitchCard } from "@/components/admin/domains/verification-switch";
import { NotificationItem } from "@/components/notifications/notification-item";
import { AffiliationsSettings } from "@/components/settings/affiliations-settings";
import { VerificationBadge } from "@/components/shared/badges";
import { TooltipProvider } from "@/components/ui/tooltip";
import { api } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { MembershipOut, NotificationOut } from "@/lib/api/types";
import { canStartVerification, domainFromAddress, explainVerification } from "@/lib/verification";

// D4c · member school-email verification. Fictional institutions and domains only.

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

function setup(node: ReactNode, role: "user" | "moderator" | "admin" = "user") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(qk.me, { id: "me", role, status: "active", email_verified: true });
  return {
    client,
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

function failure(status: number, code: string, message: string, details?: unknown) {
  return Promise.resolve({ error: { error: { code, message, details } }, response: new Response(null, { status }) }) as never;
}

function membership(overrides: Partial<MembershipOut> = {}): MembershipOut {
  return {
    id: "m1",
    university: { id: "u1", slug: "fictional-valley-college", name: "Fictional Valley College", short_name: "FVC" },
    relationship: "enrolled",
    is_primary: true,
    is_public: true,
    is_transfer: false,
    verification_status: "unverified",
    verification_detail: "unverified",
    created_at: "2026-11-20T10:00:00Z",
    updated_at: "2026-11-20T10:00:00Z",
    ...overrides,
  } as MembershipOut;
}

/** GET handler for the affiliations page: memberships, the university, availability. */
function serve(memberships: MembershipOut[], paused = false) {
  return vi.spyOn(api, "GET").mockImplementation(((path: string) => {
    if (path === "/api/v1/memberships") return ok(memberships);
    if (path === "/api/v1/verification/availability") return ok({ paused });
    if (path === "/api/v1/universities/{slug}") return ok({ accepted_email_domains: [] });
    return ok({});
  }) as never);
}

describe("D4c-1 · only a domain ever leaves the browser for a review request", () => {
  it("extracts and normalizes the domain from a typed address", () => {
    expect(domainFromAddress("Casey.Fennick@Fictional.Example.NET.")).toBe("fictional.example.net");
    expect(domainFromAddress("  fictional.example.net ")).toBe("fictional.example.net");
    expect(domainFromAddress("casey@localhost")).toBeNull();
    expect(domainFromAddress("casey@")).toBeNull();
    expect(domainFromAddress("two words.example.net")).toBeNull();
  });
});

describe("explaining my own claim", () => {
  it("says what each state means, without saying why staff acted", () => {
    expect(explainVerification(membership({ verification_detail: "suspended" }))?.text).toBe(
      "Verification paused while we review this school's email domain. You don't need to do anything now.",
    );
    expect(explainVerification(membership({ verification_detail: "pending_review" }))?.text).toMatch(/reviewing this school's email domain/);
    expect(explainVerification(membership({ verification_detail: "needs_reverification" }))?.text).toBe(
      "Please verify your school email again.",
    );
    expect(explainVerification(membership({ verification_detail: "verified", verification_scope: "institution" }))).toBeNull();
    expect(explainVerification(membership({ verification_detail: "unverified" }))).toBeNull();
  });

  it("explains a shared domain, naming the group only when the server gives one", () => {
    const named = explainVerification(
      membership({ verification_detail: "verified", verification_scope: "shared", shared_group_name: "Fictional District" }),
    );
    expect(named?.text).toMatch(/shared by Fictional District/);
    expect(named?.text).toMatch(/not which campus you attend/);
    const unnamed = explainVerification(membership({ verification_detail: "verified", verification_scope: "shared" }));
    expect(unnamed?.text).toMatch(/shared across a district or system/);
  });

  it("offers verification only where the member can act", () => {
    expect(["unverified", "expired", "needs_reverification"].every((d) => canStartVerification(d as never))).toBe(true);
    expect(["verified", "pending_review", "suspended"].some((d) => canStartVerification(d as never))).toBe(false);
  });
});

describe("D4c-3 · shared-domain badges", () => {
  const base = {
    university_name: "Fictional Valley College",
    university_short_name: "FVC",
    relationship: "enrolled",
    verified: true,
    verification_current: true,
    verified_domain: "district.example.net",
    verified_at: "2026-03-10T10:00:00Z",
  };

  it("keeps the badge style and adds an explicit shared qualifier", () => {
    setup(<VerificationBadge affiliation={{ ...base, verification_scope: "shared", shared_group_name: "Fictional District" }} inert />);
    expect(screen.getByText("Verified district.example.net email (shared by Fictional District) · Mar 2026")).toBeInTheDocument();
  });

  it("says shared without a group name when none is authoritative, and compact stays short", () => {
    setup(
      <>
        <VerificationBadge affiliation={{ ...base, verification_scope: "shared" }} inert />
        <VerificationBadge affiliation={{ ...base, verification_scope: "shared" }} compact inert />
      </>,
    );
    expect(screen.getByText("Verified district.example.net email (shared) · Mar 2026")).toBeInTheDocument();
    expect(screen.getByText("Verified email (shared)")).toBeInTheDocument();
  });

  it("explains that a shared mailbox doesn't show the campus", async () => {
    const { user } = setup(<VerificationBadge affiliation={{ ...base, verification_scope: "shared", shared_group_name: "Fictional District" }} />);
    await user.tab();
    const tip = await screen.findAllByText(/doesn’t show which campus they attend/);
    expect(tip.length).toBeGreaterThan(0);
  });

  it("an institution badge is unchanged", () => {
    setup(<VerificationBadge affiliation={{ ...base, verification_scope: "institution" }} inert />);
    expect(screen.getByText("Verified district.example.net email · Mar 2026")).toBeInTheDocument();
  });
});

describe("my affiliations page", () => {
  it("a suspended claim explains itself and offers no verify button", async () => {
    serve([membership({ verification_detail: "suspended", verified_domain: "valley.example.net" })]);
    setup(<AffiliationsSettings />);
    expect(await screen.findByText(/Verification paused while we review/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Verify/ })).not.toBeInTheDocument();
  });

  it("a cleared claim asks the member to verify again", async () => {
    serve([membership({ verification_detail: "needs_reverification", verification_detail_reason: "staff_cleared" })]);
    setup(<AffiliationsSettings />);
    expect(await screen.findByRole("button", { name: "Verify again" })).toBeEnabled();
    expect(screen.getByText("Please verify your school email again.")).toBeInTheDocument();
    expect(screen.queryByText(/staff_cleared|cleared by/i)).not.toBeInTheDocument();
  });

  it("while verification is paused the dialog says so up front", async () => {
    serve([membership()], true);
    const { user } = setup(<AffiliationsSettings />);
    await user.click(await screen.findByRole("button", { name: "Verify school email" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(/Verifying school emails is paused for now/)).toBeInTheDocument();
    expect(within(dialog).queryByLabelText("School email")).not.toBeInTheDocument();
  });

  it("an unaccepted domain can be sent for review, as the domain only", async () => {
    serve([membership()]);
    const post = vi
      .spyOn(api, "POST")
      .mockImplementationOnce(() =>
        failure(400, "domain_not_accepted", "This email domain isn't accepted.", { domain: "valley.example.net", can_request_review: true }),
      )
      .mockImplementationOnce(() => ok({ status: "received" }, 202));
    const { user } = setup(<AffiliationsSettings />);
    await user.click(await screen.findByRole("button", { name: "Verify school email" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(await within(dialog).findByLabelText("School email"), "Casey.Fennick@Valley.Example.NET");
    await user.click(within(dialog).getByRole("button", { name: /Send code/ }));
    expect(await within(dialog).findByText(/addresses for FVC yet/)).toBeInTheDocument();
    expect(within(dialog).getByText(/We send the domain only/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Ask UniBridge to review this domain" }));
    expect(await within(dialog).findByText(/We'll let you know if/)).toBeInTheDocument();
    const [path, init] = post.mock.calls[1] as unknown as [string, unknown];
    expect(path).toBe("/api/v1/domain-requests");
    expect(init).toEqual({ body: { university_id: "u1", domain: "valley.example.net" } });
    expect(JSON.stringify(init)).not.toMatch(/casey|@/i);
  });

  it("a domain that can't be reviewed just shows the error", async () => {
    serve([membership()]);
    vi.spyOn(api, "POST").mockImplementationOnce(() =>
      failure(400, "domain_not_accepted", "Use your FVC email address.", { domain: "gmail.com", can_request_review: false }),
    );
    const { user } = setup(<AffiliationsSettings />);
    await user.click(await screen.findByRole("button", { name: "Verify school email" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(await within(dialog).findByLabelText("School email"), "casey@gmail.com");
    await user.click(within(dialog).getByRole("button", { name: /Send code/ }));
    expect(await within(dialog).findByText("Use your FVC email address.")).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: /Ask UniBridge/ })).not.toBeInTheDocument();
  });
});

describe("D4c-2 · the verification switch", () => {
  it("is shown to administrators only", () => {
    const get = vi.spyOn(api, "GET");
    const { container } = setup(<VerificationSwitchCard />, "moderator");
    expect(container).toBeEmptyDOMElement();
    expect(get).not.toHaveBeenCalled();
  });

  it("pausing needs a reason and goes through step-up", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok({ paused: false, forced: false }));
    const post = vi.spyOn(api, "POST").mockImplementation(((path: string) =>
      path === "/api/v1/admin/verification-switch"
        ? ok({ paused: true, forced: false, reason: "Fictional drill", changed_at: "2026-11-28T10:00:00Z", request_id: "req-1" })
        : ok(null, 204)) as never);
    const { user } = setup(<VerificationSwitchCard />, "admin");
    expect(await screen.findByText("On")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Pause verification" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Pause school-email verification?" });
    const confirm = within(dialog).getByRole("button", { name: "Pause" });
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText("Reason"), "Fictional drill");
    await user.click(confirm);
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/admin/verification-switch", { body: { paused: true, reason: "Fictional drill" } }),
    );
    expect(await screen.findByText("Paused")).toBeInTheDocument();
  });

  it("explains a server-forced pause and offers no button", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok({ paused: true, forced: true }));
    setup(<VerificationSwitchCard />, "admin");
    expect(await screen.findByText(/server configuration is holding verification off/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /verification/ })).not.toBeInTheDocument();
  });
});

describe("D4c-5 · verification notifications", () => {
  it("render with their own icons and the server's wording", () => {
    const notice = (type: string, title: string): NotificationOut =>
      ({
        id: type,
        type,
        actor: null,
        data: {},
        title,
        body: null,
        link: "/settings/affiliations",
        read_at: null,
        created_at: "2026-11-28T10:00:00Z",
      }) as unknown as NotificationOut;
    setup(
      <ul>
        <NotificationItem notification={notice("verification_suspended", "Your valley.example.net email verification is paused")} />
        <NotificationItem notification={notice("verification_cleared", "Please verify your school email for FVC again")} />
        <NotificationItem notification={notice("domain_request_decided", "We couldn't confirm valley.example.net for FVC")} />
      </ul>,
    );
    expect(screen.getByText("Your valley.example.net email verification is paused")).toBeInTheDocument();
    expect(screen.getByText("Please verify your school email for FVC again")).toBeInTheDocument();
    expect(screen.getByText("We couldn't confirm valley.example.net for FVC")).toBeInTheDocument();
  });
});

describe("D4c-2 · reconsidering a revoked domain", () => {
  const revoked = {
    id: "d-revoked",
    domain: "gone.example.net",
    status: "revoked",
    source: "staff",
    allow_subdomains: false,
    created_at: "2026-11-20T10:00:00Z",
    links: 1,
    approved_links: 0,
    shared: false,
    evidence: 1,
    qualifying_evidence: 1,
    has_open_requests: true,
    dismissed_by_import: false,
    rediscovered: false,
    previously_rejected: false,
    link_details: [
      {
        university_id: "u1",
        university_name: "Fictional Valley College",
        university_slug: "fictional-valley-college",
        scope: "institution",
        status: "approved",
        created_at: "2026-11-20T10:00:00Z",
        proposed_by_import: false,
      },
    ],
    evidence_items: [],
    events: [
      { id: "e1", event: "verifications_suspended", reason: "domain_revoked", affected_count: 2, actor_role: "admin", created_at: "2026-11-21T10:00:00Z" },
    ],
    verifications: { suspended: 2 },
  };

  async function detail(role: "moderator" | "admin") {
    const { DomainDetailView } = await import("@/components/admin/domains/domain-detail");
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      path === "/api/v1/admin/email-domains/{domain_id}" ? ok(revoked) : ok({ items: [], total: 0, limit: 25, offset: 0 })) as never);
    return setup(<DomainDetailView domainId="d-revoked" />, role);
  }

  it("only administrators are offered reconsideration, which is explained as a new record", async () => {
    await detail("admin");
    expect(await screen.findByRole("button", { name: "Reconsider" })).toBeEnabled();
    expect(screen.getByText(/Members asked UniBridge to reconsider this revoked domain/)).toBeInTheDocument();
    expect(screen.getByText(/never restores suspended verifications/)).toBeInTheDocument();
    // A revoked domain is final: no link actions, and system reasons read as words.
    expect(screen.queryByRole("button", { name: /(Remove|Revoke) link to/ })).not.toBeInTheDocument();
    expect(screen.getByText("Its domain was revoked")).toBeInTheDocument();
    expect(screen.queryByText(/domain_revoked/)).not.toBeInTheDocument();
  });

  it("moderators don't see it", async () => {
    await detail("moderator");
    await screen.findByText(/Members asked UniBridge to reconsider/);
    expect(screen.queryByRole("button", { name: "Reconsider" })).not.toBeInTheDocument();
  });

  it("the request queue marks a reconsideration request", async () => {
    const { RequestQueue } = await import("@/components/admin/domains/queues");
    vi.spyOn(api, "GET").mockImplementation(() =>
      ok({
        items: [
          {
            domain: "gone.example.net",
            university_id: "u1",
            university_name: "Fictional Valley College",
            email_domain_id: "d-revoked",
            candidate_status: "revoked",
            reconsideration: true,
            requests: null,
            few_requests: true,
            first_requested_at: "2026-11-20T10:00:00Z",
            last_requested_at: "2026-11-21T10:00:00Z",
          },
        ],
        total: 1,
        limit: 25,
        offset: 0,
      }),
    );
    setup(<RequestQueue />, "moderator");
    expect(await screen.findByText(/Reconsideration request: this domain was revoked/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open revoked domain" })).toHaveAttribute("href", "/admin/domains/d-revoked");
  });
});
