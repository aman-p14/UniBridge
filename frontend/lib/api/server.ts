import "server-only";

import createClient from "openapi-fetch";

import type { paths } from "./schema";

/**
 * Server-side client for PUBLIC data rendered by server components (universities, questions).
 * It talks to FastAPI directly over API_INTERNAL_URL and never forwards user cookies, so SSR
 * output is never personalized (personal state is fetched client-side after hydration).
 */
export const serverApi = createClient<paths>({
  baseUrl: (process.env.API_INTERNAL_URL ?? "http://localhost:8000").replace(/\/$/, ""),
  headers: process.env.API_PROXY_SECRET
    ? { "x-ub-proxy-secret": process.env.API_PROXY_SECRET, "x-ub-client-ip": "127.0.0.1" }
    : undefined,
});

/**
 * Run a server-side API call and return its data, or `null` if the API is unreachable or
 * answers with an error. Public pages degrade gracefully instead of failing to render.
 */
export async function safeServerData<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<{ data: T | null; status: number }> {
  try {
    const { data, response } = await call;
    if (!response.ok) return { data: null, status: response.status };
    return { data: (data ?? null) as T | null, status: response.status };
  } catch {
    return { data: null, status: 0 };
  }
}
