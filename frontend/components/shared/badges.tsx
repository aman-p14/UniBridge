import { BadgeCheck, CircleDashed, FlaskConical, History, Info } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatMonthYear } from "@/lib/format";
import { DATA_SOURCE_LABELS, label, RELATIONSHIP_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

/** Structural subset of the API's AffiliationBadge. */
export interface AffiliationLike {
  university_name: string;
  university_short_name?: string | null;
  relationship: string;
  verified: boolean;
  verification_current?: boolean;
  verified_domain?: string | null;
  verified_at?: string | null;
  /** D4c-3: "shared" = a district- or system-wide domain (proves the mailbox, not the campus). */
  verification_scope?: "institution" | "shared" | null;
  /** Named only when the server has it from authoritative data. */
  shared_group_name?: string | null;
  /** D4d-3: "historical" = an alum's past verification (not current mailbox control). */
  verification_basis?: "current" | "historical" | null;
}

/**
 * States exactly what was verified and when. Never implies the university endorses anyone.
 * Unverified relationships are labelled self-reported.
 */
// Long domains ("Verified some-university.edu email · Oct 2026") must not widen narrow cards: the
// badge shrinks to its container. The full form wraps onto a second line rather than cut off the
// domain or the date; the short form stays on one line.
const FITS_CONTAINER = "max-w-full min-w-0 shrink cursor-default";
const WRAPS = "h-auto min-h-5 whitespace-normal text-left";

export function VerificationBadge({
  affiliation,
  className,
  compact = false,
  inert = false,
}: {
  affiliation: AffiliationLike;
  className?: string;
  compact?: boolean;
  /** Static: no tooltip and not focusable. For illustrations and examples whose text already says what the tooltip would. */
  inert?: boolean;
}) {
  const school = affiliation.university_short_name || affiliation.university_name;
  const fit = cn(FITS_CONTAINER, !compact && WRAPS, className);
  const text = compact ? "truncate" : "min-w-0 [overflow-wrap:anywhere]";
  const focusable = inert ? undefined : 0;
  if (!affiliation.verified || !affiliation.verified_domain) {
    const badge = (
      <Badge variant="muted" className={fit} tabIndex={focusable}>
        <CircleDashed aria-hidden="true" />
        <span className={text}>
          {compact ? "Self-reported" : `Self-reported · ${label(RELATIONSHIP_LABELS, affiliation.relationship)}`}
        </span>
      </Badge>
    );
    if (inert) return badge;
    return (
      <Tooltip>
        <TooltipTrigger asChild>{badge}</TooltipTrigger>
        <TooltipContent className="max-w-64">
          This member says they’re connected to {school}, but hasn’t verified a school email.
        </TooltipContent>
      </Tooltip>
    );
  }
  const when = affiliation.verified_at ? formatMonthYear(affiliation.verified_at) : null;
  const past = affiliation.verification_current === false;
  const shared = affiliation.verification_scope === "shared";
  const group = shared ? affiliation.shared_group_name : null;
  const sharedText = shared ? (group ? ` (shared by ${group})` : " (shared)") : "";
  const historical = affiliation.verification_basis === "historical";
  const badge = (
    <Badge variant="success" className={fit} tabIndex={focusable}>
      {historical ? <History aria-hidden="true" /> : <BadgeCheck aria-hidden="true" />}
      <span className={text}>
        {historical
          ? compact
            ? "Past email verification"
            : `Past verification: ${affiliation.verified_domain} email${sharedText}${when ? ` · ${when}` : ""}`
          : compact
            ? `Verified email${shared ? " (shared)" : ""}`
            : `Verified ${affiliation.verified_domain} email${sharedText}${when ? ` · ${when}` : ""}`}
      </span>
    </Badge>
  );
  if (inert) return badge;
  if (historical) {
    return (
      <Tooltip>
        <TooltipTrigger asChild>{badge}</TooltipTrigger>
        <TooltipContent className="max-w-72">
          This alum confirmed access to a {affiliation.verified_domain} email address{when ? ` in ${when}` : ""}. It&apos;s a
          past check: it doesn&apos;t show they still have that mailbox, that they graduated, or which campus they attend, and
          UniBridge isn&apos;t affiliated with or endorsed by {school}.
        </TooltipContent>
      </Tooltip>
    );
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>{badge}</TooltipTrigger>
      <TooltipContent className="max-w-72">
        {past ? "Confirmed" : "This member confirmed"} access to a {affiliation.verified_domain} email
        address{when ? ` in ${when}` : ""}.{" "}
        {shared
          ? `That address is shared ${group ? `by ${group}` : "across a district or system"}, so it doesn’t show which campus they attend; the ${school} affiliation is self-reported. `
          : ""}
        That doesn’t confirm enrollment or graduation, and UniBridge isn’t affiliated with or endorsed by {school}.
      </TooltipContent>
    </Tooltip>
  );
}

/**
 * Quiet per-card marker for seeded data ("Demo data" universities, "Demo account" members). Used in
 * directories, where the page states once what it means, so the cards don't repeat a warning badge.
 */
export function DemoCaption({ children, className }: { children: string; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs text-muted-foreground", className)}>
      <FlaskConical className="size-3 text-warning-foreground dark:text-warning" aria-hidden="true" />
      {children}
    </span>
  );
}

export function DemoBadge({ className }: { className?: string }) {
  return (
    <Badge variant="warning" className={className}>
      <FlaskConical aria-hidden="true" /> Demo account
    </Badge>
  );
}

/** Labels where a university fact came from (demo seed, official, admin, member suggestion). */
export function SourceLabel({
  source,
  sourceUrl,
  className,
}: {
  source: string;
  sourceUrl?: string | null;
  className?: string;
}) {
  const official = source === "official";
  return (
    <p
      className={cn(
        "inline-flex items-start gap-1.5 text-xs text-muted-foreground",
        !official && "text-warning-foreground dark:text-warning",
        className,
      )}
    >
      <Info className="mt-px size-3.5 shrink-0" aria-hidden="true" />
      <span>
        {label(DATA_SOURCE_LABELS, source)}
        {sourceUrl ? (
          <>
            {" · "}
            <a
              href={sourceUrl}
              target="_blank"
              rel="nofollow noopener noreferrer"
              className="underline underline-offset-2 hover:text-foreground"
            >
              Source
            </a>
          </>
        ) : null}
      </span>
    </p>
  );
}
