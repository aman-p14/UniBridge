"use client";

import { keepPreviousData, useQuery, type QueryKey } from "@tanstack/react-query";
import { ChevronsUpDown, X } from "lucide-react";
import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Spinner } from "@/components/ui/spinner";
import { useDebouncedValue } from "@/hooks/use-debounce";
import { errorMessage } from "@/lib/api/errors";
import { cn } from "@/lib/utils";

/**
 * Accessible "search the API and pick one" control (Radix Popover + cmdk). Filtering happens
 * server-side (`shouldFilter={false}`); results are cached per query with TanStack Query.
 */
export function SearchCombobox<T>({
  id,
  ariaLabel,
  value,
  onChange,
  queryKey,
  fetchItems,
  getId,
  getLabel,
  renderItem,
  placeholder = "Select…",
  searchPlaceholder = "Search…",
  emptyText = "No matches.",
  minChars = 0,
  exclude = [],
  clearable = true,
  disabled = false,
  invalid = false,
  className,
}: {
  id?: string;
  /** Needed when no <label htmlFor={id}> names the control (a combobox isn't named by its text). */
  ariaLabel?: string;
  value: T | null;
  onChange: (item: T | null) => void;
  queryKey: (q: string) => QueryKey;
  fetchItems: (q: string) => Promise<T[]>;
  getId: (item: T) => string;
  getLabel: (item: T) => string;
  renderItem?: (item: T) => ReactNode;
  placeholder?: string;
  searchPlaceholder?: string;
  emptyText?: string;
  minChars?: number;
  exclude?: string[];
  clearable?: boolean;
  disabled?: boolean;
  invalid?: boolean;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const term = useDebouncedValue(query.trim(), 200);
  const ready = term.length >= minChars;
  const results = useQuery({
    queryKey: queryKey(term),
    queryFn: () => fetchItems(term),
    enabled: open && ready,
    staleTime: 60_000,
    // While the next search loads, keep showing the current results (not a spinner): an option
    // clicked just as the search starts would otherwise vanish mid-click and not be chosen.
    placeholderData: keepPreviousData,
  });
  const items = (results.data ?? []).filter((item) => !exclude.includes(getId(item)));

  return (
    <div className={cn("flex w-full items-center gap-1", className)}>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            id={id}
            type="button"
            variant="outline"
            role="combobox"
            aria-label={ariaLabel}
            aria-expanded={open}
            aria-invalid={invalid || undefined}
            disabled={disabled}
            // A form field, so it takes the field border (inputs and selects), not a button's lighter one.
            className="h-9 min-w-0 flex-1 justify-between border-input font-normal hover:border-input"
          >
            <span className={cn("truncate", !value && "text-muted-foreground")}>
              {value ? getLabel(value) : placeholder}
            </span>
            <ChevronsUpDown className="size-4 text-muted-foreground" aria-hidden="true" />
          </Button>
        </PopoverTrigger>
        <PopoverContent
          align="start"
          aria-label={ariaLabel ?? searchPlaceholder}
          className="w-(--radix-popover-trigger-width) min-w-72 p-0"
          onCloseAutoFocus={(event) => {
            // Radix returns focus to this button only after the closing animation. By then the
            // visitor may have moved on (say, opened the next picker); taking focus back would
            // close that one. Return it only when nothing else has it (Escape, choosing an option).
            const active = document.activeElement;
            if (active && active !== document.body) event.preventDefault();
          }}
        >
          <Command shouldFilter={false}>
            <CommandInput value={query} onValueChange={setQuery} placeholder={searchPlaceholder} />
            <CommandList>
              {!ready ? (
                <p className="px-3 py-6 text-center text-sm text-muted-foreground">
                  Type at least {minChars} characters to search.
                </p>
              ) : results.isLoading ? (
                <div className="flex justify-center py-6">
                  <Spinner className="text-muted-foreground" />
                </div>
              ) : results.isError ? (
                <p role="alert" className="px-3 py-6 text-center text-sm text-destructive">
                  {errorMessage(results.error)}
                </p>
              ) : (
                <>
                  <CommandEmpty>{emptyText}</CommandEmpty>
                  <CommandGroup>
                    {items.map((item) => (
                      <CommandItem
                        key={getId(item)}
                        value={getId(item)}
                        data-checked={value ? getId(value) === getId(item) : undefined}
                        onSelect={() => {
                          onChange(item);
                          setOpen(false);
                          setQuery("");
                        }}
                      >
                        {renderItem ? renderItem(item) : getLabel(item)}
                      </CommandItem>
                    ))}
                  </CommandGroup>
                </>
              )}
            </CommandList>
          </Command>
        </PopoverContent>
      </Popover>
      {clearable && value && !disabled ? (
        <Button type="button" variant="ghost" size="icon" aria-label="Clear selection" onClick={() => onChange(null)}>
          <X />
        </Button>
      ) : null}
    </div>
  );
}
