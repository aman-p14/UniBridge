import { ArrowRight, Lightbulb } from "lucide-react";
import Link from "next/link";

import { ConnectionActions } from "@/components/connections/connection-actions";
import { DemoBadge, DemoCaption, VerificationBadge } from "@/components/shared/badges";
import { UserAvatar } from "@/components/shared/user-avatar";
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

// Shared attributes that count once each (courses and interests are counted from their lists).
const SHARED_ONCE = new Set(["same_major", "same_academic_year", "transfer_experience", "transferred_from_your_university"]);

/**
 * How many things you and this member actually have in common, counted from what the API says you
 * share: each shared course and interest, plus a shared major, academic year, transfer experience or
 * university. Mentorship is a complementary match, not something shared, so it isn't counted (it still
 * appears in the explanation). The relevance score itself only orders results; it isn't shown.
 */
export function thingsInCommon(card: Pick<StudentCardData, "match_reasons" | "shared_courses" | "shared_interests">): number {
  const once = new Set((card.match_reasons ?? []).map((reason) => reason.type).filter((type) => SHARED_ONCE.has(type)));
  return (card.shared_courses?.length ?? 0) + (card.shared_interests?.length ?? 0) + once.size;
}

/**
 * Discovery result (search, recommendations, university students). It reads in the order people
 * decide: who (avatar, name), what they are and what was verified, why you might connect, then what
 * to do. The profile is the main destination: the name is the card's heading and its link, stretched
 * over the card. Connect stays a quiet secondary action, above the stretched link with the badge's
 * tooltip, so each keeps working on its own.
 */
export function StudentCard({
  card,
  className,
  headingLevel = 3,
}: {
  card: StudentCardData;
  className?: string;
  headingLevel?: 2 | 3;
}) {
  const { user } = card;
  const Heading = headingLevel === 2 ? "h2" : "h3";
  const affiliation = card.affiliation ?? user.affiliation ?? null;
  // The year joins the affiliation line; "Other" says nothing on its own, so it's left out.
  const year = card.academic_year && card.academic_year !== "other" ? label(ACADEMIC_YEAR_LABELS, card.academic_year) : null;
  const details = [affiliationLine(affiliation), year].filter(Boolean).join(" · ");
  const sharedInterests = card.shared_interests ?? [];
  const sharedCourses = card.shared_courses ?? [];
  const common = thingsInCommon(card);
  return (
    <article
      className={cn(
        "relative flex h-full flex-col gap-3 rounded-xl border bg-card p-5 shadow-xs",
        !user.masked && "transition-[border-color,box-shadow] duration-200 hover:border-primary/30 hover:shadow-sm",
        className,
      )}
    >
      <div className="flex items-start gap-3">
        <UserAvatar name={user.masked ? "?" : user.display_name} seed={user.masked ? "masked" : user.id} size="md" />
        <div className="min-w-0 flex-1 space-y-0.5">
          {user.masked ? (
            <p className="pt-2 font-medium text-muted-foreground">UniBridge member</p>
          ) : (
            <Heading className="font-heading text-lg leading-snug font-semibold text-pretty [overflow-wrap:anywhere]">
              <Link
                href={`/students/${user.id}`}
                className="after:absolute after:inset-0 after:rounded-xl after:content-[''] hover:text-primary-ink hover:underline focus-visible:outline-none focus-visible:after:ring-3 focus-visible:after:ring-ring/50"
              >
                {user.display_name}
              </Link>
            </Heading>
          )}
          {details ? <p className="text-sm text-pretty">{details}</p> : null}
        </div>
      </div>
      {affiliation || user.is_demo ? (
        <div className="relative z-10 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 self-start">
          {affiliation ? <VerificationBadge affiliation={affiliation} /> : null}
          {/* Quiet, as on university cards: the page explains "Demo account" once. */}
          {user.is_demo ? <DemoCaption>Demo account</DemoCaption> : null}
        </div>
      ) : null}
      {!user.masked && user.headline ? <p className="line-clamp-2 text-sm text-pretty text-muted-foreground">{user.headline}</p> : null}
      {/* Every reason to connect in one place: how much you share, the explanation, then the specifics. */}
      {card.match_explanation || common > 0 ? (
        <div className="space-y-1.5 rounded-lg bg-sky/70 p-3 text-sm">
          {common > 0 ? (
            <p className="text-xs font-semibold text-primary-ink">{common === 1 ? "1 thing" : `${common} things`} in common</p>
          ) : null}
          {card.match_explanation ? (
            <p className="flex gap-2 text-pretty">
              <Lightbulb className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
              {card.match_explanation}
            </p>
          ) : null}
          {sharedInterests.length > 0 ? (
            <p className="text-pretty">
              <span className="text-muted-foreground">Shared interests: </span>
              {sharedInterests.map((interest) => interest.name).join(", ")}
            </p>
          ) : null}
          {sharedCourses.length > 0 ? (
            <p className="text-pretty">
              <span className="text-muted-foreground">Shared courses: </span>
              {sharedCourses.map((course) => course.code).join(", ")}
            </p>
          ) : null}
        </div>
      ) : null}
      {!user.masked ? (
        <div className="relative z-10 mt-auto flex flex-wrap items-center justify-between gap-3 border-t pt-3">
          <Link
            href={`/students/${user.id}`}
            className="inline-flex items-center gap-1 text-sm font-medium text-primary-ink underline-offset-4 hover:underline"
          >
            View profile <ArrowRight className="size-3.5" aria-hidden="true" />
            <span className="sr-only">of {user.display_name}</span>
          </Link>
          <ConnectionActions compact userId={user.id} name={user.display_name} state={card} universityId={affiliation?.university_id} />
        </div>
      ) : null}
    </article>
  );
}

