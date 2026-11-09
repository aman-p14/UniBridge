import { ArrowRight, BadgeCheck, Lock, MessageCircle } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { AppPreview } from "@/components/marketing/app-preview";
import { MeetStudentsLink } from "@/components/marketing/meet-students-link";
import { UniversitySearch } from "@/components/universities/university-search";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { safeServerData, serverApi } from "@/lib/api/server";

const TRUST_POINTS = [
  { icon: BadgeCheck, text: "University email verification" },
  { icon: Lock, text: "Private by default" },
  { icon: MessageCircle, text: "Messages only after you connect" },
];

/**
 * Social proof from live directory data only: nothing is shown that the database doesn't say,
 * zero counts are left out, and nothing renders if the API is unavailable.
 */
async function SocialProof() {
  const [universities, questions] = await Promise.all([
    safeServerData(serverApi.GET("/api/v1/universities", { params: { query: { limit: 100 } } })),
    safeServerData(serverApi.GET("/api/v1/questions", { params: { query: { limit: 1 } } })),
  ]);
  const verified = (universities.data?.items ?? []).reduce((sum, u) => sum + (u.verified_contributor_count ?? 0), 0);
  const facts = [
    { count: universities.data?.total ?? 0, label: (n: number) => (n === 1 ? "university" : "universities") },
    { count: verified, label: (n: number) => (n === 1 ? "verified student ready to help" : "verified students ready to help") },
    { count: questions.data?.total ?? 0, label: (n: number) => (n === 1 ? "question asked" : "questions asked") },
  ].filter((fact) => fact.count > 0);
  if (facts.length === 0) return null;
  return (
    <ul aria-label="In the directory now" className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted-foreground">
      {facts.map((fact) => (
        <li key={fact.label(2)}>
          <span className="font-semibold text-foreground tabular-nums">{fact.count.toLocaleString()}</span>{" "}
          {fact.label(fact.count)}
        </li>
      ))}
    </ul>
  );
}

export function Hero() {
  return (
    <section className="border-b bg-card">
      <Container size="wide" className="grid items-center gap-12 py-12 sm:py-16 lg:grid-cols-[1.05fr_1fr] lg:gap-14 lg:py-20">
        <div className="min-w-0 space-y-7">
          <p className="inline-flex items-center gap-2 rounded-full border bg-background px-3 py-1 text-sm font-medium text-muted-foreground">
            <span className="size-2 rounded-full bg-coral" aria-hidden="true" />
            Now in pilot with students in Texas
          </p>
          <div className="space-y-4">
            <h1 className="text-4xl leading-[1.1] font-bold tracking-tight text-balance sm:text-5xl">
              <span className="block">Discover Your University.</span>{" "}
              <span className="block text-primary-ink">Find Your People.</span>
            </h1>
            <p className="max-w-xl text-lg text-pretty text-muted-foreground">
              Connect with real students, explore authentic university experiences, and build
              meaningful connections before and after you enroll.
            </p>
          </div>
          <UniversitySearch className="max-w-xl" />
          <div className="space-y-3">
            <div className="flex flex-col gap-3 sm:flex-row">
              <Button size="xl" asChild>
                <Link href="/universities">
                  Explore Universities <ArrowRight className="size-4" />
                </Link>
              </Button>
              <Button size="xl" variant="outline" asChild>
                <MeetStudentsLink>Meet Students</MeetStudentsLink>
              </Button>
            </div>
            <p className="text-sm text-muted-foreground">
              New here?{" "}
              <Link href="/register" className="font-medium text-primary-ink underline-offset-4 hover:underline">
                Create a free profile
              </Link>{" "}
              so students with your major and interests can find you.
            </p>
          </div>
          <Suspense fallback={<Skeleton className="h-5 w-72 max-w-full" />}>
            <SocialProof />
          </Suspense>
          <ul className="flex flex-wrap gap-x-6 gap-y-2 border-t pt-5 text-sm text-muted-foreground">
            {TRUST_POINTS.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-2">
                <Icon className="size-4 text-primary-ink" aria-hidden="true" /> {text}
              </li>
            ))}
          </ul>
        </div>
        <AppPreview />
      </Container>
    </section>
  );
}
