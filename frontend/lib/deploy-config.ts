/**
 * Deployment checks for the web app, mirroring the API's production guards
 * (backend `app/core/config.py`). Pure, so `next.config.ts` and the unit tests share it.
 *
 * `ENVIRONMENT=production` or `ENVIRONMENT=staging` (the same variable the API uses) marks a real
 * deployment; staging rehearses production, so it gets the same checks. Local and E2E production
 * builds don't set it, so they keep the development defaults.
 */
export const DEPLOYED_ENVIRONMENTS = new Set(["production", "staging"]);

export const DEFAULT_SUPPORT_EMAIL = "support@unibridge.example";

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/** The API's PROXY_SHARED_SECRET minimum (backend `app/core/config.py`). */
const MIN_PROXY_SECRET_LENGTH = 32;
const MIN_STAGING_PASSWORD_LENGTH = 24;

function httpUrl(value: string | undefined, protocols: string[]): URL | null {
  try {
    const url = new URL(value?.trim() ?? "");
    return protocols.includes(url.protocol) ? url : null;
  } catch {
    return null;
  }
}

/**
 * Problems with a deployed web tier's settings. Messages name the setting, never a secret's value.
 * Each of these would otherwise fail quietly: without the proxy secret the API rate-limits every
 * visitor as the web server's one address (and soon locks everyone out of signing in); unset
 * targets silently fall back to localhost.
 */
export function productionConfigProblems(env: Record<string, string | undefined>): string[] {
  if (!DEPLOYED_ENVIRONMENTS.has(env.ENVIRONMENT ?? "")) return [];
  const problems: string[] = [];
  const support = env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim();
  if (!support) {
    problems.push("NEXT_PUBLIC_SUPPORT_EMAIL must be set to a real, monitored address in production");
  } else if (!EMAIL.test(support) || /\.example$/i.test(support)) {
    problems.push(`NEXT_PUBLIC_SUPPORT_EMAIL must be a real address in production (got "${support}")`);
  }
  if ((env.API_PROXY_SECRET?.trim().length ?? 0) < MIN_PROXY_SECRET_LENGTH) {
    problems.push(`API_PROXY_SECRET (${MIN_PROXY_SECRET_LENGTH}+ characters, equal to the API's PROXY_SHARED_SECRET) is required in production`);
  }
  const targets: Record<string, URL | null> = {};
  for (const name of ["API_PROXY_TARGET", "STAFF_API_PROXY_TARGET", "API_INTERNAL_URL"]) {
    targets[name] = httpUrl(env[name], ["http:", "https:"]);
    if (!targets[name]) problems.push(`${name} must be set to the http(s):// address of the API in production`);
  }
  if (targets.API_PROXY_TARGET && targets.STAFF_API_PROXY_TARGET && targets.API_PROXY_TARGET.origin === targets.STAFF_API_PROXY_TARGET.origin) {
    problems.push("STAFF_API_PROXY_TARGET must be the staff service, not the public API");
  }
  if (!httpUrl(env.NEXT_PUBLIC_SITE_URL, ["https:"])) {
    problems.push("NEXT_PUBLIC_SITE_URL must be the https:// address of the site in production");
  }
  // Staging is private: robots.txt only asks crawlers to stay away. Production must stay public.
  const staging = env.STAGING_ACCESS_CREDENTIALS?.trim();
  if (env.ENVIRONMENT === "staging") {
    const separator = (staging ?? "").indexOf(":");
    const user = separator > 0 ? staging!.slice(0, separator) : "";
    const password = separator > 0 ? staging!.slice(separator + 1) : "";
    if (user.length < 4 || password.length < MIN_STAGING_PASSWORD_LENGTH) {
      problems.push(`STAGING_ACCESS_CREDENTIALS ("user:password", password ${MIN_STAGING_PASSWORD_LENGTH}+ characters) is required on staging`);
    }
  } else if (staging) {
    problems.push("STAGING_ACCESS_CREDENTIALS must not be set in production (it would lock the public out)");
  }
  const hops = env.TRUSTED_PROXY_HOPS?.trim();
  if (hops && !/^\d+$/.test(hops)) {
    problems.push("TRUSTED_PROXY_HOPS must be a whole number (the proxies in front of the web server)");
  }
  return problems;
}
