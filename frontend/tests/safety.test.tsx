import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { StaffOnly } from "@/components/admin/admin-ui";
import { ModerationActionForm } from "@/components/admin/moderation-forms";
import { MemberSafetyMenu } from "@/components/safety/member-safety-menu";
import { api } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { Me, StaffUserRef } from "@/lib/api/types";
import { suspensionMessage } from "@/lib/suspension";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn() }),
  usePathname: () => "/admin",
  useSearchParams: () => new URLSearchParams(),
}));

// Radix Select uses pointer capture and scrollIntoView, which jsdom doesn't implement.
beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
});

function setup(node: ReactNode, me?: Partial<Me>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (me) client.setQueryData(qk.me, { id: "me", role: "user", status: "active", ...me });
  return { client, user: userEvent.setup(), ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>) };
}

function ok<T>(data: T, status = 200) {
  return Promise.resolve({ data, response: new Response(null, { status }) }) as never;
}

function failure(status: number, code: string, message: string) {
  return Promise.resolve({ error: { error: { code, message } }, response: new Response(null, { status }) }) as never;
}

describe("report a member", () => {
  it("needs a reason, sends the report and confirms neutrally, offering a block", async () => {
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok({ id: "r1", created_at: "2026-10-20T10:00:00Z" }, 201));
    const { user } = setup(<MemberSafetyMenu userId="u2" name="Taylor" />);
    await user.click(screen.getByRole("button", { name: "More actions for Taylor" }));
    await user.click(await screen.findByRole("menuitem", { name: "Report Taylor" }));
    const dialog = await screen.findByRole("dialog", { name: "Report Taylor" });
    expect(within(dialog).getByText(/isn't told who reported them/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Send report" }));
    expect(within(dialog).getByText("Choose what's wrong.")).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole("combobox", { name: "What's wrong?" }));
    await user.click(screen.getByRole("option", { name: "Harassment or bullying" }));
    await user.type(within(dialog).getByLabelText("Details (optional)"), "  Rude messages  ");
    await user.click(within(dialog).getByRole("button", { name: "Send report" }));
    expect(await screen.findByRole("heading", { name: "Thanks, we received your report" })).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/v1/reports", {
      body: { target_type: "user", target_id: "u2", reason: "harassment", details: "Rude messages" },
    });
    expect(screen.getByRole("button", { name: "Block Taylor" })).toBeInTheDocument();
    expect(screen.getByText(/never tell Taylor who reported them/)).toBeInTheDocument();
  });

  it("treats a duplicate as received, not as a failure", async () => {
    vi.spyOn(api, "POST").mockImplementation(() =>
      failure(409, "report_already_open", "You've already reported this. Our moderators will review it."),
    );
    const { user } = setup(<MemberSafetyMenu userId="u2" name="Taylor" />);
    await user.click(screen.getByRole("button", { name: "More actions for Taylor" }));
    await user.click(await screen.findByRole("menuitem", { name: "Report Taylor" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("combobox", { name: "What's wrong?" }));
    await user.click(screen.getByRole("option", { name: "Spam or scam" }));
    await user.click(within(dialog).getByRole("button", { name: "Send report" }));
    expect(await screen.findByRole("heading", { name: "You've already reported this member" })).toBeInTheDocument();
  });
});

describe("block a member", () => {
  it("explains the consequences, blocks only after confirming, then opens the block list", async () => {
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok({ user: { id: "u2" }, created_at: "2026-10-20T10:00:00Z" }, 201));
    const { user, client } = setup(<MemberSafetyMenu userId="u2" name="Taylor" />);
    client.setQueryData(qk.profile.detail("u2"), { id: "u2" });
    await user.click(screen.getByRole("button", { name: "More actions for Taylor" }));
    await user.click(await screen.findByRole("menuitem", { name: "Block Taylor" }));
    const confirm = await screen.findByRole("alertdialog", { name: "Block Taylor?" });
    expect(within(confirm).getByText(/Taylor isn't notified/)).toBeInTheDocument();
    expect(within(confirm).getByText(/connection \(if any\) is removed/)).toBeInTheDocument();
    await user.click(within(confirm).getByRole("button", { name: "Cancel" }));
    expect(post).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "More actions for Taylor" }));
    await user.click(await screen.findByRole("menuitem", { name: "Block Taylor" }));
    await user.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Block" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/settings/blocked"));
    expect(post).toHaveBeenCalledWith("/api/v1/blocks", { body: { user_id: "u2" } });
    expect(client.getQueryData(qk.profile.detail("u2"))).toBeUndefined(); // no stale profile
  });
});

describe("staff area", () => {
  it("shows members a permission-denied state instead of staff screens", () => {
    setup(<StaffOnly>secret moderation tools</StaffOnly>, { role: "user" });
    expect(screen.getByText("You don't have access to moderation")).toBeInTheDocument();
    expect(screen.queryByText("secret moderation tools")).not.toBeInTheDocument();
  });

  it("renders for active moderators with a staff session, but not restricted ones", async () => {
    const get = vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      path === "/api/v1/staff/me" ? ok({ role: "moderator", step_up_fresh: false, passkeys: [] }) : ok({})) as never);
    const { unmount } = setup(<StaffOnly>moderation tools</StaffOnly>, { role: "moderator" });
    expect(await screen.findByText("moderation tools")).toBeInTheDocument();
    unmount();
    get.mockClear();
    setup(<StaffOnly>moderation tools</StaffOnly>, { role: "moderator", status: "restricted" });
    expect(screen.queryByText("moderation tools")).not.toBeInTheDocument();
    expect(get).not.toHaveBeenCalledWith("/api/v1/staff/me");
  });

  it("asks staff without a staff session to sign in with their passkey (stage C)", async () => {
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      path === "/api/v1/staff/me"
        ? failure(401, "staff_sign_in_required", "Sign in with your staff passkey.")
        : ok({})) as never);
    setup(<StaffOnly>moderation tools</StaffOnly>, { role: "admin" });
    expect(await screen.findByRole("button", { name: "Sign in with passkey" })).toBeInTheDocument();
    expect(screen.queryByText("moderation tools")).not.toBeInTheDocument();
  });

  const member: StaffUserRef = { id: "u2", display_name: "Taylor", role: "user", status: "active", is_demo: false, deleted: false };

  it("limits moderators, validates and confirms before acting", async () => {
    const post = vi.spyOn(api, "POST").mockImplementation(() => ok({ status: "resolved" }));
    const { user } = setup(<ModerationActionForm mode="report" reportId="r1" user={member} isAdmin={false} />);
    await user.click(screen.getByRole("combobox", { name: "Decision" }));
    expect(screen.queryByRole("option", { name: /Disable the account/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("option", { name: "Suspend for a number of days" }));
    const days = screen.getByLabelText("Days");
    await user.clear(days);
    await user.type(days, "45");
    await user.type(screen.getByLabelText("Reason (staff only)"), "Repeated harassment.");
    await user.click(screen.getByRole("button", { name: "Review decision" }));
    expect(screen.getByText("Enter 1 to 30 days.")).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();

    await user.clear(days);
    await user.type(days, "7");
    await user.click(screen.getByRole("button", { name: "Review decision" }));
    const confirm = await screen.findByRole("alertdialog", { name: "Suspend Taylor for 7 days?" });
    expect(within(confirm).getByText(/signed out everywhere/)).toBeInTheDocument();
    await user.click(within(confirm).getByRole("button", { name: "Suspend" }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/admin/reports/{report_id}/decision", {
        params: { path: { report_id: "r1" } },
        body: { reason: "Repeated harassment.", duration_days: 7, decision: "suspend" },
      }),
    );
  });

  it("offers admins indefinite disabling, and only closing for deleted accounts", async () => {
    const { user, unmount } = setup(<ModerationActionForm mode="report" reportId="r1" user={member} isAdmin />);
    await user.click(screen.getByRole("combobox", { name: "Decision" }));
    expect(screen.getByRole("option", { name: "Disable the account (indefinitely)" })).toBeInTheDocument();
    unmount();
    const second = setup(<ModerationActionForm mode="report" reportId="r1" user={{ ...member, deleted: true }} isAdmin />);
    await second.user.click(screen.getByRole("combobox", { name: "Decision" }));
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Dismiss: the report is unfounded", "Resolve without action"]);
  });
});

describe("suspended sign-in message", () => {
  it("says until when and how to ask for a review", () => {
    const timed = new ApiError(403, {
      error: { code: "account_suspended", message: "x", details: { until: "2026-11-03T14:00:00Z", support_email: "help@example.org" } },
    });
    expect(suspensionMessage(timed)).toMatch(/^Your account is suspended until .*2026.* To ask for a review, email help@example\.org\.$/);
    const indefinite = new ApiError(403, { error: { code: "account_suspended", message: "x", details: { until: null, support_email: "help@example.org" } } });
    expect(suspensionMessage(indefinite)).toBe("Your account is disabled. To ask for a review, email help@example.org.");
    expect(suspensionMessage(new ApiError(401, { error: { code: "invalid_credentials", message: "x" } }))).toBeNull();
  });
});
