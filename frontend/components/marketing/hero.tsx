import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { UniversityPanel, UniversityPanelSkeleton } from "@/components/marketing/university-panel";
import { UniversitySearch } from "@/components/universities/university-search";

/**
 * Says what you can do and what verification shows, without implying verified students already
 * exist: the panel beside it states the real counts.
 */
export const HERO_LEAD =
  "Explore universities, ask questions, and connect with students. When a student has verified a school email, you’ll see exactly what was checked before you connect.";

/**
 * Search first, then real universities: the panel lists the directory's own listings and counts, so
 * the first screen shows the product working rather than a picture of it. On phones the panel follows
 * the search directly.
 */
export function Hero() {
  return (
    <section className="border-b bg-card">
      {/*
        The default container, like every section below and the footer, so the page has one left edge.
        The text starts at the top and the panel hangs beside it, so reading starts with the headline.
      */}
      <Container className="grid gap-8 py-8 sm:py-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,28rem)] lg:items-start lg:gap-12 lg:py-14">
        <div className="min-w-0 space-y-6 lg:pt-6">
          <div className="space-y-4">
            {/* One size down between 1024 and 1280px, where the column is too narrow for the first line. */}
            <h1 className="text-4xl leading-[1.1] font-bold tracking-tight text-balance sm:text-5xl lg:text-4xl xl:text-5xl">
              <span className="block">Discover Your University.</span>{" "}
              <span className="block text-primary-ink">Find Your People.</span>
            </h1>
            <p className="max-w-xl text-lg text-pretty text-muted-foreground">{HERO_LEAD}</p>
          </div>
          <div className="max-w-xl space-y-3">
            <UniversitySearch placeholder="University, city or state" />
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <span className="size-2 shrink-0 rounded-full bg-coral" aria-hidden="true" />
              Discover universities. Build meaningful campus connections.
            </p>
          </div>
        </div>
        <Suspense fallback={<UniversityPanelSkeleton />}>
          <UniversityPanel />
        </Suspense>
      </Container>
    </section>
  );
}
