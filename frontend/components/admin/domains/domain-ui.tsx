"use client";

import { Check, Copy, Globe, Inbox, Network, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { rateLimitMessage } from "@/components/admin/domains/step-up";
import { SubNav, type SubNavItem } from "@/components/layout/sub-nav";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useMe } from "@/hooks/use-me";
import { errorMessage, isApiError } from "@/lib/api/errors";
import {
  DOMAIN_STATUS_LABELS,
  label,
  LINK_STATUS_LABELS,
  VERIFICATION_RECORD_STATE_LABELS,
} from "@/lib/labels";

/** D4b-1: Domains, Requests, Reviews (administrators only) and Groups. */
export function DomainsNav() {
  const { data: me } = useMe();
  const items: SubNavItem[] = [
    { href: "/admin/domains", label: "Domains", icon: Globe },
    { href: "/admin/domains/requests", label: "Requests", icon: Inbox },
    ...(me?.role === "admin" ? [{ href: "/admin/domains/reviews", label: "Reviews", icon: ShieldCheck }] : []),
    { href: "/admin/domains/groups", label: "Groups", icon: Network },
  ];
  return <SubNav label="Email domains" items={items} />;
}

export type StaffRole = "moderator" | "admin";

/** The signed-in staff role (the server enforces every action regardless of what this says). */
export function useStaffRole(): StaffRole | null {
  const { data: me } = useMe();
  return me?.role === "admin" ? "admin" : me?.role === "moderator" ? "moderator" : null;
}

const DOMAIN_VARIANT: Record<string, "success" | "destructive" | "brand" | "muted" | "info"> = {
  approved: "success",
  revoked: "destructive",
  pending_review: "brand",
  discovered: "info",
};

/** Status in words (colour only reinforces it). */
export function DomainStatusBadge({ status }: { status: string }) {
  return <Badge variant={DOMAIN_VARIANT[status] ?? "muted"}>{label(DOMAIN_STATUS_LABELS, status)}</Badge>;
}

export function LinkStatusBadge({ status }: { status: string }) {
  const variant = status === "approved" ? "success" : status === "revoked" ? "destructive" : status === "proposed" ? "brand" : "muted";
  return <Badge variant={variant}>{label(LINK_STATUS_LABELS, status)}</Badge>;
}

export function RecordStateBadge({ state }: { state: string }) {
  const variant = state === "trusted" ? "success" : state === "suspended" ? "destructive" : state === "pending_domain_review" ? "warning" : "muted";
  return <Badge variant={variant}>{label(VERIFICATION_RECORD_STATE_LABELS, state)}</Badge>;
}

/**
 * What to tell staff when an action fails. The server's own message for state and evidence
 * conflicts (409) and validation; plain wording for roles, limits and outages.
 */
export function actionErrorMessage(error: unknown): string {
  if (isApiError(error)) {
    if (error.code === "rate_limited") return rateLimitMessage(error);
    if (error.status === 403) return "Only UniBridge administrators can make this decision.";
    if (error.status === 404) return "This item no longer exists. Refresh the page.";
  }
  return errorMessage(error);
}

/** Banded request counts (D4-12): exact only from 3 up. */
export function requestCountText(requests: number | null | undefined, few: boolean): string {
  if (few || requests == null) return "Fewer than 3 requests";
  return `${requests} requests`;
}

/** D4b-4: a copyable audit request id. */
export function CopyRequestId({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="inline-flex items-center gap-1">
      <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs break-all">{value}</code>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="size-8 max-sm:size-11"
        aria-label={copied ? "Request id copied" : `Copy request id ${value}`}
        onClick={() => {
          void navigator.clipboard?.writeText(value).then(() => {
            setCopied(true);
            window.setTimeout(() => setCopied(false), 2000);
          });
        }}
      >
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
      </Button>
      <span className="sr-only" aria-live="polite">
        {copied ? "Copied" : ""}
      </span>
    </span>
  );
}
