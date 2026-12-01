import type { MembershipOut, VerificationDeliveryStatus } from "@/lib/api/types";
import { formatMonthYear } from "@/lib/format";

/**
 * The domain part of a typed school address, normalized like the server does (lower case, no
 * trailing dot). D4c-1: a review request sends **only** this, never the address.
 * Returns null when there's no plausible domain to send.
 */
export function domainFromAddress(value: string): string | null {
  const at = value.lastIndexOf("@");
  const raw = (at >= 0 ? value.slice(at + 1) : value).trim().toLowerCase().replace(/\.+$/, "");
  if (!raw || raw.includes("@") || /\s/.test(raw) || !raw.includes(".")) return null;
  return raw;
}

export interface VerificationExplanationCopy {
  tone: "info" | "warning";
  text: string;
}

/**
 * What the member's own affiliation card says about a claim that isn't simply verified or
 * unverified. Plain, exact wording: never "verified student", never why staff acted.
 */
export function explainVerification(
  m: Pick<MembershipOut, "verification_detail" | "verification_scope" | "shared_group_name"> &
    Partial<Pick<MembershipOut, "verified_at" | "verification_extended_until">>,
): VerificationExplanationCopy | null {
  switch (m.verification_detail) {
    case "extended": {
      const from = m.verified_at ? ` from ${formatMonthYear(m.verified_at)}` : "";
      const until = m.verification_extended_until ? ` until ${formatMonthYear(m.verification_extended_until)}` : "";
      return {
        tone: "info",
        text: `Past verification${from}. While you're listed as an alum it shows as a past verification${until}, not as current access to that mailbox. Verify again with a current school address if you have one.`,
      };
    }
    case "pending_review":
      return { tone: "info", text: "Email verified previously. We're reviewing this school's email domain." };
    case "suspended":
      return { tone: "info", text: "Verification paused while we review this school's email domain. You don't need to do anything now." };
    case "needs_reverification":
      return { tone: "warning", text: "Please verify your school email again." };
    case "expired":
      return { tone: "warning", text: "Verification expired. Renew it with your current school email." };
    case "verified":
      if (m.verification_scope === "shared") {
        const group = m.shared_group_name ? `by ${m.shared_group_name}` : "across a district or system";
        return {
          tone: "info",
          text: `This email domain is shared ${group}. It shows you control that mailbox, not which campus you attend, so your campus stays self-reported.`,
        };
      }
      return null;
    default:
      return null;
  }
}

/** Whether the member can (re)start a verification for this claim from their card. */
export function canStartVerification(detail: MembershipOut["verification_detail"]): boolean {
  return detail === "unverified" || detail === "expired" || detail === "extended" || detail === "needs_reverification";
}

/** D4e-5 · What the member is told about their code email. Neutral on purpose: an address
 * problem never says whether it bounced, was rejected or was blocked. */
export function deliveryNotice(
  status: VerificationDeliveryStatus | undefined,
): { tone: "info" | "warning"; text: string; action?: "change" | "retry" } | null {
  switch (status) {
    case "delayed":
      return { tone: "info", text: "Your code is taking longer than usual to arrive. It may still come, so check your inbox and spam folder." };
    case "undeliverable":
      return { tone: "warning", text: "We couldn't deliver a code to that address. Check it, or try another address.", action: "change" };
    case "not_sent":
      return { tone: "warning", text: "We couldn't send your code just now. Please try again in a few minutes.", action: "retry" };
    default:
      return null;
  }
}

/** Keep checking only while the email is on its way. */
export function deliveryStillMoving(status: VerificationDeliveryStatus | undefined): boolean {
  return status === undefined || status === "sending" || status === "delayed";
}
