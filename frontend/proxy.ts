import { NextResponse, type NextRequest } from "next/server";

/**
 * 1. Same-origin API proxy: `/api/v1/*` → FastAPI. Staff paths (`/api/v1/admin/*`,
 *    `/api/v1/staff/*`) go to the staff service (STAFF_API_PROXY_TARGET), everything else to the
 *    public API (API_PROXY_TARGET). Security plan, stage C, trust boundary:
 *    - the proxy only routes; it never establishes identity. Each service authenticates its own
 *      cookie: the public session for the public API, the passkey-opened staff session for the
 *      staff service;
 *    - each service receives only its own cookies: staff cookies are stripped before the public
 *      API, and the public session cookies before the staff service, so a compromised public API
 *      never sees a staff session;
 *    - Client-supplied `x-ub-*` headers are stripped, then the real client IP and a shared
 *      secret are added, so the API can key rate limits on an address the client can't forge.
 *    - Development endpoints (`/api/v1/dev/*`) are never proxied.
 * 2. Optimistic auth redirects for app pages (cookie *presence* only; the API is the authority).
 */

const API_TARGET = (process.env.API_PROXY_TARGET ?? "http://localhost:8000").replace(/\/$/, "");
const STAFF_API_TARGET = (process.env.STAFF_API_PROXY_TARGET ?? "http://localhost:8002").replace(/\/$/, "");
const PROXY_SECRET = process.env.API_PROXY_SECRET;
const TRUSTED_PROXY_HOPS = Number.parseInt(process.env.TRUSTED_PROXY_HOPS ?? "0", 10) || 0;
const STAGING_ACCESS = process.env.STAGING_ACCESS_CREDENTIALS?.trim() || undefined;
/** The email provider's webhook carries its own HTTP basic credentials, which the API checks. */
const OWN_AUTH_PATHS = ["/api/v1/email/events/"];

const SESSION_COOKIES = ["ub_session", "__Host-ub_session"];
const PUBLIC_COOKIES = new Set([...SESSION_COOKIES, "ub_csrf", "__Host-ub_csrf"]);
const STAFF_COOKIES = new Set(["ub_staff", "__Host-ub_staff", "ub_staff_csrf", "__Host-ub_staff_csrf"]);
const STAFF_API_PREFIXES = ["/api/v1/admin", "/api/v1/staff"];

export function isStaffApiPath(pathname: string): boolean {
  return STAFF_API_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

/** The Cookie header without the other service's cookies. */
export function cookiesFor(cookieHeader: string | null, staff: boolean): string {
  const drop = staff ? PUBLIC_COOKIES : STAFF_COOKIES;
  return (cookieHeader ?? "")
    .split(";")
    .map((part) => part.trim())
    .filter((part) => part && !drop.has(part.split("=", 1)[0]!.trim()))
    .join("; ");
}
export const PROTECTED_PREFIXES = [
  "/dashboard",
  "/students",
  "/connections",
  "/messages",
  "/notifications",
  "/profile",
  "/saved",
  "/settings",
  "/admin",
  "/onboarding",
  "/questions/ask",
  "/verify-university",
  "/staff",
];

/**
 * The client address the rate limits key on. Without TRUSTED_PROXY_HOPS: the first
 * x-forwarded-for entry, correct only where the edge overwrites the header (Vercel). With
 * TRUSTED_PROXY_HOPS=n (n proxies in front of this server, each appending the address it saw):
 * the n-th entry from the right, which a client can't forge by sending its own header.
 */
export function clientIp(forwardedFor: string | null, realIp: string | null, trustedHops = TRUSTED_PROXY_HOPS): string {
  const hops = (forwardedFor ?? "")
    .split(",")
    .map((hop) => hop.trim())
    .filter(Boolean);
  if (trustedHops > 0) return hops[hops.length - trustedHops] ?? hops[0] ?? realIp ?? "127.0.0.1";
  return hops[0] ?? realIp ?? "127.0.0.1";
}

function isProtected(pathname: string): boolean {
  return PROTECTED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

/** Constant-time string comparison (no early exit on the first difference). */
function sameText(a: string, b: string): boolean {
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

/**
 * Staging access gate: with STAGING_ACCESS_CREDENTIALS ("user:password") set, every page and API
 * request needs those HTTP basic credentials (robots.txt only asks crawlers to stay away; this
 * keeps everyone else out too). Unset everywhere else; production refuses to start with it.
 */
export function stagingAccessAllowed(authorization: string | null, pathname: string, credentials = STAGING_ACCESS): boolean {
  if (!credentials) return true;
  if (OWN_AUTH_PATHS.some((prefix) => pathname.startsWith(prefix))) return true;
  const match = /^Basic\s+(.+)$/i.exec(authorization ?? "");
  if (!match) return false;
  let decoded: string;
  try {
    decoded = atob(match[1]!.trim());
  } catch {
    return false;
  }
  return sameText(decoded, credentials);
}

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  if (!stagingAccessAllowed(request.headers.get("authorization"), pathname)) {
    return new NextResponse("Authentication required.", {
      status: 401,
      headers: { "WWW-Authenticate": 'Basic realm="UniBridge staging", charset="UTF-8"', "Cache-Control": "no-store" },
    });
  }

  if (pathname.startsWith("/api/v1/")) {
    if (pathname.startsWith("/api/v1/dev/")) {
      return new NextResponse(null, { status: 404 });
    }
    const headers = new Headers(request.headers);
    for (const key of Array.from(headers.keys())) {
      if (key.startsWith("x-ub-")) headers.delete(key);
    }
    headers.delete("host");
    // The staging gate's credentials stay at the edge; only the provider webhook's go through.
    if (STAGING_ACCESS && !OWN_AUTH_PATHS.some((prefix) => pathname.startsWith(prefix))) headers.delete("authorization");
    headers.set("x-ub-client-ip", clientIp(request.headers.get("x-forwarded-for"), request.headers.get("x-real-ip")));
    if (PROXY_SECRET) headers.set("x-ub-proxy-secret", PROXY_SECRET);
    const staff = isStaffApiPath(pathname);
    const cookies = cookiesFor(request.headers.get("cookie"), staff);
    if (cookies) headers.set("cookie", cookies);
    else headers.delete("cookie");
    return NextResponse.rewrite(new URL(`${pathname}${search}`, staff ? STAFF_API_TARGET : API_TARGET), {
      request: { headers },
    });
  }

  const signedIn = SESSION_COOKIES.some((name) => request.cookies.has(name));
  if (!signedIn && isProtected(pathname)) {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.search = `?next=${encodeURIComponent(`${pathname}${search}`)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: [
    "/api/v1/:path*",
    {
      source: "/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico|txt|xml)$).*)",
      // Link prefetches skip the auth redirect: redirecting a segment prefetch of a protected
      // page to /login makes the router request segments /login doesn't have (404 noise). A
      // prefetch only returns the page's static shell (no member data); real navigations still
      // hit the redirect below, and AuthGuard re-checks on the client. (Only the matcher can tell
      // a prefetch apart: Next.js strips the router headers before this proxy runs. So on staging
      // a hand-made prefetch request also skips the access gate; it returns no member data.)
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
