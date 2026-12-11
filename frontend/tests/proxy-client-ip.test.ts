import { describe, expect, it } from "vitest";

import { clientIp, stagingAccessAllowed } from "@/proxy";

describe("the client address the rate limits key on", () => {
  it("takes the first hop where the edge overwrites x-forwarded-for (no trusted hops set)", () => {
    expect(clientIp("203.0.113.7", null, 0)).toBe("203.0.113.7");
    expect(clientIp(null, "198.51.100.2", 0)).toBe("198.51.100.2");
    expect(clientIp(null, null, 0)).toBe("127.0.0.1");
  });

  it("ignores an address the client forged when the proxies append", () => {
    // The client sent "x-forwarded-for: 192.0.2.1"; one trusted proxy appended the real address.
    expect(clientIp("192.0.2.1, 203.0.113.7", null, 1)).toBe("203.0.113.7");
    // Two trusted proxies (a CDN, then a load balancer): the CDN's entry is the client.
    expect(clientIp("192.0.2.1, 192.0.2.99, 203.0.113.7, 10.0.0.5", null, 2)).toBe("203.0.113.7");
  });

  it("never fails open when there are fewer entries than trusted hops", () => {
    expect(clientIp("203.0.113.7", null, 2)).toBe("203.0.113.7");
  });
});

describe("the staging access gate", () => {
  const CREDENTIALS = "team:correct-horse-battery-staple-42";
  const basic = (value: string) => `Basic ${btoa(value)}`;

  it("is open when no staging credentials are configured (production, local, E2E)", () => {
    expect(stagingAccessAllowed(null, "/", undefined)).toBe(true);
    expect(stagingAccessAllowed(null, "/api/v1/auth/me", undefined)).toBe(true);
  });

  it("admits only the exact credentials, on pages and API calls alike", () => {
    for (const path of ["/", "/universities", "/api/v1/auth/me", "/admin"]) {
      expect(stagingAccessAllowed(basic(CREDENTIALS), path, CREDENTIALS)).toBe(true);
      expect(stagingAccessAllowed(null, path, CREDENTIALS)).toBe(false);
      expect(stagingAccessAllowed(basic("team:wrong"), path, CREDENTIALS)).toBe(false);
      expect(stagingAccessAllowed(basic(`${CREDENTIALS}x`), path, CREDENTIALS)).toBe(false);
      expect(stagingAccessAllowed("Bearer abc", path, CREDENTIALS)).toBe(false);
      expect(stagingAccessAllowed("Basic %%%not-base64", path, CREDENTIALS)).toBe(false);
    }
  });

  it("lets the email provider's webhook through to the API, which checks its own credentials", () => {
    expect(stagingAccessAllowed(basic("provider:its-own-secret"), "/api/v1/email/events/postmark", CREDENTIALS)).toBe(true);
    expect(stagingAccessAllowed(null, "/api/v1/email/events/postmark", CREDENTIALS)).toBe(true);
  });
});
