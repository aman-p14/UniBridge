import { ArrowRight, MapPin, Users } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { CampusIllustration, campusVariant } from "@/components/universities/campus-illustration";
import type { UniversityCard as UniversityCardData } from "@/lib/api/types";
import { pluralize } from "@/lib/format";
import { cn } from "@/lib/utils";

export function formatLocation(u: { city?: string | null; state?: string | null; country?: string | null }): string {
  return [u.city, u.state, u.country && u.country !== "US" ? u.country : null].filter(Boolean).join(", ");
}

/**
 * A monogram stands in for a logo (none are stored): a short name of one word is used as is
 * ("SMU", "Rice"); otherwise acronyms are kept and other words give an initial ("UT Dallas" →
 * "UTD", "Texas A&M" → "TA&M").
 */
export function universityMonogram(u: { name: string; short_name?: string | null }): string {
  const words = (u.short_name || u.name).split(/\s+/).filter((w) => /[A-Za-z]/.test(w) && !/^(of|the|at|and|&)$/i.test(w));
  if (words.length === 1 && words[0]!.length <= 5) return words[0]!;
  const letters = words.map((w) => (/^[A-Z&]{2,4}$/.test(w) ? w : w[0]!.toUpperCase())).join("");
  return letters.slice(0, 4) || "U";
}

// Light banner tints, chosen per university so the directory isn't one flat color.
const BANNERS = ["bg-lavender", "bg-sky", "bg-coral-soft", "bg-secondary"];

export function universityBanner(slug: string): string {
  let hash = 0;
  for (const char of slug) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return BANNERS[hash % BANNERS.length]!;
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
  const stats = [
    { label: university.major_count === 1 ? "Major" : "Majors", value: university.major_count ?? 0 },
    { label: university.course_count === 1 ? "Course" : "Courses", value: university.course_count ?? 0 },
    { label: "Q&A", value: university.question_count ?? 0 },
  ];
  return (
    <Link
      href={`/universities/${university.slug}`}
      className="group flex h-full flex-col overflow-hidden rounded-xl border bg-card shadow-xs transition-[box-shadow,border-color,translate] hover:border-primary/40 hover:shadow-lifted focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none motion-safe:hover:-translate-y-0.5"
    >
      <div className={cn("relative h-24 overflow-hidden", universityBanner(university.slug))}>
        <CampusIllustration
          variant={campusVariant(university.slug)}
          className="absolute inset-0 h-full w-full transition-transform duration-300 motion-safe:group-hover:scale-[1.03]"
        />
        {university.data_source === "demo_seed" ? (
          <Badge variant="warning" className="absolute top-3 right-3">
            Demo data
          </Badge>
        ) : null}
      </div>
      <div className="relative flex flex-1 flex-col gap-3 px-5 pt-9 pb-5">
        <span
          className="absolute -top-6 left-5 flex size-12 items-center justify-center rounded-lg border bg-card font-heading text-sm font-bold text-primary-ink shadow-xs"
          aria-hidden="true"
        >
          {universityMonogram(university)}
        </span>
        <div className="min-w-0">
          <Heading className="font-heading text-lg leading-snug font-semibold text-pretty group-hover:text-primary-ink">
            {university.name}
          </Heading>
          {location ? (
            <p className="mt-1 flex items-center gap-1 text-sm text-muted-foreground">
              <MapPin className="size-3.5 shrink-0" aria-hidden="true" />
              {location}
            </p>
          ) : null}
        </div>
        {university.overview ? (
          <p className="line-clamp-2 text-sm text-pretty text-muted-foreground">{university.overview}</p>
        ) : null}
        <dl className="grid grid-cols-3 divide-x rounded-lg border bg-background text-center">
          {stats.map((stat) => (
            <div key={stat.label} className="px-2 py-2">
              <dt className="text-xs text-muted-foreground">{stat.label}</dt>
              <dd className="font-heading font-semibold tabular-nums">{stat.value}</dd>
            </div>
          ))}
        </dl>
        <div className="mt-auto flex flex-wrap items-center justify-between gap-x-3 gap-y-2 pt-1">
          {contributors > 0 ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-success/12 px-2.5 py-1 text-xs font-medium text-success">
              <Users className="size-3.5" aria-hidden="true" />
              {pluralize(contributors, "verified student")} ready to help
            </span>
          ) : (
            <span className="text-xs text-muted-foreground">No verified students yet · Ask the first question</span>
          )}
          <span className="inline-flex items-center gap-1 text-sm font-medium text-primary-ink">
            View university
            <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
          </span>
        </div>
      </div>
    </Link>
  );
}
