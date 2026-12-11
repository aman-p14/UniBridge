"use client";

import { useQuery } from "@tanstack/react-query";
import { GraduationCap, Search } from "lucide-react";
import { useMemo, useState } from "react";

import { EmptyState, ErrorState, LineSkeleton } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { UniversityDetail, UniversityProgram } from "@/lib/api/types";

/** IPEDS award levels, in the order a student reads them. */
const AWARD_ORDER = [5, 3, 4, 2, 21, 20, 7, 17, 18, 19, 6, 8];
const COMPACT = 12;
type Level = "all" | "undergraduate" | "graduate";

/**
 * Official programs (IPEDS Completions). The wording is deliberate: a listed program had awards
 * reported for one award year. It isn't a statement that the program admits students now, and a
 * program too new to have graduates isn't listed.
 */
export function UniversityPrograms({ university }: { university: UniversityDetail }) {
  const [q, setQ] = useState("");
  const [level, setLevel] = useState<Level>("all");
  const [showAll, setShowAll] = useState(false);
  const programs = useQuery({
    queryKey: qk.universities.programs(university.id),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/universities/{university_id}/programs", {
          params: { path: { university_id: university.id } },
        }),
      ),
  });
  const shown = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (programs.data?.items ?? [])
      .filter((p) => level === "all" || (level === "undergraduate") === p.undergraduate)
      .filter((p) => !term || p.title.toLowerCase().includes(term) || p.cip_code.startsWith(term))
      .sort(
        (a, b) =>
          AWARD_ORDER.indexOf(a.award_level) - AWARD_ORDER.indexOf(b.award_level) || a.title.localeCompare(b.title),
      );
  }, [programs.data, q, level]);

  if (programs.isLoading) return <LineSkeleton lines={4} />;
  if (programs.isError) return <ErrorState error={programs.error} onRetry={() => void programs.refetch()} />;
  const data = programs.data;
  if (!data || data.total === 0) {
    return (
      <section aria-labelledby="programs-heading" className="space-y-4">
        <h2 id="programs-heading" className="text-xl font-semibold">Programs</h2>
        <EmptyState
          icon={GraduationCap}
          title="No official program data yet"
          description="Programs appear here once the official federal data for this institution has been reviewed."
        />
      </section>
    );
  }
  const visible = showAll ? shown : shown.slice(0, COMPACT);
  return (
    <section aria-labelledby="programs-heading" className="space-y-4">
      <div className="space-y-1">
        <h2 id="programs-heading" className="text-xl font-semibold">Programs</h2>
        <p className="max-w-prose text-sm text-muted-foreground">
          Programs with awards reported to the U.S. Department of Education (IPEDS) for {data.award_year}. A program
          listed here may have changed since, and new programs without graduates yet aren&apos;t listed. Ask the
          university what it offers today.
        </p>
      </div>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Program level">
          {(["all", "undergraduate", "graduate"] as const).map((value) => (
            <Button
              key={value}
              type="button"
              size="sm"
              variant={level === value ? "default" : "outline"}
              aria-pressed={level === value}
              onClick={() => {
                setLevel(value);
                setShowAll(false);
              }}
            >
              {value === "all" ? "All" : value === "undergraduate" ? "Undergraduate" : "Graduate"}
            </Button>
          ))}
        </div>
        <div className="relative sm:w-72">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            aria-label="Search programs"
            value={q}
            maxLength={100}
            onChange={(event) => {
              setQ(event.target.value);
              setShowAll(false);
            }}
            placeholder="Program or CIP code"
            className="pl-9"
          />
        </div>
      </div>
      {shown.length === 0 ? (
        <EmptyState icon={GraduationCap} title="No programs match" description="Try another word, or choose All." />
      ) : (
        <>
          <ul className="divide-y rounded-xl border bg-card">
            {visible.map((program) => (
              <ProgramRow key={`${program.cip_code}-${program.award_level}`} program={program} year={data.award_year} />
            ))}
          </ul>
          {shown.length > COMPACT ? (
            <Button variant="outline" onClick={() => setShowAll(!showAll)}>
              {showAll ? "Show fewer programs" : `Show all ${shown.length} programs`}
            </Button>
          ) : null}
        </>
      )}
      <p className="text-xs text-muted-foreground">
        Source: {data.source}, {data.source_release}. Program names follow the federal Classification of Instructional
        Programs (CIP 2020), not necessarily the university&apos;s own wording.
      </p>
    </section>
  );
}

function ProgramRow({ program, year }: { program: UniversityProgram; year: string | null | undefined }) {
  return (
    <li className="flex flex-col gap-1 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <p className="font-medium">{program.title}</p>
        <p className="text-sm text-muted-foreground">
          {program.award} · CIP {program.cip_code}
        </p>
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        {program.completions === 0 ? (
          <Badge variant="muted">No graduates reported in {year}</Badge>
        ) : null}
      </div>
    </li>
  );
}
