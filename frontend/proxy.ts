import { NextResponse, type NextRequest } from "next/server";

/**
 * 1. Same-origin API proxy: `/api/v1/*` → FastAPI (API_PROXY_TARGET).
 *    - Client-supplied `x-ub-*` headers are stripped, then the real client IP and a shared
 *      secret are added, so the API can key rate limits on an address the client can't forge.
 *    - Development endpoints (`/api/v1/dev/*`) are never proxied.
 * 2. Optimistic auth redirects for app pages (cookie *presence* only; the API is the authority).
 */

const API_TARGET = (process.env.API_PROXY_TARGET ?? "http://localhost:8000").replace(/\/$/, "");
const PROXY_SECRET = process.env.API_PROXY_SECRET;

const SESSION_COOKIES = ["ub_session", "__Host-ub_session"];
const PROTECTED_PREFIXES = [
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
];

function clientIp(request: NextRequest): string {
  // On Vercel and most managed proxies the edge overwrites x-forwarded-for; take the first hop.
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) return forwarded.split(",")[0]!.trim();
  return request.headers.get("x-real-ip") ?? "127.0.0.1";
}

function isProtected(pathname: string): boolean {
  return PROTECTED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  if (pathname.startsWith("/api/v1/")) {
    if (pathname.startsWith("/api/v1/dev/")) {
      return new NextResponse(null, { status: 404 });
    }
    const headers = new Headers(request.headers);
    for (const key of Array.from(headers.keys())) {
      if (key.startsWith("x-ub-")) headers.delete(key);
    }
    headers.delete("host");
    headers.set("x-ub-client-ip", clientIp(request));
    if (PROXY_SECRET) headers.set("x-ub-proxy-secret", PROXY_SECRET);
    return NextResponse.rewrite(new URL(`${pathname}${search}`, API_TARGET), {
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
      // hit the redirect below, and AuthGuard re-checks on the client.
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
