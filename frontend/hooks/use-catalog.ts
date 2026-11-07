"use client";

import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";

/** Resolve a major id that came from the URL to its label (the curated list is small). */
export function useMajorById(id: string | null) {
  return useQuery({
    queryKey: qk.catalog.majors("__all__"),
    queryFn: async () => (await unwrap(api.GET("/api/v1/majors", { params: { query: { limit: 100 } } }))).items,
    enabled: Boolean(id),
    staleTime: 10 * 60_000,
    select: (majors) => majors.find((major) => major.id === id) ?? null,
  });
}

/** Resolve a university slug that came from the URL (filters keep the readable slug). */
export function useUniversityBySlug(slug: string | null) {
  return useQuery({
    queryKey: qk.universities.detail(slug ?? ""),
    queryFn: () => unwrap(api.GET("/api/v1/universities/{slug}", { params: { path: { slug: slug ?? "" } } })),
    enabled: Boolean(slug),
    staleTime: 5 * 60_000,
  });
}
