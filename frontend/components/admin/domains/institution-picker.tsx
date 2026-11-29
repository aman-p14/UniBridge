"use client";

import { SearchCombobox } from "@/components/shared/search-combobox";
import { Badge } from "@/components/ui/badge";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { StaffInstitutionOut } from "@/lib/api/types";

/**
 * Staff-only institution picker (D4b-3). Searches `/admin/institutions`, which includes
 * unpublished drafts (imported official records awaiting validation), by name or UNITID. Drafts
 * are labelled so nobody mistakes them for published pages.
 */
export function StaffInstitutionPicker({
  id,
  ariaLabel,
  value,
  onChange,
  placeholder = "Search institutions",
  invalid,
}: {
  id?: string;
  ariaLabel?: string;
  value: StaffInstitutionOut | null;
  onChange: (value: StaffInstitutionOut | null) => void;
  placeholder?: string;
  invalid?: boolean;
}) {
  return (
    <SearchCombobox<StaffInstitutionOut>
      id={id}
      ariaLabel={ariaLabel}
      value={value}
      onChange={onChange}
      invalid={invalid}
      placeholder={placeholder}
      searchPlaceholder="Name or 6-digit UNITID"
      emptyText="No institutions match. Drafts are included."
      queryKey={(q) => qk.admin.staffInstitutions(q)}
      fetchItems={async (q) =>
        (await unwrap(api.GET("/api/v1/admin/institutions", { params: { query: { q: q || undefined, limit: 10 } } }))).items
      }
      getId={(item) => item.id}
      getLabel={(item) => item.name}
      renderItem={(item) => (
        <span className="flex min-w-0 flex-col">
          <span className="flex items-center gap-2">
            <span className="truncate">{item.name}</span>
            {item.publication_status !== "published" ? <Badge variant="warning">Draft</Badge> : null}
          </span>
          <span className="text-xs text-muted-foreground">
            {[item.city, item.state].filter(Boolean).join(", ")}
            {item.ipeds_unitid ? ` · UNITID ${item.ipeds_unitid}` : ""}
          </span>
        </span>
      )}
    />
  );
}
