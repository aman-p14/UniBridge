import { ArrowRight, Landmark, MapPin, Users } from "lucide-react";
import Link from "next/link";

import { DemoCaption } from "@/components/shared/badges";
import type { UniversityCard as UniversityCardData } from "@/lib/api/types";
import { pluralize } from "@/lib/format";
import { cn } from "@/lib/utils";

export function formatLocation(u: { city?: string | null; state?: string | null; country?: string | null }): string {
  return [u.city, u.state, u.country && u.country !== "US" ? u.country : null].filter(Boolean).join(", ");
}

/**
 * Abbreviations confirmed by the project's own records, by slug. "UTA" and "UTD" are how
 * the seed data names these universities (UTA also matches uta.edu); "TAMU" and "TTU" are
 * their verification email domains (tamu.edu, ttu.edu). Add one only once it's confirmed:
 * generated initials ("TA&M", or "UTA" for both UT Austin and UT Arlington) read as mistakes to
 * the people who know these schools.
 */
const CONFIRMED_ABBREVIATIONS: Record<string, string> = {
  "ut-arlington": "UTA",
  "ut-dallas": "UTD",
  "texas-a-and-m": "TAMU",
  "texas-tech": "TTU",
};

/**
 * Text for the logo stand-in (no logos are stored): a confirmed abbreviation, or the university's
 * own short name when it's one short word ("UNT", "SMU", "Rice"). Otherwise null: initials are
 * never invented.
 */
export function universityMonogram(u: { slug: string; name: string; short_name?: string | null }): string | null {
  const confirmed = CONFIRMED_ABBREVIATIONS[u.slug];
  if (confirmed) return confirmed;
  const own = (u.short_name || u.name).trim();
  return /^\S{1,5}$/.test(own) && /[A-Za-z]/.test(own) ? own : null;
}

/** The monogram, or a building icon when there's no confirmed one. Decorative: the name is always shown. */
export function UniversityMonogram({
  university,
  iconClassName,
}: {
  university: { slug: string; name: string; short_name?: string | null };
  iconClassName?: string;
}) {
  return universityMonogram(university) ?? <Landmark className={cn("size-5", iconClassName)} aria-hidden="true" />;
}

/**
 * The catalog facts that exist, in plain words ("19 majors", "13 courses", "328 questions"). Zeros are
 * left out: a row of zeros says nothing and drowned out the facts that do exist.
 */
export function universityFacts(counts: { majors?: number | null; courses?: number | null; questions?: number | null }): string[] {
  const facts: string[] = [];
  if (counts.majors) facts.push(pluralize(counts.majors, "major"));
  if (counts.courses) facts.push(pluralize(counts.courses, "course"));
  if (counts.questions) facts.push(pluralize(counts.questions, "question"));
  return facts;
}

/** Facts joined so a separator never ends a line: each "·" stays with the item after it. */
export const FACT_SEPARATOR = " · ";

/** The logo stand-in's tile: one brand tint for every university (no color is picked per name). */
export const MONOGRAM_TILE = "flex shrink-0 items-center justify-center bg-lavender font-heading font-bold text-primary-ink";

/**
 * "3 email-verified members", in green because a school email was checked (mailbox control only;
 * enrollment stays self-reported). Only for a real count above
 * zero: it counts members a visitor could actually contact (verified, in student search, accepting
 * requests), as the API's `verified_contributor_count` does.
 */
export function VerifiedStudentCount({ count, className }: { count: number; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full bg-success/12 px-2.5 py-1 text-xs font-medium text-success", className)}>
      <Users className="size-3.5" aria-hidden="true" />
      {pluralize(count, "email-verified member")}
    </span>
  );
}

/** Directory card. Every number is a real count; members are counted only if a visitor could contact them. */
export function UniversityCard({
  university,
  headingLevel = 2,
}: {
  university: UniversityCardData;
  headingLevel?: 2 | 3;
}) {
  const Heading = headingLevel === 3 ? "h3" : "h2";
  const location = formatLocation(university);
  const contributors = university.verified_contributor_count ?? 0;
  const questions = university.question_count ?? 0;
  const facts = universityFacts({ majors: university.major_count, courses: university.course_count, questions });
  return (
    // The whole card is the link, so the hover is earned; it stays a hint (border tint, Raised shadow)
    // with no lift or zoom.
    <Link
      href={`/universities/${university.slug}`}
      className="group flex h-full flex-col rounded-xl border bg-card shadow-xs transition-[border-color,box-shadow] duration-200 hover:border-primary/40 hover:shadow-sm focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none"
    >
      <div className="flex flex-1 flex-col gap-3 p-5">
        <div className="flex items-start gap-3">
          <span className={cn(MONOGRAM_TILE, "size-10 rounded-lg text-xs")} aria-hidden="true">
            <UniversityMonogram university={university} />
          </span>
          <div className="min-w-0">
            <Heading className="font-heading text-lg leading-snug font-semibold text-pretty group-hover:text-primary-ink">
              {university.name}
            </Heading>
            {location || university.data_source === "demo_seed" || university.operating_status !== "open" ? (
              <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
                {location ? (
                  <p className="flex items-center gap-1 text-sm text-muted-foreground">
                    <MapPin className="size-3.5 shrink-0" aria-hidden="true" />
                    {location}
                  </p>
                ) : null}
                {university.data_source === "demo_seed" ? <DemoCaption>Demo data</DemoCaption> : null}
                {university.operating_status !== "open" ? (
                  <span className="text-xs font-medium text-muted-foreground">
                    {university.operating_status === "merged" ? "Merged" : "Closed"}
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
        {university.overview ? (
          <p className="line-clamp-2 text-sm text-pretty text-muted-foreground">{university.overview}</p>
        ) : null}
        {/* Facts and footer sit at the bottom, so they line up across a row whatever the name's length. */}
        <div className="mt-auto flex flex-col gap-3 border-t pt-3">
          <p className="text-sm">
            {facts.length > 0 ? <span className="tabular-nums">{facts.join(FACT_SEPARATOR)}</span> : null}
            {questions === 0 ? (
              <span className="text-muted-foreground">{facts.length > 0 ? FACT_SEPARATOR : null}No questions yet</span>
            ) : null}
          </p>
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
            {contributors > 0 ? (
              <VerifiedStudentCount count={contributors} />
            ) : (
              <span className="text-xs text-muted-foreground">No email-verified members yet</span>
            )}
            {/* ml-auto keeps the link on the right even when the line above wraps. */}
            <span className="ml-auto inline-flex items-center gap-1 text-sm font-medium text-primary-ink">
              View university
              <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
            </span>
          </div>
        </div>
      </div>
    </Link>
  );
}
