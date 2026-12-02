import createClient, { type Middleware } from "openapi-fetch";

import { ApiError, type ApiErrorBody } from "./errors";
import type { paths } from "./schema";

/**
 * Browser API client. Requests go to the same origin (`/api/v1/*`), which `proxy.ts` forwards
 * to FastAPI, so the HttpOnly session cookie is sent automatically. Unsafe requests carry the
 * CSRF token read from the (readable) CSRF cookie.
 */

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const CSRF_COOKIES = ["ub_csrf", "__Host-ub_csrf"];

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) return decodeURIComponent(trimmed.slice(prefix.length));
  }
  return null;
}

export function csrfToken(): string | null {
  for (const name of CSRF_COOKIES) {
    const value = readCookie(name);
    if (value) return value;
  }
  return null;
}

/** Staff service paths (security plan, stage C): the proxy sends them to the staff API, which
 * checks its own CSRF token, from its own cookie, in its own header. */
const STAFF_PREFIXES = ["/api/v1/admin", "/api/v1/staff"];
const STAFF_CSRF_COOKIES = ["ub_staff_csrf", "__Host-ub_staff_csrf"];

export function isStaffPath(pathname: string): boolean {
  return STAFF_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

export function staffCsrfToken(): string | null {
  for (const name of STAFF_CSRF_COOKIES) {
    const value = readCookie(name);
    if (value) return value;
  }
  return null;
}

export const csrfMiddleware: Middleware = {
  onRequest({ request }) {
    if (UNSAFE_METHODS.has(request.method.toUpperCase())) {
      if (isStaffPath(new URL(request.url, "http://localhost").pathname)) {
        const token = staffCsrfToken();
        if (token) request.headers.set("X-Staff-CSRF-Token", token);
      } else {
        const token = csrfToken();
        if (token) request.headers.set("X-CSRF-Token", token);
      }
    }
    return request;
  },
};

export const api = createClient<paths>({ baseUrl: "", credentials: "same-origin" });
api.use(csrfMiddleware);

interface FetchResult<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/**
 * Await an openapi-fetch call and return its data, or throw a typed `ApiError`.
 *
 *   const me = await unwrap(api.GET("/api/v1/auth/me"));
 */
export async function unwrap<T>(call: Promise<FetchResult<T>>): Promise<T> {
  let result: FetchResult<T>;
  try {
    result = await call;
  } catch {
    throw new ApiError(0, undefined, "We couldn't reach UniBridge. Check your connection.");
  }
  if (!result.response.ok) {
    throw new ApiError(result.response.status, result.error as ApiErrorBody | undefined);
  }
  return result.data as T;
}
