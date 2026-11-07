import { isApiError } from "@/lib/api/errors";
import { formatDate } from "@/lib/format";

/**
 * Sign-in message for a suspended account (`account_suspended`, sent only after the password
 * matched): when it ends and how to ask for a review. Null for any other error.
 */
export function suspensionMessage(error: unknown): string | null {
  if (!isApiError(error) || error.code !== "account_suspended") return null;
  const details = (error.details ?? {}) as { until?: string | null; support_email?: string };
  const contact = details.support_email ? ` To ask for a review, email ${details.support_email}.` : "";
  if (details.until) {
    const until = formatDate(details.until, { dateStyle: "medium", timeStyle: "short" });
    return `Your account is suspended until ${until}.${contact}`;
  }
  return `Your account is disabled.${contact}`;
}
