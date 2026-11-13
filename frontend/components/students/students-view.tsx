"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronDown, FlaskConical, Lightbulb, Search, SearchX, Users } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, useTransition, type FormEvent } from "react";

import { MajorPicker, UniversityPicker } from "@/components/catalog/pickers";
import { useInterestGroups } from "@/components/catalog/interest-selector";
import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { ActiveFiltersSummary, FilterSheet, FilterSheetTrigger, useFilterSheet } from "@/components/shared/filter-sheet";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { MemberAccessError, VerifyEmailPrompt } from "@/components/students/member-access-gate";
import { StudentCard, type RecommendationContext } from "@/components/students/student-card";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useMajorById, useUniversityBySlug } from "@/hooks/use-catalog";
import { useMe } from "@/hooks/use-me";
import { useSyncedText } from "@/hooks/use-synced-text";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type {
  AcademicYear,
  MajorRef,
  MembershipRelationship,
  MentorshipPreference,
  StudentCard as StudentCardData,
} from "@/lib/api/types";
import { pluralize } from "@/lib/format";
import { ACADEMIC_YEAR_LABELS, label, RELATIONSHIP_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 12;
const MAX_OFFSET = 500; // people endpoints cap the offset (docs/api.md)
const ANY = "any";

/** The filters most searches need stay visible; the rest open under "More filters". */
const ESSENTIAL_FILTERS = ["university", "major_id", "verified_only"] as const;
const MORE_FILTERS = ["relationship", "academic_year", "interest_id", "mentorship", "available_to_help", "is_transfer"] as const;

/** Every URL key except the tab: search text, filters, sort and page. */
function clearAll(searchParams: URLSearchParams): Record<string, null> {
  return Object.fromEntries([...searchParams.keys()].filter((key) => key !== "tab").map((key) => [key, null]));
}

type Scope = "all" | "active" | "considered";

function useUrlState() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [pending, startTransition] = useTransition();
  function update(changes: Record<string, string | null>, { resetOffset = true } = {}) {
    const params = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries(changes)) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    if (resetOffset) params.delete("offset");
    const query = params.toString();
    startTransition(() => router.replace(query ? `${pathname}?${query}` : pathname, { scroll: !resetOffset }));
  }
  return { searchParams, update, pending };
}

/** `stale`: previous results shown while the next page/filter loads (dimmed, marked busy). */
function ResultGrid({
  items,
  stale = false,
  recommendation,
}: {
  items: StudentCardData[];
  stale?: boolean;
  /** Recommendations: every card says why it was suggested (see `StudentCard`). */
  recommendation?: RecommendationContext;
}) {
  const anyDemo = items.some((card) => card.user.is_demo);
  return (
    <div className="space-y-4">
      {/* Said once for the page; each demo card carries only a quiet caption (as in the university directory). */}
      {anyDemo ? (
        <p className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/8 px-3 py-2 text-sm text-warning-foreground dark:text-warning">
          <FlaskConical className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span>
            Profiles marked <span className="font-medium">Demo account</span> are sample accounts for trying UniBridge
            out, not real students.
          </span>
        </p>
      ) : null}
      <ul
        aria-busy={stale}
        className={cn("grid grid-cols-1 gap-4 transition-opacity md:grid-cols-2 xl:grid-cols-3", stale && "opacity-60")}
      >
        {items.map((card) => (
          <li key={card.user.id}>
            {/* Directly under the page's h1 here (elsewhere a section h2 sits above the cards). */}
            <StudentCard card={card} headingLevel={2} recommendation={recommendation} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function RecommendedTab() {
  const { searchParams, update } = useUrlState();
  const scope = (searchParams.get("scope") as Scope | null) ?? "all";
  const params = { scope: scope === "all" ? undefined : scope, limit: 24 };
  const recommendations = useQuery({
    queryKey: qk.students.recommendations(params),
    queryFn: () => unwrap(api.GET("/api/v1/students/recommendations", { params: { query: params } })),
  });
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="max-w-2xl text-sm text-muted-foreground">
          Ranked by a relevance score from shared majors, courses, interests and academic path. Only members who opted in
          to discovery and accept requests are suggested.
        </p>
        <div className="flex items-center gap-2">
          <label htmlFor="recommendation-scope" className="text-sm text-muted-foreground">
            From
          </label>
          <Select value={scope} onValueChange={(value) => update({ scope: value === "all" ? null : value })}>
            <SelectTrigger id="recommendation-scope" className="h-9 min-w-52">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All universities</SelectItem>
              <SelectItem value="active">My current context</SelectItem>
              <SelectItem value="considered">My universities and saved list</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>
      {recommendations.isLoading ? (
        <CardListSkeleton count={3} />
      ) : recommendations.isError ? (
        <MemberAccessError error={recommendations.error} onRetry={() => void recommendations.refetch()} />
      ) : !recommendations.data || recommendations.data.items.length === 0 ? (
        <EmptyState
          icon={Lightbulb}
          title="No suggestions right now"
          description="Try a wider scope, or add majors, courses and interests to your profile so we can find better matches."
          action={
            <Button variant="outline" onClick={() => update({ tab: "search" })}>
              Search members instead
            </Button>
          }
        />
      ) : (
        <ResultGrid
          items={recommendations.data.items}
          recommendation={{ scope: recommendations.data.scope, universities: recommendations.data.universities }}
        />
      )}
    </div>
  );
}

/**
 * Text inputs keep local state; everything else updates the URL immediately. From 1024px the filters
 * sit under the search box (the essentials, then "More filters"); below that they open in a sheet.
 */
function SearchFilters() {
  const { searchParams, update, pending } = useUrlState();
  // Follows the URL (e.g. "Clear filters") without remounting the rest of the form.
  const [q, setQ] = useSyncedText(searchParams.get("q") ?? "");
  const universitySlug = searchParams.get("university");
  const university = useUniversityBySlug(universitySlug);
  const majorId = searchParams.get("major_id");
  const major = useMajorById(majorId);
  const [pickedMajor, setPickedMajor] = useState<MajorRef | null>(null);
  const interests = useInterestGroups();
  const selectedMajor = pickedMajor?.id === majorId ? pickedMajor : (major.data ?? null);
  const sheet = useFilterSheet();
  const moreInUse = MORE_FILTERS.filter((key) => searchParams.has(key)).length;
  const activeCount = ESSENTIAL_FILTERS.filter((key) => searchParams.has(key)).length + moreInUse;
  // Starts open when one of its filters is in use; collapsed, its label still says how many are.
  const [moreOpen, setMoreOpen] = useState(moreInUse > 0);
  const showMore = moreOpen;
  // In words, for phones and tablets where the fields sit in the sheet.
  const interestId = searchParams.get("interest_id");
  const mentorship = searchParams.get("mentorship");
  const appliedFilters = [
    universitySlug ? (university.data?.short_name || university.data?.name || "a university") : "",
    majorId ? (selectedMajor?.name ?? "a major") : "",
    searchParams.get("verified_only") === "true" ? "verified university email" : "",
    searchParams.get("relationship") ? label(RELATIONSHIP_LABELS, searchParams.get("relationship")!) : "",
    searchParams.get("academic_year") ? label(ACADEMIC_YEAR_LABELS, searchParams.get("academic_year")!) : "",
    interestId ? ((interests.data ?? []).flatMap((group) => group.interests).find((interest) => interest.id === interestId)?.name ?? "an interest") : "",
    mentorship === "offering" ? "offers mentorship" : mentorship === "seeking" ? "looking for a mentor" : "",
    searchParams.get("available_to_help") === "true" ? "available to help" : "",
    searchParams.get("is_transfer") === "true" ? "transfer experience" : "",
  ].filter(Boolean);

  function submit(event: FormEvent) {
    event.preventDefault();
    update({ q: q.trim() || null });
  }

  function select(key: string, value: string) {
    update({ [key]: value === ANY ? null : value });
  }

  const checkbox = (prefix: string, key: string, text: string) => (
    <Field key={key} orientation="horizontal">
      <Checkbox
        id={`${prefix}students-${key}`}
        checked={searchParams.get(key) === "true"}
        onCheckedChange={(checked) => update({ [key]: checked === true ? "true" : null })}
      />
      <FieldLabel htmlFor={`${prefix}students-${key}`} className="font-normal">
        {text}
      </FieldLabel>
    </Field>
  );

  // Rendered once at a time (inline or in the sheet); `prefix` keeps sheet ids distinct during the swap.
  const fields = (prefix: string) => (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field>
          <FieldLabel htmlFor={`${prefix}students-university`}>University</FieldLabel>
          <UniversityPicker
            id={`${prefix}students-university`}
            placeholder="Any university"
            value={universitySlug && university.data ? university.data : null}
            onChange={(value) => update({ university: value?.slug ?? null })}
          />
        </Field>
        <Field>
          <FieldLabel htmlFor={`${prefix}students-major`}>Major</FieldLabel>
          <MajorPicker
            id={`${prefix}students-major`}
            placeholder="Any major"
            value={selectedMajor}
            onChange={(value) => {
              setPickedMajor(value);
              update({ major_id: value?.id ?? null });
            }}
          />
        </Field>
        <Field>
          <FieldLabel htmlFor={`${prefix}students-sort`}>Sort by</FieldLabel>
          <Select value={searchParams.get("sort") ?? "relevance"} onValueChange={(value) => update({ sort: value === "relevance" ? null : value })}>
            <SelectTrigger id={`${prefix}students-sort`} className="h-9 w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="relevance">Most relevant</SelectItem>
              <SelectItem value="recent">Recently joined</SelectItem>
            </SelectContent>
          </Select>
        </Field>
        <div className="flex flex-col justify-end lg:pb-2">{checkbox(prefix, "verified_only", "Verified university email only")}</div>
      </div>
      <div>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="-ml-2"
          aria-expanded={showMore}
          aria-controls={`${prefix}students-more`}
          onClick={() => setMoreOpen(!showMore)}
        >
          <ChevronDown className={cn("transition-transform", showMore && "rotate-180")} aria-hidden="true" />
          More filters
          {moreInUse > 0 ? <span className="text-muted-foreground">({moreInUse} in use)</span> : null}
        </Button>
        {showMore ? (
          <div id={`${prefix}students-more`} className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field>
              <FieldLabel htmlFor={`${prefix}students-relationship`}>Relationship</FieldLabel>
              <Select value={searchParams.get("relationship") ?? ANY} onValueChange={(value) => select("relationship", value)}>
                <SelectTrigger id={`${prefix}students-relationship`} className="h-9 w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ANY}>Anyone</SelectItem>
                  {Object.entries(RELATIONSHIP_LABELS).map(([value, text]) => (
                    <SelectItem key={value} value={value}>
                      {text}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field>
              <FieldLabel htmlFor={`${prefix}students-year`}>Academic year</FieldLabel>
              <Select value={searchParams.get("academic_year") ?? ANY} onValueChange={(value) => select("academic_year", value)}>
                <SelectTrigger id={`${prefix}students-year`} className="h-9 w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ANY}>Any year</SelectItem>
                  {Object.entries(ACADEMIC_YEAR_LABELS).map(([value, text]) => (
                    <SelectItem key={value} value={value}>
                      {text}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field>
              <FieldLabel htmlFor={`${prefix}students-interest`}>Interest</FieldLabel>
              <Select value={searchParams.get("interest_id") ?? ANY} onValueChange={(value) => select("interest_id", value)}>
                <SelectTrigger id={`${prefix}students-interest`} className="h-9 w-full" disabled={interests.isLoading}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ANY}>Any interest</SelectItem>
                  {(interests.data ?? []).flatMap((group) =>
                    group.interests.map((interest) => (
                      <SelectItem key={interest.id} value={interest.id}>
                        {interest.name}
                      </SelectItem>
                    )),
                  )}
                </SelectContent>
              </Select>
            </Field>
            <Field>
              <FieldLabel htmlFor={`${prefix}students-mentorship`}>Mentorship</FieldLabel>
              <Select value={searchParams.get("mentorship") ?? ANY} onValueChange={(value) => select("mentorship", value)}>
                <SelectTrigger id={`${prefix}students-mentorship`} className="h-9 w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ANY}>Any</SelectItem>
                  <SelectItem value="offering">Offers mentorship</SelectItem>
                  <SelectItem value="seeking">Looking for a mentor</SelectItem>
                </SelectContent>
              </Select>
            </Field>
            <div className="flex flex-col gap-2.5 sm:col-span-2 sm:flex-row sm:gap-6">
              {checkbox(prefix, "available_to_help", "Available to help now")}
              {checkbox(prefix, "is_transfer", "Has transfer experience")}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );

  return (
    <>
      {/* Spacing only from 1024px: below that the filter fields are in the sheet, not under the row. */}
      <form onSubmit={submit} role="search" className="rounded-xl border bg-card p-4 shadow-xs sm:p-5 lg:space-y-4">
        <div className="flex flex-col gap-2 sm:flex-row">
          <label htmlFor="students-q" className="sr-only">
            Search members
          </label>
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input
              id="students-q"
              value={q}
              maxLength={100}
              onChange={(event) => setQ(event.target.value)}
              placeholder="Name, headline, clubs or projects"
              className="h-10 pl-9"
            />
          </div>
          <div className="flex gap-2">
            <FilterSheetTrigger activeCount={activeCount} onOpen={() => sheet.setOpen(true)} className="flex-1 sm:flex-none" />
            <Button type="submit" size="lg" disabled={pending} className="flex-1 sm:flex-none">
              {pending ? <Spinner /> : null} Search
            </Button>
          </div>
        </div>
        <ActiveFiltersSummary items={appliedFilters} />
        {sheet.open ? null : <div className="hidden lg:block">{fields("")}</div>}
      </form>
      <FilterSheet open={sheet.open} onOpenChange={sheet.setOpen} activeCount={activeCount} onClear={() => update(clearAll(searchParams))}>
        {fields("sheet-")}
      </FilterSheet>
    </>
  );
}

function SearchResults() {
  const { searchParams, update } = useUrlState();
  const universitySlug = searchParams.get("university");
  const university = useUniversityBySlug(universitySlug);
  const offset = Math.min(Math.max(Number.parseInt(searchParams.get("offset") ?? "0", 10) || 0, 0), MAX_OFFSET);
  const interestId = searchParams.get("interest_id");
  const params = {
    q: searchParams.get("q") || undefined,
    university_id: university.data?.id,
    major_id: searchParams.get("major_id") || undefined,
    relationship: searchParams.get("relationship") ? [searchParams.get("relationship") as MembershipRelationship] : undefined,
    academic_year: (searchParams.get("academic_year") as AcademicYear | null) ?? undefined,
    interest_ids: interestId ? [interestId] : undefined,
    mentorship: (searchParams.get("mentorship") as MentorshipPreference | null) ?? undefined,
    verified_only: searchParams.get("verified_only") === "true" || undefined,
    available_to_help: searchParams.get("available_to_help") === "true" || undefined,
    is_transfer: searchParams.get("is_transfer") === "true" || undefined,
    sort: searchParams.get("sort") === "recent" ? ("recent" as const) : undefined,
    limit: PAGE_SIZE,
    offset,
  };
  const waitingForUniversity = Boolean(universitySlug) && university.isLoading;
  const results = useQuery({
    queryKey: qk.students.search(params),
    queryFn: () => unwrap(api.GET("/api/v1/students/search", { params: { query: params } })),
    enabled: !waitingForUniversity && !university.isError,
    placeholderData: (previous) => previous,
  });
  const filtered = [...searchParams.keys()].some((key) => !["tab", "offset", "sort"].includes(key));

  if (university.isError) {
    return (
      <EmptyState
        icon={SearchX}
        title="We couldn't find that university"
        action={
          <Button variant="outline" onClick={() => update({ university: null })}>
            Remove university filter
          </Button>
        }
      />
    );
  }
  if (waitingForUniversity || results.isLoading) return <CardListSkeleton count={3} />;
  if (results.isError) return <MemberAccessError error={results.error} onRetry={() => void results.refetch()} />;
  if (!results.data || results.data.items.length === 0) {
    return (
      <EmptyState
        icon={filtered ? SearchX : Users}
        title={filtered ? "No members match these filters" : "No members to show yet"}
        description={
          filtered
            ? "Try removing a filter. Members only appear if they opted in to discovery."
            : "Members appear here once they opt in to discovery."
        }
        action={
          filtered ? (
            <Button variant="outline" onClick={() => update(clearAll(searchParams))}>
              Clear filters
            </Button>
          ) : null
        }
      />
    );
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {pluralize(results.data.total, "member")}
        </p>
        {filtered ? (
          <Button variant="link" size="sm" className="h-auto px-0 text-primary-ink" onClick={() => update(clearAll(searchParams))}>
            Clear filters
          </Button>
        ) : null}
      </div>
      <ResultGrid items={results.data.items} stale={results.isPlaceholderData} />
      <Pagination
        total={results.data.total}
        limit={results.data.limit}
        offset={results.data.offset}
        maxOffset={MAX_OFFSET}
        onChange={(next) => update({ offset: next ? String(next) : null }, { resetOffset: false })}
      />
    </div>
  );
}

function SearchTab() {
  return (
    <div className="space-y-6">
      <SearchFilters />
      <SearchResults />
    </div>
  );
}

export function StudentsView() {
  const { data: me } = useMe();
  const { searchParams, update } = useUrlState();
  const tab = searchParams.get("tab") === "search" ? "search" : "recommended";
  return (
    <Container className="py-8 sm:py-10">
      <PageHeader
        title="Students"
        description="Find people by university, major, courses and interests. Badges say exactly what was verified."
      />
      {me && !me.email_verified ? (
        <VerifyEmailPrompt />
      ) : (
        <Tabs value={tab} onValueChange={(value) => update({ tab: value === "search" ? "search" : null })}>
          <TabsList>
            <TabsTrigger value="recommended">
              <Lightbulb /> Recommended
            </TabsTrigger>
            <TabsTrigger value="search">
              <Search /> Search
            </TabsTrigger>
          </TabsList>
          <TabsContent value="recommended" className="pt-4">
            <RecommendedTab />
          </TabsContent>
          <TabsContent value="search" className="pt-4">
            <SearchTab />
          </TabsContent>
        </Tabs>
      )}
    </Container>
  );
}
