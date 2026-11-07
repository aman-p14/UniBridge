import { ArrowRight, Lightbulb } from "lucide-react";
import Link from "next/link";

import { ConnectionActions } from "@/components/connections/connection-actions";
import { DemoBadge, VerificationBadge } from "@/components/shared/badges";
import { UserAvatar } from "@/components/shared/user-avatar";
import { Badge } from "@/components/ui/badge";
import type { AffiliationBadge, StudentCard as StudentCardData, UserSummary } from "@/lib/api/types";
import { ACADEMIC_YEAR_LABELS, label, RELATIONSHIP_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

/** "Current student · Computer Science · Class of 2027 · Transfer" */
export function affiliationLine(affiliation: AffiliationBadge | null | undefined): string | null {
  if (!affiliation) return null;
  return [
    label(RELATIONSHIP_LABELS, affiliation.relationship),
    affiliation.university_short_name || affiliation.university_name,
    affiliation.major_name,
    affiliation.graduation_year ? `Class of ${affiliation.graduation_year}` : null,
    affiliation.is_transfer ? "Transfer" : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Name + avatar for a `UserSummary`. Masked members render as "UniBridge member" with no link. */
export function MemberIdentity({ user, size = "md" }: { user: UserSummary; size?: "sm" | "md" | "lg" }) {
  if (user.masked) {
    return (
      <div className="flex items-center gap-3">
        <UserAvatar name="?" seed="masked" size={size} />
        <p className="font-medium text-muted-foreground">UniBridge member</p>
      </div>
    );
  }
  return (
    <div className="flex min-w-0 items-center gap-3">
      <UserAvatar name={user.display_name} seed={user.id} size={size} />
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 font-heading font-semibold">
          <span className="truncate">{user.display_name}</span>
          {user.is_demo ? <DemoBadge /> : null}
        </p>
        {user.headline ? <p className="truncate text-sm text-muted-foreground">{user.headline}</p> : null}
      </div>
    </div>
  );
}

// Decorative profile banners, stable per member, so a results grid isn't one flat color.
const BANNERS = ["bg-lavender", "bg-sky", "bg-coral-soft"];

function bannerFor(seed: string): string {
  let hash = 0;
  for (const char of seed) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return BANNERS[hash % BANNERS.length]!;
}

/** Discovery result (search, recommendations, university students), styled as a profile card. */
export function StudentCard({ card, className }: { card: StudentCardData; className?: string }) {
  const { user } = card;
  const affiliation = card.affiliation ?? user.affiliation ?? null;
  const line = affiliationLine(affiliation);
  return (
    <article
      className={cn(
        "flex h-full flex-col overflow-hidden rounded-xl border bg-card shadow-xs transition-shadow hover:shadow-sm",
        className,
      )}
    >
      <div className={cn("h-14", user.masked ? "bg-muted" : bannerFor(user.id))} aria-hidden="true" />
      <div className="flex flex-1 flex-col gap-4 px-5 pb-5">
        <div className="-mt-7 flex items-end justify-between gap-3">
          <UserAvatar
            name={user.masked ? "?" : user.display_name}
            seed={user.masked ? "masked" : user.id}
            size="lg"
            className="ring-4 ring-card"
          />
          {card.match_score > 0 ? (
            <span
              className="mb-1 shrink-0 rounded-full bg-lavender px-2.5 py-1 text-xs font-semibold text-primary-ink"
              title="Relevance score: how many of your majors, courses, interests and path you share. It isn't a compatibility rating."
            >
              Relevance {card.match_score}
            </span>
          ) : null}
        </div>
        {user.masked ? (
          <p className="font-medium text-muted-foreground">UniBridge member</p>
        ) : (
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-2 font-heading text-lg leading-snug font-semibold">
              <span className="truncate">{user.display_name}</span>
              {user.is_demo ? <DemoBadge /> : null}
            </p>
            {user.headline ? <p className="line-clamp-2 text-sm text-muted-foreground">{user.headline}</p> : null}
          </div>
        )}
        {affiliation ? (
          <div className="space-y-2">
            {line ? <p className="text-sm font-medium">{line}</p> : null}
            <VerificationBadge affiliation={affiliation} />
          </div>
        ) : null}
        {card.academic_year ? (
          <p className="text-sm text-muted-foreground">{label(ACADEMIC_YEAR_LABELS, card.academic_year)}</p>
        ) : null}
        {card.match_explanation ? (
          <p className="flex gap-2 rounded-lg bg-sky/70 p-3 text-sm text-pretty">
            <Lightbulb className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
            {card.match_explanation}
          </p>
        ) : null}
        {card.shared_interests && card.shared_interests.length > 0 ? (
          <ul className="flex flex-wrap gap-1.5" aria-label="Shared interests">
            {card.shared_interests.map((interest, index) => (
              <li key={interest.id}>
                <Badge variant={index % 2 === 0 ? "brand" : "sky"}>{interest.name}</Badge>
              </li>
            ))}
          </ul>
        ) : null}
        {card.shared_courses && card.shared_courses.length > 0 ? (
          <p className="text-sm text-muted-foreground">
            Shared courses: {card.shared_courses.map((course) => course.code).join(", ")}
          </p>
        ) : null}
        {!user.masked ? (
          <div className="mt-auto flex flex-wrap items-center justify-between gap-3 border-t pt-4">
            <Link
              href={`/students/${user.id}`}
              className="inline-flex items-center gap-1 text-sm font-medium text-primary-ink hover:underline"
            >
              View profile <ArrowRight className="size-3.5" aria-hidden="true" />
              <span className="sr-only">of {user.display_name}</span>
            </Link>
            <ConnectionActions
              compact
              userId={user.id}
              name={user.display_name}
              state={card}
              universityId={affiliation?.university_id}
            />
          </div>
        ) : null}
      </div>
    </article>
  );
}

