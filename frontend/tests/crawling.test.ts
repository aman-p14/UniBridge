import { describe, expect, it } from "vitest";

import { PUBLIC_PAGES, robotsFor, sitemapFor } from "@/lib/crawling";
import { PROTECTED_PREFIXES } from "@/proxy";

const PRODUCTION = { ENVIRONMENT: "production", NEXT_PUBLIC_SITE_URL: "https://unibridge.org/" };

describe("what search engines may crawl", () => {
  it("staging and local copies are never crawled", () => {
    for (const env of [{}, { ENVIRONMENT: "staging", NEXT_PUBLIC_SITE_URL: "https://staging.unibridge.org" }, { ENVIRONMENT: "development" }]) {
      expect(robotsFor(env)).toEqual({ rules: { userAgent: "*", disallow: "/" } });
    }
  });

  it("production keeps members' pages, staff pages, token links and the API out", () => {
    const robots = robotsFor(PRODUCTION);
    const rules = Array.isArray(robots.rules) ? robots.rules[0]! : robots.rules;
    const disallowed = [rules.disallow].flat();
    for (const path of [...PROTECTED_PREFIXES, "/api/", "/verify-email", "/reset-password", "/confirm-email-change"]) {
      expect(disallowed).toContain(path);
    }
    for (const path of ["/messages", "/admin", "/staff", "/students", "/settings", "/onboarding"]) expect(disallowed).toContain(path);
    expect(rules.allow).toBe("/");
    expect(robots.sitemap).toBe("https://unibridge.org/sitemap.xml");
  });

  it("the sitemap lists public pages only, at the site's address", () => {
    const urls = sitemapFor(PRODUCTION).map((entry) => entry.url);
    expect(urls).toHaveLength(PUBLIC_PAGES.length);
    expect(urls).toContain("https://unibridge.org");
    expect(urls).toContain("https://unibridge.org/universities");
    for (const url of urls) {
      const path = new URL(url).pathname;
      expect(PROTECTED_PREFIXES.some((prefix) => path === prefix || path.startsWith(`${prefix}/`))).toBe(false);
    }
  });
});
