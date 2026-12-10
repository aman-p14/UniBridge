"use client";

import { FlaskConical, GraduationCap, Search, SearchX } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, useTransition, type FormEvent } from "react";

import { MajorPicker } from "@/components/catalog/pickers";
import { ActiveFiltersSummary, FilterSheet, FilterSheetTrigger, useFilterSheet } from "@/components/shared/filter-sheet";
import { Pagination } from "@/components/shared/pagination";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { isServerSideOutage, SERVER_UNREACHABLE_MESSAGE } from "@/lib/api/errors";
import { UniversityCard } from "@/components/universities/university-card";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useMajorById } from "@/hooks/use-catalog";
import { useSyncedText } from "@/hooks/use-synced-text";
import type { MajorRef, UniversityCard as UniversityCardData } from "@/lib/api/types";
import { pluralize } from "@/lib/format";
import { CONTROL_LABELS, LEVEL_LABELS } from "@/lib/institutions";

/** The Select value for "no filter" (Radix Select can't hold an empty value). */
const ANY = "any";

const SORTS = [
  { value: "relevance", label: "Best match" },
  { value: "name", label: "Name (A–Z)" },
  { value: "contributors", label: "Most email-verified members" },
] as const;

/** URL keys that narrow the results (search text included); sort only reorders them. */
const FILTER_KEYS = ["q", "state", "level", "control", "major_id", "has_contributors"] as const;

function useDirectoryNavigation() {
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
    startTransition(() => router.push(query ? `${pathname}?${query}` : pathname, { scroll: !resetOffset }));
  }
  return { searchParams, update, pending };
}

/**
 * Search box + filters, synced to the URL (the server renders results from the URL). From 1024px the
 * filters sit under the search box; below that they open in a sheet, so phones see results first.
 */
export function UniversityFilters() {
  const { searchParams, update, pending } = useDirectoryNavigation();
  // Text fields follow the URL (e.g. a search from the header) without wiping each other.
  const [q, setQ] = useSyncedText(searchParams.get("q") ?? "");
  const [state, setState] = useSyncedText(searchParams.get("state") ?? "");
  const majorId = searchParams.get("major_id");
  const major = useMajorById(majorId);
  const [pickedMajor, setPickedMajor] = useState<MajorRef | null>(null);
  const selectedMajor = pickedMajor?.id === majorId ? pickedMajor : (major.data ?? null);
  const sort = searchParams.get("sort") ?? "relevance";
  const sheet = useFilterSheet();
  const activeCount = (["state", "level", "control", "major_id", "has_contributors"] as const).filter((key) =>
    searchParams.has(key),
  ).length;
  const level = searchParams.get("level") ?? ANY;
  const control = searchParams.get("control") ?? ANY;

  function submit(event: FormEvent) {
    event.preventDefault();
    update({ q: q.trim() || null, state: state.trim() || null });
  }

  const commitState = () => {
    if (state.trim() !== (searchParams.get("state") ?? "")) update({ state: state.trim() || null });
  };

  // Rendered once at a time (inline or in the sheet); `prefix` keeps sheet ids distinct during the swap.
  const fields = (prefix: string) => (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
      <Field>
        <FieldLabel htmlFor={`${prefix}university-state`}>State or region</FieldLabel>
        <Input
          id={`${prefix}university-state`}
          value={state}
          maxLength={100}
          onChange={(event) => setState(event.target.value)}
          onBlur={commitState}
          placeholder="e.g. TX or Texas"
        />
      </Field>
      <Field>
        <FieldLabel htmlFor={`${prefix}university-level`}>Level</FieldLabel>
        <Select value={level} onValueChange={(value) => update({ level: value === ANY ? null : value })}>
          <SelectTrigger id={`${prefix}university-level`} className="h-9 w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ANY}>Any level</SelectItem>
            {Object.entries(LEVEL_LABELS).map(([value, label]) => (
              <SelectItem key={value} value={value}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
      <Field>
        <FieldLabel htmlFor={`${prefix}university-control`}>Control</FieldLabel>
        <Select value={control} onValueChange={(value) => update({ control: value === ANY ? null : value })}>
          <SelectTrigger id={`${prefix}university-control`} className="h-9 w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ANY}>Public or private</SelectItem>
            {Object.entries(CONTROL_LABELS).map(([value, label]) => (
              <SelectItem key={value} value={value}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
      <Field>
        <FieldLabel htmlFor={`${prefix}university-major`}>Major</FieldLabel>
        <MajorPicker
          id={`${prefix}university-major`}
          value={selectedMajor}
          placeholder="Any major"
          onChange={(value) => {
            setPickedMajor(value);
            update({ major_id: value?.id ?? null });
          }}
        />
        <FieldDescription>
          Associate&apos;s or bachelor&apos;s degrees reported in official data. Check current availability with the university.
        </FieldDescription>
      </Field>
      <Field>
        <FieldLabel htmlFor={`${prefix}university-sort`}>Sort by</FieldLabel>
        <Select value={sort} onValueChange={(value) => update({ sort: value === "relevance" ? null : value })}>
          <SelectTrigger id={`${prefix}university-sort`} className="h-9 w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {SORTS.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
      <Field orientation="horizontal" className="lg:self-end lg:pb-2">
        <Checkbox
          id={`${prefix}university-contributors`}
          checked={searchParams.get("has_contributors") === "true"}
          onCheckedChange={(checked) => update({ has_contributors: checked === true ? "true" : null })}
        />
        <FieldLabel htmlFor={`${prefix}university-contributors`} className="font-normal">
          Has email-verified members
        </FieldLabel>
      </Field>
    </div>
  );

  return (
    <>
      {/* Spacing only from 1024px: below that the filter fields are in the sheet, not under the row. */}
      <form onSubmit={submit} className="rounded-xl border bg-card p-4 shadow-xs sm:p-5 lg:space-y-4" role="search">
        <div className="flex flex-col gap-2 sm:flex-row">
          <label htmlFor="university-q" className="sr-only">
            Search universities
          </label>
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input
              id="university-q"
              value={q}
              maxLength={100}
              onChange={(event) => setQ(event.target.value)}
              placeholder="University name or short name (e.g. “UT Dallas”)"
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
        <ActiveFiltersSummary
          items={[
            searchParams.get("state") ?? "",
            majorId ? (selectedMajor?.name ?? "a major") : "",
            searchParams.get("has_contributors") === "true" ? "has email-verified members" : "",
          ].filter(Boolean)}
        />
        {sheet.open ? null : <div className="hidden lg:block">{fields("")}</div>}
      </form>
      <FilterSheet
        open={sheet.open}
        onOpenChange={sheet.setOpen}
        activeCount={activeCount}
        onApply={commitState}
        onClear={() => update(Object.fromEntries(FILTER_KEYS.map((key) => [key, null])))}
      >
        {fields("sheet-")}
      </FilterSheet>
    </>
  );
}

/** Results grid for one server-rendered page; `page === null` means the API didn't answer. */
export function UniversityResults({
  page,
  status,
}: {
  page: { items: UniversityCardData[]; total: number; limit: number; offset: number } | null;
  status: number;
}) {
  const { searchParams, update } = useDirectoryNavigation();
  const filtered = FILTER_KEYS.some((key) => searchParams.has(key));

  if (page === null) {
    return (
      <ErrorState
        title={status === 422 ? "Some filters aren't valid" : "Universities didn't load"}
        description={isServerSideOutage(status) ? SERVER_UNREACHABLE_MESSAGE : undefined}
        onRetry={() => window.location.reload()}
      />
    );
  }
  if (page.items.length === 0) {
    return (
      <EmptyState
        icon={filtered ? SearchX : GraduationCap}
        title={filtered ? "No universities match your search" : "No universities yet"}
        description={
          filtered
            ? "Try a shorter name, a different state, or remove a filter."
            : "Universities appear here once they're added to the directory."
        }
        action={
          filtered ? (
            <Button variant="outline" asChild>
              <Link href="/universities">Clear filters</Link>
            </Button>
          ) : null
        }
      />
    );
  }
  const anyDemo = page.items.some((university) => university.data_source === "demo_seed");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {pluralize(page.total, "university", "universities")}
        </p>
        {filtered ? (
          <Link href="/universities" className="text-sm font-medium text-primary-ink underline-offset-4 hover:underline">
            Clear filters
          </Link>
        ) : null}
      </div>
      {/* Said once for the page; each demo card carries only a quiet caption that points back here. */}
      {anyDemo ? (
        <p className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/8 px-3 py-2 text-sm text-warning-foreground dark:text-warning">
          <FlaskConical className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span>
            Listings marked <span className="font-medium">Demo data</span> use sample information that hasn&apos;t been
            checked against official university sources yet.
          </span>
        </p>
      ) : null}
      <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {page.items.map((university) => (
          <li key={university.id}>
            <UniversityCard university={university} />
          </li>
        ))}
      </ul>
      <Pagination
        total={page.total}
        limit={page.limit}
        offset={page.offset}
        onChange={(offset) => update({ offset: offset ? String(offset) : null }, { resetOffset: false })}
      />
    </div>
  );
}
