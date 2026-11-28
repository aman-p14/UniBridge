import type { NextConfig } from "next";

import { productionConfigProblems } from "./lib/deploy-config";

// A real deployment (ENVIRONMENT=production or staging) refuses to build or start with placeholder settings,
// like the API does. Local and E2E builds don't set ENVIRONMENT and are unaffected.
const configProblems = productionConfigProblems(process.env);
if (configProblems.length > 0) {
  throw new Error(`Refusing to run with an unsafe production configuration:\n- ${configProblems.join("\n- ")}`);
}

/**
 * The browser only ever talks to this origin. `/api/v1/*` is proxied to FastAPI by `proxy.ts`
 * (which also forwards the real client IP with a shared secret), so the session cookie is
 * first-party and SameSite=Lax works without third-party cookie issues.
 */
const isDev = process.env.NODE_ENV !== "production";

const contentSecurityPolicy = [
  "default-src 'self'",
  // Next.js hydration uses inline scripts; React dev tooling needs eval in development only.
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
  // Production is served over HTTPS only (browsers ignore this header on plain-HTTP localhost).
  ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }]),
];

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    return [
      { source: "/:path*", headers: securityHeaders },
      // Pages opened from single-use token links (decision D23). Listed last so they win.
      ...["/verify-email", "/reset-password", "/verify-university", "/confirm-email-change"].map((source) => ({
        source,
        headers: [{ key: "Referrer-Policy", value: "no-referrer" }],
      })),
    ];
  },
};

export default nextConfig;
