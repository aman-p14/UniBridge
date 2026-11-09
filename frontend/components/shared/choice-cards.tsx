"use client";

import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

export interface Choice<T extends string> {
  value: T;
  label: string;
  description?: string;
}

/**
 * Large toggle buttons for picking one or several options (onboarding goals, connection goals).
 * Each is a real button with `aria-pressed`, so it works with keyboard and screen readers.
 */
export function ChoiceCards<T extends string>({
  choices,
  value,
  onChange,
  multiple = true,
  columns = 2,
  label,
}: {
  choices: Choice<T>[];
  value: T[];
  onChange: (value: T[]) => void;
  multiple?: boolean;
  columns?: 1 | 2;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className={cn("grid gap-3", columns === 2 && "sm:grid-cols-2")}>
      {choices.map((choice) => {
        const on = value.includes(choice.value);
        return (
          <button
            key={choice.value}
            type="button"
            aria-pressed={on}
            onClick={() => {
              if (!multiple) onChange([choice.value]);
              else onChange(on ? value.filter((item) => item !== choice.value) : [...value, choice.value]);
            }}
            className={cn(
              "flex items-start gap-3 rounded-xl border bg-card p-4 text-left transition-colors hover:bg-muted/60 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none",
              on && "border-primary bg-brand-soft/60 hover:bg-brand-soft/80",
            )}
          >
            {/* Checkbox square for "pick several", circle for "pick one" (the base radius would
                round a 20px square into a circle), with the same visible border as form controls. */}
            <span
              className={cn(
                "mt-0.5 flex size-5 shrink-0 items-center justify-center border border-input",
                multiple ? "rounded-[4px]" : "rounded-full",
                on && "border-primary bg-primary text-primary-foreground",
              )}
              aria-hidden="true"
            >
              {on ? <Check className="size-3.5" /> : null}
            </span>
            <span className="min-w-0">
              <span className="block font-medium">{choice.label}</span>
              {choice.description ? (
                <span className="mt-0.5 block text-sm text-muted-foreground">{choice.description}</span>
              ) : null}
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** Build choices from one of the label maps in lib/labels.ts. */
export function choicesFrom<T extends string>(
  labels: Record<string, string>,
  descriptions?: Record<string, string>,
): Choice<T>[] {
  return Object.entries(labels).map(([value, text]) => ({
    value: value as T,
    label: text,
    description: descriptions?.[value],
  }));
}
