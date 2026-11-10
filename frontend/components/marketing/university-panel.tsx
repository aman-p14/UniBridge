import { ArrowRight, FlaskConical } from "lucide-react";
import Link from "next/link";
import { cache } from "react";

import { AskQuestionLink, VerifyEmailLink } from "@/components/marketing/member-aware";
import { DemoCaption } from "@/components/shared/badges";
import {
  FACT_SEPARATOR,
  formatLocation,
  MONOGRAM_TILE,
  UniversityMonogram,
  VerifiedStudentCount,
} from "@/components/universities/university-card";
import { Skeleton } from "@/components/ui/skeleton";
import { safeServerData, serverApi } from "@/lib/api/server";
import type { UniversityCard as UniversityCardData } from "@/lib/api/types";
import { pluralize } from "@/lib/format";
import { cn } from "@/lib/utils";

/** How many universities the homepage lists; the directory has the rest. */
export const PANEL_SIZE = 5;

/** Most to show first: students to talk to, then questions, then courses (ties keep the API's order). */
export function byContent(a: UniversityCardData, b: UniversityCardData): number {
  return (
    (b.verified_contributor_count ?? 0) - (a.verified_contributor_count ?? 0) ||
    (b.question_count ?? 0) - (a.question_count ?? 0) ||
    (b.course_count ?? 0) - (a.course_count ?? 0)
  );
}

export interface PanelData {
  universities: UniversityCardData[];
  /** The directory's total, from the API. */
  universityTotal: number;
  /** Public questions, from the API. */
  questionTotal: number;
}

/** Nobody anywhere in the directory can be contacted yet (verified, in student search, accepting requests). */
export function noneAvailable(universities: UniversityCardData[]): boolean {
  return universities.every((university) => (university.verified_contributor_count ?? 0) === 0);
}

/**
 * What UniBridge lists for a university, worded as coverage: "19 majors and 13 courses listed" is a
 * count of what's on UniBridge so far, not the institution's catalog. Questions are UniBridge's own.
 */
export function coverageLine(university: Pick<UniversityCardData, "major_count" | "course_count" | "question_count">): string | null {
  const listed = [
    university.major_count ? pluralize(university.major_count, "major") : null,
    university.course_count ? pluralize(university.course_count, "course") : null,
  ].filter((part): part is string => part !== null);
  const parts = [
    listed.length > 0 ? `${listed.join(" and ")} listed` : null,
    university.question_count ? pluralize(university.question_count, "question") : null,
  ].filter((part): part is string => part !== null);
  return parts.length > 0 ? parts.join(FACT_SEPARATOR) : null;
}

/**
 * Everything the panel says, derived only from what the API returned. Totals leave out zeros, and
 * there is deliberately no total of verified students: counts are per university, and adding them
 * up would count someone verified at two universities twice.
 */
export function panelContent({ universities, universityTotal, questionTotal }: PanelData) {
  const rows = [...universities].sort(byContent).slice(0, PANEL_SIZE);
  const summary = [
    universityTotal > 0 ? pluralize(universityTotal, "university", "universities") : null,
    questionTotal > 0 ? pluralize(questionTotal, "question") : null,
  ].filter((part): part is string => part !== null);
  return {
    rows,
    summary,
    /** Every listed university is seed data: say so once instead of on every row. */
    allDemo: rows.length > 0 && rows.every((university) => university.data_source === "demo_seed"),
    noneAvailable: noneAvailable(universities),
    more: Math.max(universityTotal, universities.length) > rows.length,
  };
}

const ROW_LINK =
  "after:absolute after:inset-0 after:content-[''] hover:text-primary-ink hover:underline focus-visible:outline-none focus-visible:after:ring-3 focus-visible:after:ring-ring/50 focus-visible:after:ring-inset";

function PanelRow({ university, showDemo }: { university: UniversityCardData; showDemo: boolean }) {
  const details = [formatLocation(university), coverageLine(university)].filter(Boolean).join(FACT_SEPARATOR);
  const available = university.verified_contributor_count ?? 0;
  const demo = showDemo && university.data_source === "demo_seed";
  const detailsId = `panel-${university.id}-details`;
  return (
    // The name is the link, stretched over the row, so the hover matches what a click does. Its
    // description carries the row's facts, so they're announced along with the name.
    <li className="relative flex items-start gap-3 px-4 py-3 transition-colors duration-150 hover:bg-muted/50 sm:px-5">
      <span className={cn(MONOGRAM_TILE, "size-10 rounded-lg text-xs")} aria-hidden="true">
        <UniversityMonogram university={university} />
      </span>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="font-heading leading-snug font-semibold text-pretty">
          <Link href={`/universities/${university.slug}`} className={ROW_LINK} aria-describedby={detailsId}>
            {university.name}
          </Link>
        </p>
        <div id={detailsId} className="space-y-1.5">
          {details ? <p className="text-sm text-pretty text-muted-foreground tabular-nums">{details}</p> : null}
          {available > 0 || demo ? (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              {available > 0 ? <VerifiedStudentCount count={available} /> : null}
              {demo ? <DemoCaption>Demo data</DemoCaption> : null}
            </div>
          ) : null}
        </div>
      </div>
    </li>
  );
}

const FRAME = "overflow-hidden rounded-xl border bg-card shadow-xs";
const HEADING = "font-heading text-base font-semibold";
const FOOT_LINK =
  "inline-flex min-h-11 items-center gap-1 font-medium text-primary-ink underline-offset-4 hover:underline sm:min-h-6";

/** The homepage's university list: real listings and counts from the API, nothing else. */
export function UniversityPanelView({ data }: { data: PanelData | null }) {
  if (!data || data.universities.length === 0) {
    return (
      <section aria-labelledby="directory-panel-heading" className={FRAME}>
        <h2 id="directory-panel-heading" className={cn(HEADING, "border-b px-4 py-3 sm:px-5")}>
          Universities in the directory
        </h2>
        <p className="px-4 py-6 text-sm text-muted-foreground sm:px-5">
          The directory didn&apos;t load just now.{" "}
          <Link href="/universities" className="font-medium text-primary-ink underline-offset-4 hover:underline">
            Open the university directory
          </Link>
          .
        </p>
      </section>
    );
  }
  const { rows, summary, allDemo, noneAvailable: nobody, more } = panelContent(data);
  const total = Math.max(data.universityTotal, data.universities.length);
  return (
    <section aria-labelledby="directory-panel-heading" className={FRAME}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 border-b px-4 py-3 sm:px-5">
        <h2 id="directory-panel-heading" className={HEADING}>
          Universities in the directory
        </h2>
        {summary.length > 0 ? <p className="text-sm text-muted-foreground tabular-nums">{summary.join(FACT_SEPARATOR)}</p> : null}
      </div>
      <ul className="divide-y">
        {rows.map((university) => (
          <PanelRow key={university.id} university={university} showDemo={!allDemo} />
        ))}
      </ul>
      {nobody || allDemo ? (
        <div className="space-y-3 border-t px-4 py-3.5 sm:px-5">
          {/* The state that matters most comes first: what you can do while nobody can be contacted yet. */}
          {nobody ? (
            <div className="text-sm">
              <h3 className="font-heading font-semibold">No verified students to talk to yet</h3>
              <p className="mt-1 text-pretty text-muted-foreground">
                You can still ask in public, and students who join can answer. Studying at a university in the directory?
                Verify your university email, then choose whether to appear in student search.
              </p>
              <div className="mt-1 flex flex-col sm:mt-1.5 sm:flex-row sm:flex-wrap sm:gap-x-5">
                <AskQuestionLink className={FOOT_LINK}>
                  Ask a question <ArrowRight className="size-3.5" aria-hidden="true" />
                </AskQuestionLink>
                <VerifyEmailLink className={FOOT_LINK}>
                  Verify your university email <ArrowRight className="size-3.5" aria-hidden="true" />
                </VerifyEmailLink>
              </div>
            </div>
          ) : null}
          {allDemo ? (
            <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
              <FlaskConical className="mt-px size-3.5 shrink-0 text-warning-foreground dark:text-warning" aria-hidden="true" />
              These listings use demo data that hasn&apos;t been checked against official university sources yet.
            </p>
          ) : null}
        </div>
      ) : null}
      <Link
        href="/universities"
        className="flex min-h-11 items-center justify-between gap-2 border-t px-4 text-sm font-medium text-primary-ink transition-colors duration-150 hover:bg-muted/50 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none focus-visible:ring-inset sm:px-5"
      >
        {more ? `Explore all ${pluralize(total, "university", "universities")}` : "Open the university directory"}
        <ArrowRight className="size-4" aria-hidden="true" />
      </Link>
    </section>
  );
}

/** Holds the panel's height while it streams in, so nothing below it jumps. */
export function UniversityPanelSkeleton() {
  return (
    <div className={FRAME} aria-hidden="true">
      <div className="border-b px-4 py-3.5 sm:px-5">
        <Skeleton className="h-5 w-52 max-w-full" />
      </div>
      <div className="divide-y">
        {Array.from({ length: PANEL_SIZE }, (_, index) => (
          <div key={index} className="flex gap-3 px-4 py-3 sm:px-5">
            <Skeleton className="size-10 rounded-lg" />
            <div className="flex-1 space-y-2 pt-0.5">
              <Skeleton className="h-4 w-3/4" />
              <Skeleton className="h-3.5 w-1/2" />
            </div>
          </div>
        ))}
      </div>
      <div className="h-11 border-t" />
    </div>
  );
}

/**
 * The directory as the homepage uses it, loaded once per request (the panel and the verification
 * section both read it). One request for universities (the API's page maximum), one for the
 * question total. `null` when the API is unavailable.
 */
export const loadDirectory = cache(async (): Promise<PanelData | null> => {
  const [universities, questions] = await Promise.all([
    safeServerData(serverApi.GET("/api/v1/universities", { params: { query: { limit: 100, sort: "contributors" } } })),
    safeServerData(serverApi.GET("/api/v1/questions", { params: { query: { limit: 1 } } })),
  ]);
  return universities.data
    ? { universities: universities.data.items, universityTotal: universities.data.total, questionTotal: questions.data?.total ?? 0 }
    : null;
});

/** Streams the panel from the API. */
export async function UniversityPanel() {
  return <UniversityPanelView data={await loadDirectory()} />;
}
