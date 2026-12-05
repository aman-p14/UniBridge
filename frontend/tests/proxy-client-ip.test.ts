import { describe, expect, it } from "vitest";

import { clientIp } from "@/proxy";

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
