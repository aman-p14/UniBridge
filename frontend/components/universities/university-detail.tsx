"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BadgeCheck,
  Bookmark,
  BookmarkCheck,
  BookOpen,
  ExternalLink,
  Mail,
  MapPin,
  MessageSquarePlus,
  Search,
  Users,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Container } from "@/components/layout/container";
import { UniversityQuestions } from "@/components/questions/university-questions";
import { SourceLabel } from "@/components/shared/badges";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState, ErrorState, LineSkeleton } from "@/components/shared/states";
import { MemberAccessError, VerifyEmailPrompt } from "@/components/students/member-access-gate";
import { StudentCard } from "@/components/students/student-card";
import { FACT_SEPARATOR, formatLocation, MONOGRAM_TILE, UniversityMonogram, universityFacts } from "@/components/universities/university-card";
import { UniversityPrograms } from "@/components/universities/university-programs";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useDebouncedValue } from "@/hooks/use-debounce";
import { useMeAfterHydration } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { UniversityDetail } from "@/lib/api/types";
import { formatDate, pluralize } from "@/lib/format";
import { institutionType } from "@/lib/institutions";
import { toastError } from "@/lib/forms";
import { DATA_SOURCE_LABELS, label, RELATIONSHIP_LABELS, VERIFICATION_STATUS_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

// A short first look; "Show all" lists the rest (up to the API's page maximum, then pages).
const COURSES_PAGE_SIZE = 5;
const COURSES_ALL = 100;

/** What the verified-student count includes (backend `verified_contributor_count_stmt`). */
// A verified email shows only that someone could receive mail at the domain: the relationship is
// what they say it is, so the note never implies enrollment or graduation was confirmed.
const VERIFIED_COUNT_NOTE =
  "Counted: email-verified members who list themselves here as a current student or alum, chose to appear in student search, and accept connection requests. Email verification shows only that they control a mailbox at one of this school's email domains. It doesn't confirm enrollment or graduation.";

/**
 * Where majors and course listings came from: the university record's source label. Nothing is
 * called the university's own catalog, because nothing is imported from one (seeded majors and
 * courses share the university's source; courses otherwise come from members).
 */
function catalogSource(university: UniversityDetail): string {
  return `${label(DATA_SOURCE_LABELS, university.data_source)}.`;
}

function hostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/** The signed-in viewer's copy of the detail (is_saved, my_membership). Never server-rendered. */
function usePersonalDetail(slug: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.universities.detail(slug),
    queryFn: () => unwrap(api.GET("/api/v1/universities/{slug}", { params: { path: { slug } } })),
    enabled,
  });
}

function SaveUniversityButton({ university }: { university: UniversityDetail }) {
  const { data: me, isLoading } = useMeAfterHydration();
  const queryClient = useQueryClient();
  const key = qk.universities.detail(university.slug);
  const personal = usePersonalDetail(university.slug, Boolean(me));
  const saved = personal.data?.is_saved ?? false;
  const toggle = useMutation({
    mutationFn: (next: boolean) => {
      const options = { params: { path: { university_id: university.id } } };
      return next
        ? unwrap(api.POST("/api/v1/universities/{university_id}/save", options))
        : unwrap(api.DELETE("/api/v1/universities/{university_id}/save", options));
    },
    onMutate: async (next) => {
      await queryClient.cancelQueries({ queryKey: key });
      const previous = queryClient.getQueryData<UniversityDetail>(key);
      queryClient.setQueryData<UniversityDetail>(key, (old) => (old ? { ...old, is_saved: next } : old));
      return { previous };
    },
    onError: (error, _next, context) => {
      queryClient.setQueryData(key, context?.previous);
      toastError(error, "We couldn't update your saved universities.");
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: key });
      void queryClient.invalidateQueries({ queryKey: qk.saved.universities });
    },
  });

  if (isLoading) return <Button variant="outline" disabled><Bookmark /> Save</Button>;
  if (!me) {
    return (
      <Button variant="outline" asChild>
        <Link href={`/login?next=${encodeURIComponent(`/universities/${university.slug}`)}`}>
          <Bookmark /> Save
        </Link>
      </Button>
    );
  }
  return (
    <Button
      variant={saved ? "secondary" : "outline"}
      aria-pressed={saved}
      disabled={personal.isLoading || toggle.isPending}
      onClick={() => toggle.mutate(!saved)}
    >
      {personal.isLoading ? <Spinner /> : saved ? <BookmarkCheck /> : <Bookmark />}
      {saved ? "Saved" : "Save"}
    </Button>
  );
}

function MyAffiliation({ university }: { university: UniversityDetail }) {
  const { data: me } = useMeAfterHydration();
  const personal = usePersonalDetail(university.slug, Boolean(me));
  if (!me || personal.isLoading) return null;
  const membership = personal.data?.my_membership;
  if (!membership) {
    return (
      <Card size="sm">
        <CardContent className="flex flex-col gap-3 text-sm sm:flex-row sm:items-center sm:justify-between">
          <p className="text-muted-foreground">Studying here, applying, or an alum? Add it to your profile.</p>
          <Button size="sm" variant="outline" asChild>
            <Link href="/settings/affiliations">Add affiliation</Link>
          </Button>
        </CardContent>
      </Card>
    );
  }
  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-3 text-sm sm:flex-row sm:items-center sm:justify-between">
        <p>
          You’re listed here as <span className="font-medium">{label(RELATIONSHIP_LABELS, membership.relationship)}</span>
          {" · "}
          <span className="text-muted-foreground">{label(VERIFICATION_STATUS_LABELS, membership.verification_status)}</span>
        </p>
        <Button size="sm" variant="outline" asChild>
          <Link href="/settings/affiliations">Manage</Link>
        </Button>
      </CardContent>
    </Card>
  );
}

function UniversityStudents({ university }: { university: UniversityDetail }) {
  const { data: me, isLoading: meLoading } = useMeAfterHydration();
  const canBrowse = Boolean(me?.email_verified);
  const params = { limit: 3, verified_only: true };
  const students = useQuery({
    queryKey: qk.universities.students(university.id, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/universities/{university_id}/students", {
          params: { path: { university_id: university.id }, query: params },
        }),
      ),
    enabled: canBrowse,
  });
  const allMembersHref = `/students?tab=search&university=${encodeURIComponent(university.slug)}`;

  let body;
  if (meLoading) body = <LineSkeleton lines={3} />;
  else if (!me) {
    // Don't promise students behind the sign-in when nobody here has verified yet.
    const nobodyYet = university.counts.verified_contributors === 0;
    body = (
      <EmptyState
        icon={nobodyYet ? BadgeCheck : Users}
        title={nobodyYet ? "No email-verified members here yet" : "Sign in to find students here"}
        description={
          nobodyYet
            ? "Members appear here once they verify a school email and choose to be found. Questions on this page are public, and a free account lets you ask one."
            : "Members choose whether they appear in search. Create a free account to see who's open to questions."
        }
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Button asChild>
              <Link href={`/register?next=${encodeURIComponent(`/universities/${university.slug}`)}`}>Get started</Link>
            </Button>
            <Button variant="outline" asChild>
              <Link href={`/login?next=${encodeURIComponent(`/universities/${university.slug}`)}`}>Sign in</Link>
            </Button>
          </div>
        }
      />
    );
  } else if (!canBrowse) {
    body = <VerifyEmailPrompt />;
  } else if (students.isLoading) body = <CardListSkeleton count={2} />;
  else if (students.isError) body = <MemberAccessError error={students.error} onRetry={() => void students.refetch()} />;
  else if (!students.data || students.data.items.length === 0) {
    body = (
      <EmptyState
        icon={BadgeCheck}
        title="No email-verified members here yet"
        description="Email-verified members appear here once they opt in to discovery. You can still browse self-reported members."
        action={
          <Button variant="outline" asChild>
            <Link href={allMembersHref}>Browse all members</Link>
          </Button>
        }
      />
    );
  } else {
    body = (
      <div className="space-y-4">
        <ul className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {students.data.items.map((card) => (
            <li key={card.user.id}>
              <StudentCard card={card} />
            </li>
          ))}
        </ul>
        <Button variant="outline" asChild>
          <Link href={`${allMembersHref}&verified_only=true`}>
            See all {pluralize(students.data.total, "email-verified member")} <ArrowRight />
          </Link>
        </Button>
      </div>
    );
  }
  return (
    <section aria-labelledby="students-heading" className="space-y-4">
      <div>
        <h2 id="students-heading" className="scroll-mt-24 text-xl font-semibold">Students you can contact</h2>
        <p className="text-sm text-muted-foreground">
          Email-verified members who opted in to discovery. Verification shows mailbox control only; badges show exactly what was checked.
        </p>
      </div>
      {body}
    </section>
  );
}

function UniversityCourses({ university }: { university: UniversityDetail }) {
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [showAll, setShowAll] = useState(false);
  const term = useDebouncedValue(q.trim(), 250);
  const params = { q: term || undefined, limit: showAll ? COURSES_ALL : COURSES_PAGE_SIZE, offset };
  const courses = useQuery({
    queryKey: qk.universities.courses(university.id, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/universities/{university_id}/courses", {
          params: { path: { university_id: university.id }, query: params },
        }),
      ),
    placeholderData: (previous) => previous,
  });
  return (
    <section aria-labelledby="courses-heading" className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 id="courses-heading" className="text-xl font-semibold">Courses</h2>
          <p className="text-sm text-muted-foreground">{university.data_source === "official" ? "" : `${catalogSource(university)} `}Members add the courses they took.</p>
        </div>
        <div className="relative sm:w-72">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            aria-label="Search courses"
            value={q}
            maxLength={100}
            onChange={(event) => {
              setQ(event.target.value);
              setOffset(0);
            }}
            placeholder="Code or title"
            className="pl-9"
          />
        </div>
      </div>
      {courses.isLoading ? (
        <LineSkeleton lines={5} />
      ) : courses.isError ? (
        <ErrorState error={courses.error} onRetry={() => void courses.refetch()} />
      ) : !courses.data || courses.data.items.length === 0 ? (
        <EmptyState
          icon={BookOpen}
          title={term ? "No courses match" : "No courses listed yet"}
          description={term ? "Try a course code like “CS 3345” or part of the title." : "Courses appear here once they're listed."}
        />
      ) : (
        <>
          <ul className="divide-y rounded-xl border bg-card">
            {courses.data.items.map(({ course, student_count }) => (
              <li key={course.id} className="flex flex-col gap-1 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="font-medium">{course.code}</p>
                  <p className="text-sm text-muted-foreground">{course.title}</p>
                </div>
                <div className="flex shrink-0 flex-wrap gap-2">
                  {course.pending_review ? <Badge variant="warning">Pending review</Badge> : null}
                  {student_count ? <Badge variant="muted">{pluralize(student_count, "member")} took this</Badge> : null}
                </div>
              </li>
            ))}
          </ul>
          {/* Compact by default; the full list on request. Pages only past the API's 100-item maximum. */}
          {showAll ? (
            <Pagination total={courses.data.total} limit={courses.data.limit} offset={courses.data.offset} onChange={setOffset} />
          ) : null}
          {courses.data.total > COURSES_PAGE_SIZE ? (
            <Button
              variant="outline"
              onClick={() => {
                setShowAll(!showAll);
                setOffset(0);
              }}
            >
              {showAll ? "Show fewer courses" : `Show all ${courses.data.total} courses`}
            </Button>
          ) : null}
        </>
      )}
    </section>
  );
}

/**
 * One line of what's here, under the name, so phones get the summary first (it used to sit in a
 * sidebar card that fell to the end of the page). Zero counts are left out; verified students are
 * stated either way, since "none yet" is useful to know.
 */
function UniversitySummary({ university }: { university: UniversityDetail }) {
  const facts = universityFacts({
    majors: university.majors.length,
    courses: university.counts.courses,
    questions: university.counts.questions,
  });
  const verified = university.counts.verified_contributors;
  const { data: me } = useMeAfterHydration();
  // Verified members go straight to the full list; everyone else to this page's students section,
  // which shows them or explains what's needed to see them.
  const studentsHref = me?.email_verified
    ? `/students?tab=search&university=${encodeURIComponent(university.slug)}&verified_only=true`
    : "#students-heading";
  return (
    <div className="space-y-1">
      <p className="text-sm">
        {facts.length > 0 ? <span className="tabular-nums">{facts.join(FACT_SEPARATOR)}</span> : null}
        {university.counts.questions === 0 ? (
          <span className="text-muted-foreground">{facts.length > 0 ? FACT_SEPARATOR : null}No questions yet</span>
        ) : null}
        {FACT_SEPARATOR}
        {verified > 0 ? (
          <Link href={studentsHref} className="font-medium text-success underline-offset-4 hover:underline">
            <BadgeCheck className="mr-1 inline size-4 align-[-3px]" aria-hidden="true" />
            {pluralize(verified, "email-verified member")}
          </Link>
        ) : (
          <span className="text-muted-foreground">No email-verified members yet</span>
        )}
      </p>
      <p className="text-xs text-pretty text-muted-foreground">{VERIFIED_COUNT_NOTE}</p>
    </div>
  );
}

const DESIGNATION_LABELS: Record<string, string> = {
  hbcu: "Historically Black College or University",
  tribal: "Tribal college or university",
};

/**
 * D5: the official facts behind an imported record, each with where it comes from. A system or
 * organization is named as what it is (the institution reports with it), never as the campus.
 */
function InstitutionFacts({ university }: { university: UniversityDetail }) {
  const type = institutionType(university.institution_level, university.control);
  const source = university.source;
  if (!type && !source) return null;
  const closed = university.operating_status !== "open";
  return (
    <Card>
      <CardHeader>
        <CardTitle as="h3">Institution facts</CardTitle>
        {source ? <CardDescription>From the U.S. Department of Education&apos;s IPEDS data.</CardDescription> : null}
      </CardHeader>
      <CardContent>
        <dl className="space-y-3 text-sm">
          {type ? (
            <div>
              <dt className="text-muted-foreground">Type</dt>
              <dd>{type}</dd>
            </div>
          ) : null}
          {closed ? (
            <div>
              <dt className="text-muted-foreground">Status</dt>
              <dd>
                {university.operating_status === "merged" ? "Merged" : "Closed"}
                {university.closed_on ? ` (${formatDate(university.closed_on, { dateStyle: "medium", timeZone: "UTC" })})` : null}
              </dd>
            </div>
          ) : null}
          {university.aliases.length > 0 ? (
            <div>
              <dt className="text-muted-foreground">Also known as</dt>
              <dd>{university.aliases.join(", ")}</dd>
            </div>
          ) : null}
          {university.designations.length > 0 ? (
            <div>
              <dt className="text-muted-foreground">Designation</dt>
              <dd>{university.designations.map((d) => DESIGNATION_LABELS[d] ?? d).join("; ")}</dd>
            </div>
          ) : null}
          {university.group ? (
            <div>
              <dt className="text-muted-foreground">{university.group.kind === "system" ? "System" : university.group.kind === "district" ? "District" : "Reports with"}</dt>
              <dd>
                {university.group.name}
                <p className="mt-1 text-xs text-muted-foreground">
                  Everything on this page is about {university.short_name || university.name} only, not the whole{" "}
                  {university.group.kind}.
                </p>
              </dd>
            </div>
          ) : null}
          {source ? (
            <div>
              <dt className="text-muted-foreground">Source</dt>
              <dd>
                {source.provider}
                {source.release ? `, ${source.release}` : null} · ID {source.unitid}
                <p className="mt-1 text-xs text-muted-foreground">
                  {source.validated_at
                    ? `Release reviewed by UniBridge staff on ${formatDate(source.validated_at, { dateStyle: "medium", timeZone: "UTC" })}: a sample of its institutions was checked against federal sources.`
                    : "This release hasn't been reviewed by UniBridge staff yet."}
                </p>
                <a
                  href={source.profile_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mt-1 inline-flex items-center gap-1 text-primary-ink hover:underline"
                >
                  <ExternalLink className="size-3.5" aria-hidden="true" /> College Navigator profile
                </a>
              </dd>
            </div>
          ) : null}
        </dl>
      </CardContent>
    </Card>
  );
}

export function UniversityDetailView({ university }: { university: UniversityDetail }) {
  const location = formatLocation(university);
  return (
    <>
      <section className="border-b bg-card">
        <Container className="py-3">
          <nav aria-label="Breadcrumb" className="text-sm text-muted-foreground">
            <Link href="/universities" className="hover:text-foreground hover:underline">Universities</Link>
            <span aria-hidden="true"> / </span>
            <span className="text-foreground">{university.short_name || university.name}</span>
          </nav>
        </Container>
        {/* No banner or drawn campus: a generic scene above a real institution's name would be decoration
            posing as a picture of it. The monogram tile sits beside the name instead. */}
        <Container className="space-y-6 pt-4 pb-8 sm:pt-6 sm:pb-10">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div className="flex min-w-0 items-start gap-4 sm:gap-5">
              <span className={cn(MONOGRAM_TILE, "size-14 rounded-xl text-lg sm:size-20 sm:text-xl")} aria-hidden="true">
                <UniversityMonogram university={university} iconClassName="size-7 sm:size-8" />
              </span>
              <div className="min-w-0 space-y-2">
                <h1 className="text-3xl font-bold tracking-tight text-balance sm:text-4xl">{university.name}</h1>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
                  {location ? (
                    <span className="flex items-center gap-1">
                      <MapPin className="size-4" aria-hidden="true" /> {location}
                    </span>
                  ) : null}
                  {university.website_url ? (
                    <a
                      href={university.website_url}
                      target="_blank"
                      rel="nofollow noopener noreferrer"
                      className="flex items-center gap-1 hover:text-foreground hover:underline"
                    >
                      <ExternalLink className="size-4" aria-hidden="true" /> {hostname(university.website_url)}
                    </a>
                  ) : null}
                </div>
                <UniversitySummary university={university} />
                <SourceLabel source={university.data_source} sourceUrl={university.source_url} />
              </div>
            </div>
            {/* Asking is what a visitor comes here to do; saving is secondary. */}
            <div className="flex shrink-0 flex-wrap gap-2">
              <Button asChild>
                <Link href={`/questions/ask?university=${encodeURIComponent(university.slug)}`}>
                  {/* The space sits outside the hidden span, or the accessible name runs the words together. */}
                  <MessageSquarePlus /> Ask a question{" "}
                  <span className="sr-only">about {university.short_name || university.name}</span>
                </Link>
              </Button>
              <SaveUniversityButton university={university} />
            </div>
          </div>
          <MyAffiliation university={university} />
        </Container>
      </section>
      <Container className="grid grid-cols-1 gap-10 py-10 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-12">
          {university.operating_status !== "open" ? (
            <Alert>
              <AlertTitle>{university.operating_status === "merged" ? "This institution has merged" : "This institution has closed"}</AlertTitle>
              <AlertDescription>
                According to the latest official data. Existing questions and affiliations stay here as history.
              </AlertDescription>
            </Alert>
          ) : null}
          {university.overview ? (
            <section aria-labelledby="overview-heading" className="space-y-3">
              <h2 id="overview-heading" className="text-xl font-semibold">Overview</h2>
              <p className="max-w-prose text-pretty text-muted-foreground">{university.overview}</p>
            </section>
          ) : null}
          <UniversityPrograms university={university} />
          <UniversityQuestions university={university} />
          <UniversityStudents university={university} />
          <UniversityCourses university={university} />
        </div>
        <aside className="space-y-6">
          <InstitutionFacts university={university} />
          <Card>
            <CardHeader>
              <CardTitle as="h3">Majors</CardTitle>
              <CardDescription>
                {university.data_source === "official"
                  ? "Matched from the official programs (associate's and bachelor's degrees with awards reported). Used by the major filter."
                  : catalogSource(university)}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {university.majors.length > 0 ? (
                <ul className="flex flex-wrap gap-1.5">
                  {university.majors.map((major) => (
                    <li key={major.id}>
                      <Badge variant="secondary">{major.name}</Badge>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">No majors listed yet.</p>
              )}
            </CardContent>
          </Card>
          {university.accepted_email_domains.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle as="h3" className="flex items-center gap-2">
                  <Mail className="size-4" aria-hidden="true" /> Email verification
                </CardTitle>
                <CardDescription>
                  Members with an address at {university.accepted_email_domains.length === 1 ? "this domain" : "these domains"} can
                  verify it. That shows they receive email there, not that they&apos;re enrolled. We keep only the domain,
                  never the address.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <ul className="flex flex-wrap gap-1.5">
                  {university.accepted_email_domains.map((domain) => (
                    <li key={domain}>
                      <Badge variant="outline">{domain}</Badge>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}
        </aside>
      </Container>
    </>
  );
}

