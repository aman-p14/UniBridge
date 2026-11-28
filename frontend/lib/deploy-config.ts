/**
 * Deployment checks for the web app, mirroring the API's production guards
 * (backend `app/core/config.py`). Pure, so `next.config.ts` and the unit tests share it.
 *
 * `ENVIRONMENT=production` (the same variable the API uses) marks a real deployment. Local and
 * E2E production builds don't set it, so they keep the development defaults.
 */
export const DEFAULT_SUPPORT_EMAIL = "support@unibridge.example";

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function productionConfigProblems(env: Record<string, string | undefined>): string[] {
  if (env.ENVIRONMENT !== "production") return [];
  const problems: string[] = [];
  const support = env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim();
  if (!support) {
    problems.push("NEXT_PUBLIC_SUPPORT_EMAIL must be set to a real, monitored address in production");
  } else if (!EMAIL.test(support) || /\.example$/i.test(support)) {
    problems.push(`NEXT_PUBLIC_SUPPORT_EMAIL must be a real address in production (got "${support}")`);
  }
  return problems;
}
