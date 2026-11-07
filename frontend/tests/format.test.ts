import { describe, expect, it } from "vitest";

import { initials, safeNextPath } from "@/lib/format";

describe("safeNextPath (post-login redirect target)", () => {
  it("keeps same-origin paths with query and hash", () => {
    expect(safeNextPath("/students?tab=search")).toBe("/students?tab=search");
    expect(safeNextPath("/verify-university#token=abc")).toBe("/verify-university#token=abc");
  });

  it.each([
    ["missing", null],
    ["empty", ""],
    ["absolute URL", "https://evil.example/phish"],
    ["protocol-relative", "//evil.example"],
    ["backslash trick", "/\\evil.example"],
    ["javascript scheme", "javascript:alert(1)"],
  ])("falls back to /dashboard for %s", (_label, value) => {
    expect(safeNextPath(value)).toBe("/dashboard");
  });
});

describe("initials (avatars)", () => {
  it("uses the first and last name and ignores labels in parentheses", () => {
    expect(initials("Maya Chen")).toBe("MC");
    expect(initials("Jordan (Demo)")).toBe("J");
    expect(initials("Alex R. (sample)")).toBe("AR");
    expect(initials("  priya  ")).toBe("P");
    expect(initials("(Demo)")).toBe("?");
  });
});
