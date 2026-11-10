"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, GraduationCap, MapPin, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId, useRef, useState, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useDebouncedValue } from "@/hooks/use-debounce";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import { pluralize } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Typeahead university search (accessible combobox). Enter opens the directory with what was typed;
 * arrow keys move through suggestions. A polite status region announces each settled result (how
 * many matched, no match, or that search is unavailable), and an API failure is never presented as
 * "no match".
 */
export function UniversitySearch({
  className,
  size = "lg",
  placeholder = "Search by university, city or state",
}: {
  className?: string;
  size?: "md" | "lg";
  placeholder?: string;
}) {
  const router = useRouter();
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const term = useDebouncedValue(query.trim(), 200);

  const results = useQuery({
    queryKey: qk.universities.list({ q: term, limit: 6, sort: "relevance" }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/universities", {
          params: { query: { q: term, limit: 6, sort: "relevance" } },
        }),
      ),
    enabled: term.length >= 2,
    staleTime: 60_000,
    // One retry, so an outage is reported in about a second rather than after several.
    retry: 1,
  });
  const items = term.length >= 2 ? (results.data?.items ?? []) : [];
  // Settled: the suggestions match what's typed now (not a debounce behind) and nothing is loading.
  const settled = term.length >= 2 && term === query.trim() && !results.isFetching && !results.isPending;
  const failed = settled && results.isError;
  const status = !settled
    ? ""
    : failed
      ? "Search isn't available right now. Try again in a moment."
      : items.length === 0
        ? `No universities match “${term}”. Try a city or a shorter name.`
        : `${pluralize(items.length, "university", "universities")} found. Use the up and down arrow keys to choose one.`;

  function submit() {
    const target = active >= 0 ? items[active] : undefined;
    if (target) {
      router.push(`/universities/${target.slug}`);
      return;
    }
    // What was typed, not the debounced term: Enter straight after typing must keep the query.
    const typed = query.trim();
    router.push(typed ? `/universities?q=${encodeURIComponent(typed)}` : "/universities");
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActive((index) => Math.min(items.length - 1, index + 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((index) => Math.max(-1, index - 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      submit();
    } else if (event.key === "Escape") {
      setOpen(false);
      setActive(-1);
    }
  }

  const hasOptions = open && items.length > 0;
  // The popover shows options, or a settled message (no match, or unavailable); never an empty box.
  const showPopover = open && term.length >= 2 && (items.length > 0 || settled);
  return (
    <div className={cn("relative w-full", className)}>
      <div
        className={cn(
          "flex items-center gap-2 rounded-lg border border-input bg-card pr-2 pl-4 focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/25",
          size === "lg" ? "h-14" : "h-11",
        )}
      >
        <Search className="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
        <input
          ref={inputRef}
          role="combobox"
          aria-expanded={hasOptions}
          aria-controls={hasOptions ? listId : undefined}
          aria-autocomplete="list"
          aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
          aria-label="Search universities"
          value={query}
          placeholder={placeholder}
          onChange={(event) => {
            setQuery(event.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 150)}
          onKeyDown={onKeyDown}
          className={cn(
            "min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted-foreground",
            size === "lg" ? "text-base" : "text-sm",
          )}
        />
        {results.isFetching ? <Spinner className="text-muted-foreground" /> : null}
        <Button size={size === "lg" ? "lg" : "default"} onClick={submit}>
          Search
        </Button>
      </div>
      {/* Announced to screen readers whenever a search settles; always present so changes are heard. */}
      <p role="status" className="sr-only">
        {status}
      </p>
      {showPopover ? (
        <div className="absolute inset-x-0 top-full z-30 mt-2 overflow-hidden rounded-xl border bg-popover p-1.5 shadow-lifted">
          {items.length === 0 ? (
            // Outside the listbox, which holds only options. Announced by the status region above.
            <p className={cn("px-3 py-3 text-sm", failed ? "text-destructive" : "text-muted-foreground")} aria-hidden="true">
              {status}
            </p>
          ) : null}
          {items.length > 0 ? (
            <ul id={listId} role="listbox" aria-label="Universities">
              {items.map((university, index) => (
                // The option itself is the target: a link inside an option would nest interactive
                // controls. Pressing it keeps focus in the input, so the list stays open until it navigates.
                <li
                  key={university.id}
                  id={`${listId}-${index}`}
                  role="option"
                  aria-selected={index === active}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => router.push(`/universities/${university.slug}`)}
                  className="cursor-pointer"
                >
                  <div
                    className={cn(
                      "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm hover:bg-muted",
                      index === active && "bg-muted",
                    )}
                  >
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-brand-soft text-primary-ink">
                      <GraduationCap className="size-4.5" aria-hidden="true" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{university.name}</span>
                      <span className="flex items-center gap-1 text-xs text-muted-foreground">
                        <MapPin className="size-3" aria-hidden="true" />
                        {[university.city, university.state].filter(Boolean).join(", ")}
                      </span>
                    </span>
                    <ArrowRight className="size-4 text-muted-foreground" aria-hidden="true" />
                  </div>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
