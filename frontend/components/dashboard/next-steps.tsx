"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, MessageSquare, UserPlus } from "lucide-react";
import Link from "next/link";

import { ResendVerificationButton } from "@/components/auth/resend-verification-button";
import { Badge } from "@/components/ui/badge";
import { useUnreadMessages } from "@/hooks/use-messages";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { Me, OwnProfile } from "@/lib/api/types";
import { pluralize } from "@/lib/format";

const EXPERIENCED = new Set(["enrolled", "alumni"]);
// Covered by their own steps below, so the profile step points at something else.
const SEPARATE_STEPS = new Set(["membership", "verification"]);

export interface NextStep {
  key: "email" | "university" | "university-email" | "profile" | "discovery";
  title: string;
  detail: string;
  href?: string;
  /** The link's own words, so each one says where it goes. */
  cta?: string;
  optional?: boolean;
}

/**
 * What a member could do next, worked out only from their own account: nothing here is a guess or
 * a nudge toward activity that doesn't exist. Ordered by what unlocks the most: a confirmed email,
 * a university, a verified university email (current students and alumni only), a fuller profile,
 * then the optional choice to appear in student search. `profile` is null while it loads.
 */
export function nextSteps(me: Me, profile: Pick<OwnProfile, "completion" | "preferences"> | null): NextStep[] {
  const steps: NextStep[] = [];
  const memberships = me.memberships ?? [];
  if (!me.email_verified) {
    steps.push({
      key: "email",
      title: "Confirm your email",
      detail: `Look for the confirmation email for ${me.email}. Asking, answering and contacting students need a confirmed email.`,
    });
  }
  if (memberships.length === 0) {
    steps.push({
      key: "university",
      title: "Add your university",
      detail: "The one you attend, attended or are considering. Suggestions and questions start from it.",
      href: "/settings/affiliations",
      cta: "Add a university",
    });
  }
  const experienced = memberships.filter((m) => EXPERIENCED.has(m.relationship));
  if (experienced.length > 0 && !experienced.some((m) => m.verification_status === "verified")) {
    const expired = experienced.some((m) => m.verification_status === "expired");
    steps.push({
      key: "university-email",
      title: expired ? "Renew your university email verification" : "Verify your university email",
      detail: "Your badge then shows the email's domain and the month you confirmed it, and nothing more.",
      href: "/settings/affiliations",
      cta: expired ? "Renew verification" : "Verify an email",
    });
  }
  if (profile) {
    const next = profile.completion.missing.find((item) => !SEPARATE_STEPS.has(item.key));
    if (profile.completion.percent < 100 && next) {
      steps.push({
        key: "profile",
        title: `Complete your profile (${profile.completion.percent}%)`,
        detail: `Next: ${next.label.toLowerCase()}. ${next.hint}`,
        href: "/profile/edit",
        cta: "Edit profile",
      });
    }
    if (me.email_verified && !profile.preferences.discoverable) {
      steps.push({
        key: "discovery",
        title: "Choose whether to appear in student search",
        detail: "You're hidden from search and recommendations, which is the default. Turn it on if you'd like students to find you.",
        href: "/settings/privacy",
        cta: "Privacy settings",
        optional: true,
      });
    }
  }
  return steps;
}

export function NextSteps({ me, profile }: { me: Me; profile: OwnProfile | null }) {
  const steps = nextSteps(me, profile);
  if (steps.length === 0) return null;
  return (
    <section aria-labelledby="next-steps-heading" className="rounded-xl border bg-card p-5 shadow-xs sm:p-6">
      <h2 id="next-steps-heading" className="font-heading text-lg font-semibold">
        Next steps
      </h2>
      <ol className="mt-4 divide-y">
        {steps.map((step) => (
          <li key={step.key} className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0 space-y-1">
              <p className="flex flex-wrap items-center gap-2 font-medium">
                {step.title}
                {step.optional ? <Badge variant="muted">Optional</Badge> : null}
              </p>
              <p className="text-sm text-pretty text-muted-foreground">{step.detail}</p>
            </div>
            {step.key === "email" ? (
              <ResendVerificationButton email={me.email} size="sm" className="shrink-0 sm:max-w-64" />
            ) : step.href ? (
              <Link
                href={step.href}
                className="inline-flex min-h-11 shrink-0 items-center gap-1 text-sm font-medium text-primary-ink underline-offset-4 hover:underline sm:min-h-0"
              >
                {step.cta} <ArrowRight className="size-3.5" aria-hidden="true" />
              </Link>
            ) : null}
          </li>
        ))}
      </ol>
    </section>
  );
}

const INCOMING_REQUESTS = { direction: "incoming" as const, limit: 100 };

/**
 * Requests and messages that are waiting for this member, from the same endpoints as Connections and
 * the header badge. Shown only when something is actually waiting; while loading or on an error
 * (unconfirmed accounts get 403 here) it shows nothing rather than a guess.
 */
export function WaitingOnYou({ me }: { me: Me }) {
  const requests = useQuery({
    queryKey: qk.connections.requests(INCOMING_REQUESTS),
    queryFn: () => unwrap(api.GET("/api/v1/connections/requests", { params: { query: INCOMING_REQUESTS } })),
    enabled: me.email_verified,
    retry: false,
  });
  const unread = useUnreadMessages(me.email_verified);
  const pending = (requests.data?.items ?? []).filter((request) => request.status === "pending");
  const messages = unread.data?.unread_messages ?? 0;
  if (pending.length === 0 && messages === 0) return null;
  const newest = pending[0];
  return (
    <section aria-labelledby="waiting-heading" className="rounded-xl border bg-card p-5 shadow-xs sm:p-6">
      <h2 id="waiting-heading" className="font-heading text-lg font-semibold">
        Waiting on you
      </h2>
      <ul className="mt-4 divide-y">
        {pending.length > 0 ? (
          <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between">
            <p className="flex items-start gap-2.5 text-sm">
              <UserPlus className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
              <span>
                <span className="font-medium">{pluralize(pending.length, "connection request")}</span>
                {newest ? (
                  <span className="text-muted-foreground">
                    {" "}
                    · newest from {newest.user.display_name}
                  </span>
                ) : null}
              </span>
            </p>
            <Link
              href="/connections?tab=received"
              className="inline-flex min-h-11 items-center gap-1 text-sm font-medium text-primary-ink underline-offset-4 hover:underline sm:min-h-0"
            >
              Review requests <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          </li>
        ) : null}
        {messages > 0 ? (
          <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between">
            <p className="flex items-start gap-2.5 text-sm">
              <MessageSquare className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
              <span className="font-medium">{pluralize(messages, "unread message")}</span>
            </p>
            <Link
              href="/messages"
              className="inline-flex min-h-11 items-center gap-1 text-sm font-medium text-primary-ink underline-offset-4 hover:underline sm:min-h-0"
            >
              Open messages <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          </li>
        ) : null}
      </ul>
    </section>
  );
}
