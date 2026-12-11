import type { MetadataRoute } from "next";

import { PROTECTED_PREFIXES } from "@/proxy";

/**
 * What search engines may crawl (`app/robots.ts`, `app/sitemap.ts`). Pure, so the unit tests
 * cover it. Only the production site is indexed: staging and local copies ask crawlers to stay
 * out entirely, so a rehearsal copy never appears in search results.
 */

/** Single-use links (tokens in the fragment) and the API: never worth crawling. */
const NEVER_CRAWLED = ["/api/", "/verify-email", "/reset-password", "/confirm-email-change"];

/** Public pages, without the ones generated per university or question. */
export const PUBLIC_PAGES = ["/", "/universities", "/questions", "/how-it-works", "/guidelines", "/privacy", "/terms"];

function siteUrl(env: Record<string, string | undefined>): string {
  return (env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000").replace(/\/$/, "");
}

export function robotsFor(env: Record<string, string | undefined>): MetadataRoute.Robots {
  if (env.ENVIRONMENT !== "production") return { rules: { userAgent: "*", disallow: "/" } };
  return {
    rules: { userAgent: "*", allow: "/", disallow: [...PROTECTED_PREFIXES, ...NEVER_CRAWLED] },
    sitemap: `${siteUrl(env)}/sitemap.xml`,
  };
}

export function sitemapFor(env: Record<string, string | undefined>): MetadataRoute.Sitemap {
  return PUBLIC_PAGES.map((path) => ({ url: `${siteUrl(env)}${path === "/" ? "" : path}` }));
}
