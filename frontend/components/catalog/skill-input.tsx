"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useId, useState, type KeyboardEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useDebouncedValue } from "@/hooks/use-debounce";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";

export const MAX_SKILLS = 30;
const MAX_SKILL_LENGTH = 40;

/**
 * Free-text skill tags with suggestions from `/skills`. Names the catalog doesn't know become
 * member-created skills on save (the API rate-limits those).
 */
export function SkillInput({
  id,
  ariaLabel,
  value,
  onChange,
  max = MAX_SKILLS,
}: {
  id?: string;
  /** For uses without a <label htmlFor={id}>. */
  ariaLabel?: string;
  value: string[];
  onChange: (skills: string[]) => void;
  max?: number;
}) {
  const listId = useId();
  const [draft, setDraft] = useState("");
  const term = useDebouncedValue(draft.trim(), 200);
  const suggestions = useQuery({
    queryKey: qk.catalog.skills(term),
    queryFn: async () =>
      (await unwrap(api.GET("/api/v1/skills", { params: { query: { q: term, limit: 8 } } }))).items,
    enabled: term.length >= 1,
    staleTime: 60_000,
  });
  const lower = new Set(value.map((skill) => skill.toLowerCase()));
  const options = (suggestions.data ?? []).filter((skill) => !lower.has(skill.name.toLowerCase()));
  const full = value.length >= max;

  function add(raw: string) {
    const name = raw.replace(/\s+/g, " ").trim().slice(0, MAX_SKILL_LENGTH);
    if (!name || full || lower.has(name.toLowerCase())) return;
    onChange([...value, name]);
    setDraft("");
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      add(draft);
    } else if (event.key === "Backspace" && !draft && value.length > 0) {
      onChange(value.slice(0, -1));
    }
  }

  return (
    <div className="space-y-3">
      {value.length > 0 ? (
        <ul className="flex flex-wrap gap-2" aria-label="Selected skills">
          {value.map((skill) => (
            <li key={skill}>
              <Badge variant="secondary" className="h-7 gap-1 pr-1 pl-2.5 text-sm">
                {skill}
                <button
                  type="button"
                  aria-label={`Remove ${skill}`}
                  onClick={() => onChange(value.filter((item) => item !== skill))}
                  className="rounded-full p-0.5 hover:bg-muted-foreground/15"
                >
                  <X className="size-3.5" />
                </button>
              </Badge>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="flex gap-2">
        <Input
          id={id}
          aria-label={ariaLabel}
          value={draft}
          maxLength={MAX_SKILL_LENGTH}
          disabled={full}
          list={listId}
          placeholder={full ? `You can add up to ${max} skills` : "e.g. Python, Figma, public speaking"}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
        />
        <datalist id={listId}>
          {options.map((skill) => (
            <option key={skill.id} value={skill.name} />
          ))}
        </datalist>
        <Button type="button" variant="outline" disabled={full || !draft.trim()} onClick={() => add(draft)}>
          <Plus /> Add
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Press Enter to add. {value.length} of {max}.
      </p>
    </div>
  );
}
