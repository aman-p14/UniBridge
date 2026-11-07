import { QueryClientProvider, useMutation, useQuery } from "@tanstack/react-query";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useSyncedText } from "@/hooks/use-synced-text";
import { ApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import { rememberPostAuthPath, takePostAuthPath } from "@/lib/post-auth-redirect";
import { getQueryClient } from "@/lib/query-client";

describe("post-registration destination", () => {
  beforeEach(() => window.localStorage.clear());
  afterEach(() => vi.useRealTimers());

  it("returns the remembered path once", () => {
    rememberPostAuthPath("/universities/ut-dallas");
    expect(takePostAuthPath()).toBe("/universities/ut-dallas");
    expect(takePostAuthPath()).toBe("/dashboard");
  });

  it("never remembers an off-site destination", () => {
    rememberPostAuthPath("https://evil.example/phish");
    expect(takePostAuthPath()).toBe("/dashboard");
    rememberPostAuthPath("//evil.example");
    expect(takePostAuthPath()).toBe("/dashboard");
  });

  it("expires with the verification link (48 hours)", () => {
    vi.useFakeTimers({ now: new Date("2026-10-20T10:00:00Z") });
    rememberPostAuthPath("/students");
    vi.setSystemTime(new Date("2026-10-22T10:00:01Z"));
    expect(takePostAuthPath()).toBe("/dashboard");
  });

  it("ignores tampered storage", () => {
    window.localStorage.setItem("ub_post_auth_next", "{not json");
    expect(takePostAuthPath()).toBe("/dashboard");
    window.localStorage.setItem("ub_post_auth_next", JSON.stringify({ path: "//evil.example", at: Date.now() }));
    expect(takePostAuthPath()).toBe("/dashboard");
  });
});

describe("query client: a lost session is noticed everywhere", () => {
  function Probe({ error }: { error: ApiError }) {
    const failing = useQuery({ queryKey: ["probe", error.code], queryFn: () => Promise.reject(error) });
    return <p>{failing.isError ? "failed" : "loading"}</p>;
  }

  it("re-checks /auth/me after a not_authenticated error", async () => {
    const client = getQueryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(
      <QueryClientProvider client={client}>
        <Probe error={new ApiError(401, { error: { code: "not_authenticated", message: "Sign in" } })} />
      </QueryClientProvider>,
    );
    await screen.findByText("failed");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: qk.me });
  });

  it("does not treat a wrong password (invalid_credentials) as a lost session", async () => {
    const client = getQueryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    const { result } = renderHook(
      () =>
        useMutation({
          mutationFn: () => Promise.reject(new ApiError(401, { error: { code: "invalid_credentials", message: "Wrong" } })),
        }),
      { wrapper },
    );
    act(() => result.current.mutate());
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: qk.me });
  });
});

describe("useSyncedText", () => {
  it("keeps local edits until the URL value itself changes", () => {
    const { result, rerender } = renderHook(({ url }) => useSyncedText(url), { initialProps: { url: "dal" } });
    act(() => result.current[1]("dallas tx"));
    rerender({ url: "dal" }); // another field changed the URL; this value didn't
    expect(result.current[0]).toBe("dallas tx");
    rerender({ url: "austin" }); // a search from elsewhere: follow it
    expect(result.current[0]).toBe("austin");
  });
});
