"use client";

import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";

import { ErrorState, LineSkeleton } from "@/components/shared/states";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import { cn } from "@/lib/utils";

export const MAX_INTERESTS = 20;

export function useInterestGroups() {
  return useQuery({
    queryKey: qk.catalog.interests,
    queryFn: () => unwrap(api.GET("/api/v1/interests")),
    staleTime: 10 * 60_000,
  });
}

/** Toggle chips for the curated interest list, grouped by category (max 20 selected). */
export function InterestSelector({
  value,
  onChange,
  max = MAX_INTERESTS,
}: {
  value: string[];
  onChange: (ids: string[]) => void;
  max?: number;
}) {
  const groups = useInterestGroups();
  if (groups.isLoading) return <LineSkeleton lines={4} />;
  if (groups.isError) return <ErrorState error={groups.error} onRetry={() => void groups.refetch()} />;

  const selected = new Set(value);
  const full = value.length >= max;
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground" aria-live="polite">
        {value.length} of {max} selected
      </p>
      {(groups.data ?? []).map((group) => (
        <fieldset key={group.category} className="space-y-2">
          <legend className="text-sm font-medium">{group.category}</legend>
          <div className="flex flex-wrap gap-2">
            {group.interests.map((interest) => {
              const on = selected.has(interest.id);
              return (
                <button
                  key={interest.id}
                  type="button"
                  aria-pressed={on}
                  disabled={!on && full}
                  onClick={() =>
                    onChange(on ? value.filter((id) => id !== interest.id) : [...value, interest.id])
                  }
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm transition-colors focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50",
                    on ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:bg-muted",
                  )}
                >
                  {on ? <Check className="size-3.5" aria-hidden="true" /> : null}
                  {interest.name}
                </button>
              );
            })}
          </div>
        </fieldset>
      ))}
    </div>
  );
}
