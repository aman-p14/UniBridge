import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { localDateInput } from "@/components/admin/domains/domain-forms";
import { approveBlocker, DomainDetailView, linkApproveBlocker, STAFF_PROPOSED_NOTE } from "@/components/admin/domains/domain-detail";
import { actionErrorMessage, DomainsNav, requestCountText } from "@/components/admin/domains/domain-ui";
import { ImpactDialog } from "@/components/admin/domains/impact-dialog";
import { isStepUpCancelled, isStepUpRequired, rateLimitMessage, StepUpCancelledError, useStepUp } from "@/components/admin/domains/step-up";
import { ReviewQueue } from "@/components/admin/domains/queues";
import { api } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { DomainLinkOut, EmailDomainDetail, EvidenceOut } from "@/lib/api/types";

// D4b · staff email-domain review UI. Fictional domains and institutions only.

// Stage C: the browser passkey ceremony is @simplewebauthn/browser's; tests stand in for the
// authenticator at that boundary and check what the dialog sends to the staff API.
const passkey = vi.hoisted(() => ({ startAuthentication: vi.fn(), startRegistration: vi.fn() }));
vi.mock("@simplewebauthn/browser", () => passkey);

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/admin/domains",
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

type Role = "moderator" | "admin";

function setup(node: ReactNode, role: Role | null = "admin") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  if (role) client.setQueryData(qk.me, { id: "me", role, status: "active" });
  return { client, user: userEvent.setup(), ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>) };
}

function ok<T>(data: T, status = 200) {
  return Promise.resolve({ data, response: new Response(null, { status }) }) as never;
}

function failure(status: number, code: string, message = "Refused", details?: unknown) {
  return Promise.resolve({ error: { error: { code, message, details } }, response: new Response(null, { status }) }) as never;
}

const apiError = (status: number, code: string, details?: unknown) => new ApiError(status, { error: { code, message: code, details } });

const UNI = "11111111-1111-4111-8111-111111111111";

function link(overrides: Partial<DomainLinkOut> = {}): DomainLinkOut {
  return {
    university_id: UNI,
    university_name: "Fictional Valley College",
    university_slug: "fictional-valley-college",
    scope: "institution",
    status: "proposed",
    created_at: "2026-11-20T10:00:00Z",
    proposed_by_import: false,
    ...overrides,
  };
}

function evidence(overrides: Partial<EvidenceOut> = {}): EvidenceOut {
  return {
    id: crypto.randomUUID(),
    kind: "student_it_documentation",
    qualifies: true,
    reference: "https://it.valley.example.net/email",
    captured_at: "2026-11-20",
    superseded: false,
    created_at: "2026-11-20T10:00:00Z",
    ...overrides,
  };
}

function domain(overrides: Partial<EmailDomainDetail> = {}): EmailDomainDetail {
  return {
    id: "d0000000-0000-4000-8000-000000000001",
    domain: "valley.example.net",
    status: "pending_review",
    source: "staff",
    allow_subdomains: false,
    created_at: "2026-11-20T10:00:00Z",
    links: 1,
    approved_links: 0,
    shared: false,
    evidence: 0,
    qualifying_evidence: 0,
    has_open_requests: false,
    dismissed_by_import: false,
    rediscovered: false,
    previously_rejected: false,
    link_details: [link()],
    evidence_items: [],
    events: [],
    verifications: {},
    ...overrides,
  };
}

describe("step-up: only an explicit reauth_required", () => {
  it("recognizes 403 reauth_required and nothing else", () => {
    expect(isStepUpRequired(apiError(403, "reauth_required"))).toBe(true);
    expect(isStepUpRequired(apiError(403, "forbidden"))).toBe(false);
    expect(isStepUpRequired(apiError(401, "reauth_required"))).toBe(false);
    expect(isStepUpRequired(apiError(401, "not_authenticated"))).toBe(false);
    expect(isStepUpRequired(apiError(429, "rate_limited"))).toBe(false);
    expect(isStepUpRequired(new Error("reauth_required"))).toBe(false);
  });

  function Harness({ op, onResult }: { op: () => Promise<string>; onResult: (value: unknown) => void }) {
    const stepUp = useStepUp();
    return (
      <>
        {stepUp.dialog}
        <button type="button" onClick={() => stepUp.run(op).then(onResult, onResult)}>
          Decide
        </button>
      </>
    );
  }

  it("runs the decision directly when no step-up is needed", async () => {
    const op = vi.fn(() => Promise.resolve("done"));
    const onResult = vi.fn();
    const { user } = setup(<Harness op={op} onResult={onResult} />);
    await user.click(screen.getByRole("button", { name: "Decide" }));
    await waitFor(() => expect(onResult).toHaveBeenCalledWith("done"));
    expect(op).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  const STEP_UP_OPTIONS = { challenge_id: "c1", options: { challenge: "Y2hhbGxlbmdl", rpId: "localhost" } };
  const ASSERTION = { id: "cred-1", rawId: "cred-1", type: "public-key", response: {} };

  function stepUpApi(verify: () => unknown) {
    return vi.spyOn(api, "POST").mockImplementation(((path: string) =>
      path === "/api/v1/staff/step-up/options" ? ok(STEP_UP_OPTIONS) : verify()) as never);
  }

  it("asks for a passkey, then retries the decision exactly once", async () => {
    passkey.startAuthentication.mockResolvedValueOnce(ASSERTION);
    const op = vi.fn().mockRejectedValueOnce(apiError(403, "reauth_required")).mockResolvedValueOnce("done");
    const post = stepUpApi(() => ok({ step_up_fresh: true }));
    const onResult = vi.fn();
    const { user } = setup(<Harness op={op} onResult={onResult} />);
    await user.click(screen.getByRole("button", { name: "Decide" }));
    const dialog = await screen.findByRole("dialog", { name: "Confirm it's you" });
    expect(within(dialog).queryByLabelText(/password/i)).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Use passkey" }));
    await waitFor(() => expect(onResult).toHaveBeenCalledWith("done"));
    expect(passkey.startAuthentication).toHaveBeenCalledWith({ optionsJSON: STEP_UP_OPTIONS.options });
    expect(post).toHaveBeenCalledWith("/api/v1/staff/step-up/verify", {
      body: { challenge_id: "c1", credential: ASSERTION },
    });
    expect(post).not.toHaveBeenCalledWith("/api/v1/auth/reauth", expect.anything());
    expect(op).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("a failed passkey check keeps the dialog open and doesn't retry", async () => {
    passkey.startAuthentication.mockResolvedValueOnce(ASSERTION);
    const op = vi.fn().mockRejectedValue(apiError(403, "reauth_required"));
    stepUpApi(() => failure(401, "staff_authentication_failed", "That passkey check didn't work. Try again."));
    const { user } = setup(<Harness op={op} onResult={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: "Decide" }));
    const dialog = await screen.findByRole("dialog", { name: "Confirm it's you" });
    await user.click(within(dialog).getByRole("button", { name: "Use passkey" }));
    expect(await within(dialog).findByText("That passkey check didn't work. Try again.")).toBeInTheDocument();
    expect(op).toHaveBeenCalledTimes(1);
  });

  it("a dismissed passkey prompt shows no error and doesn't retry", async () => {
    passkey.startAuthentication.mockRejectedValueOnce(Object.assign(new Error("dismissed"), { name: "NotAllowedError" }));
    const op = vi.fn().mockRejectedValue(apiError(403, "reauth_required"));
    stepUpApi(() => ok({}));
    const { user } = setup(<Harness op={op} onResult={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: "Decide" }));
    const dialog = await screen.findByRole("dialog", { name: "Confirm it's you" });
    await user.click(within(dialog).getByRole("button", { name: "Use passkey" }));
    await waitFor(() => expect(within(dialog).getByRole("button", { name: "Use passkey" })).toBeEnabled());
    expect(within(dialog).queryByRole("alert")).not.toBeInTheDocument();
    expect(op).toHaveBeenCalledTimes(1);
  });

  it("cancelling rejects with a quiet cancellation and never retries", async () => {
    const op = vi.fn().mockRejectedValue(apiError(403, "reauth_required"));
    const onResult = vi.fn();
    const { user } = setup(<Harness op={op} onResult={onResult} />);
    await user.click(screen.getByRole("button", { name: "Decide" }));
    const dialog = await screen.findByRole("dialog", { name: "Confirm it's you" });
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(onResult).toHaveBeenCalled());
    const [reason] = onResult.mock.calls[0]!;
    expect(reason).toBeInstanceOf(StepUpCancelledError);
    expect(isStepUpCancelled(reason)).toBe(true);
    expect(op).toHaveBeenCalledTimes(1);
  });

  it("a second reauth_required after confirming is returned, not looped", async () => {
    passkey.startAuthentication.mockResolvedValueOnce(ASSERTION);
    const op = vi.fn().mockRejectedValue(apiError(403, "reauth_required"));
    stepUpApi(() => ok({ step_up_fresh: true }));
    const onResult = vi.fn();
    const { user } = setup(<Harness op={op} onResult={onResult} />);
    await user.click(screen.getByRole("button", { name: "Decide" }));
    const dialog = await screen.findByRole("dialog", { name: "Confirm it's you" });
    await user.click(within(dialog).getByRole("button", { name: "Use passkey" }));
    await waitFor(() => expect(onResult).toHaveBeenCalled());
    expect((onResult.mock.calls[0]![0] as ApiError).code).toBe("reauth_required");
    expect(op).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("other 403s and 401s pass straight through with no dialog", async () => {
    for (const error of [apiError(403, "forbidden"), apiError(401, "not_authenticated")]) {
      const onResult = vi.fn();
      const { user, unmount } = setup(<Harness op={() => Promise.reject(error)} onResult={onResult} />);
      await user.click(screen.getByRole("button", { name: "Decide" }));
      await waitFor(() => expect(onResult).toHaveBeenCalledWith(error));
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      unmount();
    }
  });
});

describe("messages and banded counts", () => {
  it("the evidence date defaults to the viewer's own calendar day", () => {
    // 11pm on Nov 28 local time is already Nov 29 in UTC west of Greenwich.
    expect(localDateInput(new Date(2026, 10, 28, 23, 30))).toBe("2026-11-28");
    expect(localDateInput(new Date(2026, 0, 5, 0, 1))).toBe("2026-01-05");
  });

  it("rate limits say when to try again", () => {
    expect(rateLimitMessage(apiError(429, "rate_limited", { retry_after_seconds: 90 }))).toBe(
      "Too many attempts in a short time. Try again in 2 minutes.",
    );
    expect(rateLimitMessage(apiError(429, "rate_limited", { retry_after_seconds: 5 }))).toMatch(/1 minute\.$/);
    expect(actionErrorMessage(apiError(429, "rate_limited", { retry_after_seconds: 60 }))).toMatch(/Try again in 1 minute/);
    expect(actionErrorMessage(apiError(403, "forbidden"))).toBe("Only UniBridge administrators can make this decision.");
    expect(actionErrorMessage(new ApiError(0, undefined, "unreachable"))).toMatch(/couldn't reach UniBridge/);
  });

  it("request counts are exact only from three", () => {
    expect(requestCountText(null, true)).toMatch(/fewer than 3/i);
    expect(requestCountText(3, false)).toMatch(/^3 /);
    expect(requestCountText(12, false)).toMatch(/^12 /);
  });
});

describe("what can be decided, and by whom", () => {
  it("only administrators approve, and only with institution-authored evidence", () => {
    expect(approveBlocker(domain({ evidence_items: [evidence()] }), "moderator")).toBe("Only administrators make this decision.");
    expect(approveBlocker(domain(), "admin")).toMatch(/Needs institution-authored evidence/);
    // Supporting evidence (DNS, website match, .edu) never qualifies; superseded evidence doesn't count.
    expect(approveBlocker(domain({ evidence_items: [evidence({ kind: "dns_mx", qualifies: false })] }), "admin")).toMatch(/Needs/);
    expect(approveBlocker(domain({ evidence_items: [evidence({ superseded: true })] }), "admin")).toMatch(/Needs/);
    expect(approveBlocker(domain({ evidence_items: [evidence()] }), "admin")).toBeNull();
    expect(approveBlocker(domain({ status: "discovered", evidence_items: [evidence()] }), "admin")).toMatch(/under review/);
  });

  it("a link needs qualifying evidence about that institution", () => {
    const d = domain({ evidence_items: [evidence()] });
    expect(linkApproveBlocker(d, link(), "admin")).toBe("Needs institution-authored evidence about Fictional Valley College.");
    const about = domain({ evidence_items: [evidence({ university_id: UNI })] });
    expect(linkApproveBlocker(about, link(), "admin")).toBeNull();
    expect(linkApproveBlocker(about, link(), "moderator")).toBe("Only administrators make this decision.");
    const shared = link({ scope: "shared", group_id: "g1", group_name: "Fictional District" });
    expect(linkApproveBlocker(about, shared, "admin")).toMatch(/district or system/);
    expect(linkApproveBlocker(domain({ evidence_items: [evidence({ group_id: "g1" })] }), shared, "admin")).toBeNull();
  });

  it("the Reviews tab is offered to administrators only", () => {
    setup(<DomainsNav />, "moderator");
    const nav = screen.getByRole("navigation", { name: "Email domains" });
    expect(within(nav).queryByRole("link", { name: "Reviews" })).not.toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Requests" })).toBeInTheDocument();
  });

  it("administrators get the Reviews tab", () => {
    setup(<DomainsNav />, "admin");
    expect(screen.getByRole("link", { name: "Reviews" })).toHaveAttribute("href", "/admin/domains/reviews");
  });

  it("a moderator can't load the verification review queue", () => {
    const get = vi.spyOn(api, "GET");
    setup(<ReviewQueue />, "moderator");
    expect(screen.getByText("Only administrators review verifications")).toBeInTheDocument();
    expect(get).not.toHaveBeenCalled();
  });
});

describe("domain detail", () => {
  function detail(d: EmailDomainDetail, role: Role) {
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      path === "/api/v1/admin/email-domains/{domain_id}" ? ok(d) : ok({ items: [], total: 0, limit: 25, offset: 0 })) as never);
    return setup(<DomainDetailView domainId={d.id} />, role);
  }

  it("moderators see Approve disabled with the reason, and no revoke or link decisions", async () => {
    detail(domain({ evidence_items: [evidence()] }), "moderator");
    const approve = await screen.findByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled();
    expect(approve).toHaveAccessibleDescription("Only administrators make this decision.");
    expect(screen.queryByRole("button", { name: /Revoke|Retire|Reject/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve link to/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Propose link" })).toBeEnabled();
  });

  it("administrators of an approved domain get Retire and Revoke", async () => {
    detail(domain({ status: "approved", evidence_items: [evidence()] }), "admin");
    expect(await screen.findByRole("button", { name: "Revoke" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Retire" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("labels qualifying and supporting evidence and marks superseded items", async () => {
    detail(
      domain({
        evidence_items: [
          evidence({ reference: "https://it.valley.example.net/a" }),
          evidence({ kind: "dns_mx", qualifies: false, reference: "dig MX valley.example.net" }),
          evidence({ superseded: true, reference: "https://it.valley.example.net/old" }),
        ],
      }),
      "admin",
    );
    const section = await screen.findByRole("region", { name: "Evidence" });
    expect(within(section).getAllByText("Qualifies")).toHaveLength(2);
    expect(within(section).getByText("Supporting only")).toBeInTheDocument();
    expect(within(section).getByText("Superseded")).toBeInTheDocument();
  });

  it("warns about rediscovery, an earlier rejection, shared domains and staff-proposed links", async () => {
    detail(domain({ rediscovered: true, shared: true }), "admin");
    expect(await screen.findAllByText(/dismissed/i)).not.toHaveLength(0);
    expect(screen.getAllByText(/verifies that mailbox, not a specific campus/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(STAFF_PROPOSED_NOTE).length).toBeGreaterThan(0);
  });

  it("warns when the domain was rejected before", async () => {
    detail(domain({ previously_rejected: true }), "admin");
    expect(await screen.findByText(/was rejected earlier/)).toBeInTheDocument();
  });

  it("an import-proposed link carries no staff-proposed warning", async () => {
    detail(domain({ link_details: [link({ proposed_by_import: true })] }), "admin");
    await screen.findByRole("region", { name: /Institution links/ });
    expect(screen.queryByText(STAFF_PROPOSED_NOTE)).not.toBeInTheDocument();
  });

  it("the history offers each request id to copy", async () => {
    detail(
      domain({
        events: [{ id: "e1", event: "approved", created_at: "2026-11-21T10:00:00Z", actor_role: "admin", request_id: "req-fictional-123" }],
      }),
      "admin",
    );
    expect(await screen.findByRole("button", { name: "Copy request id req-fictional-123" })).toBeInTheDocument();
  });

  it("an unreachable API shows the outage state", async () => {
    vi.spyOn(api, "GET").mockImplementation((() => Promise.reject(new TypeError("network"))) as never);
    setup(<DomainDetailView domainId="d0000000-0000-4000-8000-000000000001" />, "admin");
    expect(await screen.findByText(/couldn't reach UniBridge/)).toBeInTheDocument();
  });
});

describe("revocation needs a reason, the exact domain and a current preview", () => {
  const preview = (token: string, count: number) => ({
    domain_id: "d1",
    live_verifications: count,
    by_institution: count ? { "Fictional Valley College": count } : {},
    preview_token: token,
  });

  function open() {
    const run = <T,>(op: () => Promise<T>) => op();
    return setup(
      <ImpactDialog open onOpenChange={vi.fn()} mode="revoke" domain="valley.example.net" domainId="d1" university={null} run={run} />,
      "admin",
    );
  }

  it("starts on Cancel and stays disabled until the reason and exact domain are given", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok(preview("t1", 2)));
    const { user } = open();
    const dialog = await screen.findByRole("alertdialog", { name: "Revoke valley.example.net?" });
    await waitFor(() => expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus());
    expect(await within(dialog).findByText("Fictional Valley College")).toBeInTheDocument();
    const confirm = within(dialog).getByRole("button", { name: "Revoke domain" });
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText("Reason"), "Fictional test reason");
    await user.type(within(dialog).getByLabelText(/to confirm/), "valley.example.com");
    expect(confirm).toBeDisabled();
    await user.clear(within(dialog).getByLabelText(/to confirm/));
    await user.type(within(dialog).getByLabelText(/to confirm/), "Valley.Example.NET");
    expect(confirm).toBeEnabled();
  });

  it("a stale preview is refused, reloaded and must be confirmed again", async () => {
    let token = "t1";
    const get = vi.spyOn(api, "GET").mockImplementation(() => ok(preview(token, token === "t1" ? 1 : 3)));
    const post = vi.spyOn(api, "POST").mockImplementationOnce(() => {
      token = "t2";
      return failure(409, "impact_preview_stale");
    });
    post.mockImplementationOnce(() => ok({ suspended: 3 }));
    const { user } = open();
    const dialog = await screen.findByRole("alertdialog");
    await within(dialog).findByText("Fictional Valley College");
    await user.type(within(dialog).getByLabelText("Reason"), "Fictional test reason");
    await user.type(within(dialog).getByLabelText(/to confirm/), "valley.example.net");
    await user.click(within(dialog).getByRole("button", { name: "Revoke domain" }));
    expect(await within(dialog).findByText(/Something changed since you opened this preview/)).toBeInTheDocument();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(within(dialog).getAllByText("3").length).toBeGreaterThan(0));
    expect(post.mock.calls[0]![1]).toMatchObject({ body: { confirm_domain: "valley.example.net", preview_token: "t1" } });
    await act(async () => {
      await user.click(within(dialog).getByRole("button", { name: "Revoke domain" }));
    });
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(post.mock.calls[1]![1]).toMatchObject({ body: { preview_token: "t2" } });
  });
});
