import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { useHashToken } from "@/hooks/use-hash-token";

function Probe() {
  const token = useHashToken();
  return <p>{token === undefined ? "loading" : (token ?? "none")}</p>;
}

describe("useHashToken (single-use links)", () => {
  afterEach(() => window.history.replaceState(null, "", "/"));

  it("reads #token= and removes it from the address bar", () => {
    window.history.replaceState(null, "", "/reset-password?x=1#token=abc123");
    render(<Probe />);
    expect(screen.getByText("abc123")).toBeInTheDocument();
    expect(window.location.hash).toBe("");
    expect(window.location.search).toBe("?x=1");
  });

  it("returns null when the link has no token", () => {
    window.history.replaceState(null, "", "/verify-email");
    render(<Probe />);
    expect(screen.getByText("none")).toBeInTheDocument();
  });
});
