"use client";

import { GraduationCap, Search, SearchX } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, useTransition, type FormEvent } from "react";

import { MajorPicker } from "@/components/catalog/pickers";
import { Pagination } from "@/components/shared/pagination";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { UniversityCard } from "@/components/universities/university-card";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useMajorById } from "@/hooks/use-catalog";
import { useSyncedText } from "@/hooks/use-synced-text";
import type { MajorRef, UniversityCard as UniversityCardData } from "@/lib/api/types";
import { pluralize } from "@/lib/format";

const SORTS = [
  { value: "relevance", label: "Best match" },
  { value: "name", label: "Name (A–Z)" },
  { value: "contributors", label: "Most verified students" },
] as const;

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

/** Search box + filters, synced to the URL (the server renders results from the URL). */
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

  function submit(event: FormEvent) {
    event.preventDefault();
    update({ q: q.trim() || null, state: state.trim() || null });
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-xl border bg-card p-4 shadow-xs sm:p-5" role="search">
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
        <Button type="submit" size="lg" disabled={pending}>
          {pending ? <Spinner /> : null} Search
        </Button>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field>
          <FieldLabel htmlFor="university-state">State or region</FieldLabel>
          <Input
            id="university-state"
            value={state}
            maxLength={100}
            onChange={(event) => setState(event.target.value)}
            onBlur={() => {
              if (state.trim() !== (searchParams.get("state") ?? "")) update({ state: state.trim() || null });
            }}
            placeholder="e.g. TX"
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="university-major">Offers major</FieldLabel>
          <MajorPicker
            id="university-major"
            value={selectedMajor}
            placeholder="Any major"
            onChange={(value) => {
              setPickedMajor(value);
              update({ major_id: value?.id ?? null });
            }}
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="university-sort">Sort by</FieldLabel>
          <Select value={sort} onValueChange={(value) => update({ sort: value === "relevance" ? null : value })}>
            <SelectTrigger id="university-sort" className="h-9 w-full">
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
        <Field orientation="horizontal" className="self-end pb-2">
          <Checkbox
            id="university-contributors"
            checked={searchParams.get("has_contributors") === "true"}
            onCheckedChange={(checked) => update({ has_contributors: checked === true ? "true" : null })}
          />
          <FieldLabel htmlFor="university-contributors" className="font-normal">
            Has verified students
          </FieldLabel>
        </Field>
      </div>
    </form>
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
  const filtered = ["q", "state", "major_id", "has_contributors"].some((key) => searchParams.has(key));

  if (page === null) {
    return (
      <ErrorState
        title={status === 422 ? "Some filters aren't valid" : "Universities didn't load"}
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
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground" aria-live="polite">
        {pluralize(page.total, "university", "universities")}
      </p>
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
