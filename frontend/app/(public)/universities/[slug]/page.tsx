import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { ErrorState, GridSkeleton } from "@/components/shared/states";
import { Skeleton } from "@/components/ui/skeleton";
import { UniversityDetailView } from "@/components/universities/university-detail";
import { isServerSideOutage, SERVER_UNREACHABLE_MESSAGE } from "@/lib/api/errors";
import { safeServerData, serverApi } from "@/lib/api/server";

function fetchUniversity(slug: string) {
  return safeServerData(serverApi.GET("/api/v1/universities/{slug}", { params: { path: { slug } } }));
}

export async function generateMetadata({ params }: PageProps<"/universities/[slug]">): Promise<Metadata> {
  const { slug } = await params;
  const { data, status } = await fetchUniversity(slug);
  if (status === 404 || status === 422) return { title: "University not found" };
  if (!data) return { title: "University" };
  return {
    title: data.name,
    description: data.overview ?? `Explore ${data.name} and find students who can answer your questions.`,
  };
}

/** Public facts are server-rendered without cookies; personal state loads client-side. */
async function UniversityContent({ slug }: { slug: string }) {
  const { data, status } = await fetchUniversity(slug);
  // 422 = a slug the API can't accept (e.g. too long): treat like any unknown university.
  if (status === 404 || status === 422) notFound();
  if (!data) {
    return (
      <Container className="py-16">
        <ErrorState
          title="This university didn't load"
          description={isServerSideOutage(status) ? SERVER_UNREACHABLE_MESSAGE : undefined}
        />
      </Container>
    );
  }
  return <UniversityDetailView university={data} />;
}

function DetailSkeleton() {
  return (
    <Container className="space-y-8 py-14" aria-busy="true">
      <Skeleton className="h-10 w-2/3" />
      <Skeleton className="h-4 w-1/3" />
      <GridSkeleton count={3} />
    </Container>
  );
}

export default function UniversityPage({ params }: PageProps<"/universities/[slug]">) {
  return (
    <Suspense fallback={<DetailSkeleton />}>
      {params.then(({ slug }) => (
        <UniversityContent slug={slug} />
      ))}
    </Suspense>
  );
}
