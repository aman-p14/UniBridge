"use client";

import { SearchCombobox } from "@/components/shared/search-combobox";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { CourseOut, MajorRef, UniversityRef } from "@/lib/api/types";

/** Anything with the fields a university option needs (UniversityCard, UniversityRef, …). */
export type UniversityOption = UniversityRef & { city?: string | null; state?: string | null };

interface PickerProps<T> {
  id?: string;
  ariaLabel?: string;
  value: T | null;
  onChange: (value: T | null) => void;
  exclude?: string[];
  placeholder?: string;
  disabled?: boolean;
  invalid?: boolean;
  clearable?: boolean;
}

export function UniversityPicker({ placeholder = "Search universities", ...props }: PickerProps<UniversityOption>) {
  return (
    <SearchCombobox<UniversityOption>
      {...props}
      placeholder={placeholder}
      searchPlaceholder="University name, city or state"
      emptyText="No universities match. Try a shorter name or a city."
      queryKey={(q) => qk.universities.list({ q, limit: 8, picker: true })}
      fetchItems={async (q) =>
        (
          await unwrap(
            api.GET("/api/v1/universities", { params: { query: { q: q || undefined, limit: 8, sort: q ? "relevance" : "name" } } }),
          )
        ).items
      }
      getId={(u) => u.id}
      getLabel={(u) => u.name}
      renderItem={(u) => (
        <span className="min-w-0">
          <span className="block truncate">{u.name}</span>
          {u.city || u.state ? (
            <span className="block truncate text-xs text-muted-foreground">
              {[u.city, u.state].filter(Boolean).join(", ")}
            </span>
          ) : null}
        </span>
      )}
    />
  );
}

export function MajorPicker({ placeholder = "Search majors", ...props }: PickerProps<MajorRef>) {
  return (
    <SearchCombobox<MajorRef>
      {...props}
      placeholder={placeholder}
      searchPlaceholder="Major or field"
      emptyText="No majors match."
      queryKey={(q) => qk.catalog.majors(q)}
      fetchItems={async (q) =>
        (await unwrap(api.GET("/api/v1/majors", { params: { query: { q: q || undefined, limit: 20 } } }))).items
      }
      getId={(m) => m.id}
      getLabel={(m) => m.name}
      renderItem={(m) => (
        <span className="min-w-0">
          <span className="block truncate">{m.name}</span>
          {m.field ? <span className="block truncate text-xs text-muted-foreground">{m.field}</span> : null}
        </span>
      )}
    />
  );
}

export function CoursePicker({
  universityId,
  placeholder = "Search by code or title",
  ...props
}: PickerProps<CourseOut> & { universityId: string }) {
  return (
    <SearchCombobox<CourseOut>
      {...props}
      placeholder={placeholder}
      searchPlaceholder='e.g. "CS 3345" or "data structures"'
      emptyText="No courses match at this university."
      queryKey={(q) => qk.catalog.courses({ universityId, q })}
      fetchItems={async (q) =>
        (
          await unwrap(
            api.GET("/api/v1/courses", {
              params: { query: { university_id: universityId, q: q || undefined, limit: 20 } },
            }),
          )
        ).items
      }
      getId={(c) => c.id}
      getLabel={(c) => `${c.code} · ${c.title}`}
      renderItem={(c) => (
        <span className="min-w-0">
          <span className="block truncate font-medium">{c.code}</span>
          <span className="block truncate text-xs text-muted-foreground">
            {c.title}
            {c.pending_review ? " · pending review" : ""}
          </span>
        </span>
      )}
    />
  );
}
