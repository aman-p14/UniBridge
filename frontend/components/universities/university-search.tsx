"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, GraduationCap, MapPin, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useRef, useState, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useDebouncedValue } from "@/hooks/use-debounce";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import { cn } from "@/lib/utils";

/**
 * Typeahead university search (accessible combobox). Enter opens the directory with the query;
 * arrow keys move through suggestions.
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
  });
  const items = term.length >= 2 ? (results.data?.items ?? []) : [];

  function submit() {
    const target = active >= 0 ? items[active] : undefined;
    if (target) router.push(`/universities/${target.slug}`);
    else router.push(term ? `/universities?q=${encodeURIComponent(term)}` : "/universities");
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

  const showList = open && term.length >= 2;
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
          aria-expanded={showList}
          aria-controls={listId}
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
      {showList ? (
        <ul
          id={listId}
          role="listbox"
          className="absolute inset-x-0 top-full z-30 mt-2 overflow-hidden rounded-xl border bg-popover p-1.5 shadow-lifted"
        >
          {items.length === 0 && !results.isFetching ? (
            <li className="px-3 py-3 text-sm text-muted-foreground">
              No universities match “{term}”. Try a city or a shorter name.
            </li>
          ) : null}
          {items.map((university, index) => (
            <li key={university.id} id={`${listId}-${index}`} role="option" aria-selected={index === active}>
              <Link
                href={`/universities/${university.slug}`}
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
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
