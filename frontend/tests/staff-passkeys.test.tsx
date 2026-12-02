import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextRequest } from "next/server";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StaffOnly } from "@/components/admin/admin-ui";
import { StaffEnrollView } from "@/components/staff/staff-enroll-view";
import createClient from "openapi-fetch";

import { api, csrfMiddleware, isStaffPath } from "@/lib/api/client";
import type { paths } from "@/lib/api/schema";
import { qk } from "@/lib/api/query-keys";
import { cookiesFor, isStaffApiPath, proxy } from "@/proxy";

// Security plan, stage C: staff passkeys, routing and cookie isolation. Fictional data only.

const passkey = vi.hoisted(() => ({ startAuthentication: vi.fn(), startRegistration: vi.fn() }));
vi.mock("@simplewebauthn/browser", () => passkey);

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/admin",
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  vi.restoreAllMocks();
  document.cookie.split(";").forEach((c) => {
    document.cookie = `${c.split("=")[0]!.trim()}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  });
  window.location.hash = "";
});

function setup(node: ReactNode, me?: Record<string, unknown>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (me) client.setQueryData(qk.me, { id: "me", role: "user", status: "active", email: "sam@example.org", ...me });
  return { user: userEvent.setup(), ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>) };
}

function ok<T>(data: T, status = 200) {
  return Promise.resolve({ data, response: new Response(null, { status }) }) as never;
}

function failure(status: number, code: string, message: string) {
  return Promise.resolve({
    error: { error: { code, message, details: null, request_id: "r1" } },
    response: new Response(null, { status }),
  }) as never;
}

describe("proxy: routing and cookie isolation", () => {
  it("routes only staff paths to the staff service", () => {
    for (const path of ["/api/v1/admin", "/api/v1/admin/reports", "/api/v1/staff/sign-in/options"]) {
      expect(isStaffApiPath(path)).toBe(true);
      expect(isStaffPath(path)).toBe(true);
    }
    for (const path of ["/api/v1/administer", "/api/v1/auth/me", "/api/v1/staffing", "/admin"]) {
      expect(isStaffApiPath(path)).toBe(false);
    }
  });

  it("gives each service only its own cookies", () => {
    const header = "ub_session=pub; ub_csrf=pc; ub_staff=st; ub_staff_csrf=sc; theme=dark; __Host-ub_staff=hs";
    expect(cookiesFor(header, false)).toBe("ub_session=pub; ub_csrf=pc; theme=dark");
    expect(cookiesFor(header, true)).toBe("ub_staff=st; ub_staff_csrf=sc; theme=dark; __Host-ub_staff=hs");
    expect(cookiesFor(null, true)).toBe("");
  });

  it("rewrites staff paths to the staff API without the public session", () => {
    const request = new NextRequest("http://localhost:3000/api/v1/admin/overview", {
      headers: { cookie: "ub_session=pub; ub_staff=st", "x-ub-client-ip": "1.2.3.4" },
    });
    const response = proxy(request);
    const target = response.headers.get("x-middleware-rewrite") ?? "";
    expect(target).toContain(":8002/api/v1/admin/overview");
    const forwarded = response.headers.get("x-middleware-request-cookie") ?? "";
    expect(forwarded).toContain("ub_staff=st");
    expect(forwarded).not.toContain("ub_session");
  });

  it("rewrites public paths to the public API without staff cookies", () => {
    const request = new NextRequest("http://localhost:3000/api/v1/auth/me", {
      headers: { cookie: "ub_session=pub; ub_staff=st; ub_staff_csrf=sc" },
    });
    const response = proxy(request);
    expect(response.headers.get("x-middleware-rewrite") ?? "").toContain(":8000/api/v1/auth/me");
    const forwarded = response.headers.get("x-middleware-request-cookie") ?? "";
    expect(forwarded).toContain("ub_session=pub");
    expect(forwarded).not.toContain("ub_staff");
  });
});

describe("staff CSRF", () => {
  it("staff requests carry the staff token in its own header, public ones the public token", async () => {
    document.cookie = "ub_csrf=public-token; path=/";
    document.cookie = "ub_staff_csrf=staff-token; path=/";
    const seen: Request[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      seen.push(input as Request);
      return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
    });
    const client = createClient<paths>({ baseUrl: "http://localhost" });
    client.use(csrfMiddleware);
    await client.POST("/api/v1/staff/step-up/options");
    await client.POST("/api/v1/auth/logout");
    expect(seen[0]!.headers.get("X-Staff-CSRF-Token")).toBe("staff-token");
    expect(seen[0]!.headers.get("X-CSRF-Token")).toBeNull();
    expect(seen[1]!.headers.get("X-CSRF-Token")).toBe("public-token");
    expect(seen[1]!.headers.get("X-Staff-CSRF-Token")).toBeNull();
  });
});

describe("staff sign-in", () => {
  it("signs in with a passkey and then shows the staff tools", async () => {
    let signedIn = false;
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      path === "/api/v1/staff/me"
        ? signedIn
          ? ok({ role: "admin", step_up_fresh: true, passkeys: [] })
          : failure(401, "staff_sign_in_required", "Sign in with your staff passkey.")
        : ok({})) as never);
    const post = vi.spyOn(api, "POST").mockImplementation(((path: string) => {
      if (path === "/api/v1/staff/sign-in/options") return ok({ challenge_id: "c1", options: { challenge: "Yw" } });
      signedIn = true;
      return ok({ role: "admin", step_up_fresh: true, passkeys: [] });
    }) as never);
    passkey.startAuthentication.mockResolvedValueOnce({ id: "k", rawId: "k", type: "public-key", response: {} });
    const { user } = setup(<StaffOnly>staff tools</StaffOnly>, { role: "admin" });
    await user.click(await screen.findByRole("button", { name: "Sign in with passkey" }));
    expect(await screen.findByText("staff tools")).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/v1/staff/sign-in/options", { body: { email: "sam@example.org" } });
    expect(passkey.startAuthentication).toHaveBeenCalledWith({ optionsJSON: { challenge: "Yw" } });
  });

  it("a failed passkey check explains what to do, without saying why", async () => {
    vi.spyOn(api, "GET").mockImplementation(() =>
      failure(401, "staff_sign_in_required", "Sign in with your staff passkey."),
    );
    vi.spyOn(api, "POST").mockImplementation(((path: string) =>
      path === "/api/v1/staff/sign-in/options"
        ? ok({ challenge_id: "c1", options: {} })
        : failure(401, "staff_authentication_failed", "That passkey check didn't work. Try again.")) as never);
    passkey.startAuthentication.mockResolvedValueOnce({ id: "k" });
    const { user } = setup(<StaffOnly>staff tools</StaffOnly>, { role: "moderator" });
    await user.click(await screen.findByRole("button", { name: "Sign in with passkey" }));
    expect(await screen.findByText(/ask an administrator to re-issue your passkey/)).toBeInTheDocument();
    expect(screen.queryByText("staff tools")).not.toBeInTheDocument();
  });
});

describe("passkey enrollment", () => {
  it("explains an incomplete link", async () => {
    setup(<StaffEnrollView />);
    expect(await screen.findByText("This setup link isn't complete")).toBeInTheDocument();
  });

  it("creates a passkey from the one-time link, then clears the token from the address", async () => {
    window.location.hash = "#token=fictional-enrollment-token-0001";
    const post = vi.spyOn(api, "POST").mockImplementation(((path: string) =>
      path === "/api/v1/staff/enroll/options"
        ? ok({ challenge_id: "c9", options: { challenge: "Ww", rp: { id: "localhost" } } })
        : ok({ id: "p1", label: "Work laptop" }, 201)) as never);
    passkey.startRegistration.mockResolvedValueOnce({ id: "new", rawId: "new", type: "public-key", response: {} });
    const { user } = setup(<StaffEnrollView />);
    await user.type(await screen.findByLabelText("Name this passkey (optional)"), "Work laptop");
    await user.click(screen.getByRole("button", { name: "Create passkey" }));
    expect(await screen.findByText("Passkey added")).toBeInTheDocument();
    expect(post).toHaveBeenLastCalledWith("/api/v1/staff/enroll/verify", {
      body: {
        token: "fictional-enrollment-token-0001",
        challenge_id: "c9",
        credential: { id: "new", rawId: "new", type: "public-key", response: {} },
        label: "Work laptop",
      },
    });
    await waitFor(() => expect(window.location.hash).toBe(""));
  });
});
