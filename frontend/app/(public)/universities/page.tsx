import type { Metadata } from "next";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { GridSkeleton } from "@/components/shared/states";
import { Skeleton } from "@/components/ui/skeleton";
import { UniversityFilters, UniversityResults } from "@/components/universities/university-directory";
import { safeServerData, serverApi } from "@/lib/api/server";
import { isInstitutionControl, isInstitutionLevel } from "@/lib/institutions";

export const metadata: Metadata = {
  title: "Explore universities",
  description: "Search universities and find students who can tell you what it's really like.",
};

type SearchParams = Record<string, string | string[] | undefined>;

// Defined here, not in the client module: a server component importing a value from a
// "use client" file receives a client reference, not the value.
const DIRECTORY_PAGE_SIZE = 12;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SORTS = new Set(["relevance", "name", "contributors"]);

function first(value: string | string[] | undefined): string | undefined {
  const raw = Array.isArray(value) ? value[0] : value;
  return raw?.trim() ? raw.trim() : undefined;
}

/** Parse the URL into API query params, dropping values the API would reject. */
function directoryQuery(params: SearchParams) {
  const offset = Number.parseInt(first(params.offset) ?? "0", 10);
  const sort = first(params.sort);
  const majorId = first(params.major_id);
  const level = first(params.level);
  const control = first(params.control);
  return {
    q: first(params.q)?.slice(0, 100),
    state: first(params.state)?.slice(0, 100),
    level: isInstitutionLevel(level) ? level : undefined,
    control: isInstitutionControl(control) ? control : undefined,
    major_id: majorId && UUID.test(majorId) ? majorId : undefined,
    has_contributors: first(params.has_contributors) === "true" || undefined,
    sort: sort && SORTS.has(sort) ? (sort as "relevance" | "name" | "contributors") : undefined,
    limit: DIRECTORY_PAGE_SIZE,
    offset: Number.isFinite(offset) && offset > 0 ? offset : 0,
  };
}

/** Server-rendered results (never personalized: SSR calls don't forward cookies). */
async function Results({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const query = directoryQuery(await searchParams);
  const { data, status } = await safeServerData(serverApi.GET("/api/v1/universities", { params: { query } }));
  return <UniversityResults page={data} status={status} />;
}

export default function UniversitiesPage({ searchParams }: PageProps<"/universities">) {
  return (
    <Container className="py-10 sm:py-14">
      <PageHeader
        eyebrow="University directory"
        title="Explore universities"
        description="Facts are labelled with their source. Student experiences come from members, never from the university."
      />
      <div className="space-y-8">
        <Suspense fallback={<Skeleton className="h-36 w-full rounded-xl" />}>
          <UniversityFilters />
        </Suspense>
        <Suspense fallback={<GridSkeleton count={6} />}>
          <Results searchParams={searchParams} />
        </Suspense>
      </div>
    </Container>
  );
}
