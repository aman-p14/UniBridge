import type { components } from "@/lib/api/schema";

export type InstitutionLevel = components["schemas"]["InstitutionLevel"];
export type InstitutionControl = components["schemas"]["InstitutionControl"];

/** IPEDS institution level, in the source's own words (no "community college" label is invented). */
export const LEVEL_LABELS: Record<InstitutionLevel, string> = {
  four_year: "4-year",
  two_year: "2-year",
  less_than_two_year: "Less than 2-year",
};

export const CONTROL_LABELS: Record<InstitutionControl, string> = {
  public: "Public",
  private_nonprofit: "Private non-profit",
  private_for_profit: "Private for-profit",
};

export function isInstitutionLevel(value: string | undefined): value is InstitutionLevel {
  return value !== undefined && value in LEVEL_LABELS;
}

export function isInstitutionControl(value: string | undefined): value is InstitutionControl {
  return value !== undefined && value in CONTROL_LABELS;
}

/** "Public, 2-year" from official attributes, or null when the record doesn't come from IPEDS. */
export function institutionType(level?: InstitutionLevel | null, control?: InstitutionControl | null): string | null {
  if (!level && !control) return null;
  return [control ? CONTROL_LABELS[control] : null, level ? LEVEL_LABELS[level] : null].filter(Boolean).join(", ");
}
