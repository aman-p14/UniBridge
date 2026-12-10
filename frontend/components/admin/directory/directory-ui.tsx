"use client";

import { Building2, FileUp, GraduationCap } from "lucide-react";

import { SubNav, type SubNavItem } from "@/components/layout/sub-nav";
import { Badge } from "@/components/ui/badge";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import type { ImportJobOut, ImportRunDetail } from "@/lib/api/types";

/** D5: the directory's staff area (administrators only; the staff service enforces it). */
export function DirectoryNav() {
  const items: SubNavItem[] = [
    { href: "/admin/directory", label: "Imports", icon: FileUp },
    { href: "/admin/directory/institutions", label: "Institutions", icon: Building2, prefix: true },
    { href: "/admin/directory/programs", label: "Programs", icon: GraduationCap, prefix: true },
  ];
  return <SubNav label="Directory" items={items} />;
}

export const RUN_STATUS_LABELS: Record<string, string> = {
  dry_run: "Preview",
  running: "Running",
  applied: "Applied",
  failed: "Failed",
  rolled_back: "Rolled back",
};

export function RunStatusBadge({ status }: { status: string }) {
  const variant = status === "applied" ? "success" : status === "dry_run" ? "info" : status === "failed" ? "destructive" : "muted";
  return <Badge variant={variant}>{RUN_STATUS_LABELS[status] ?? status}</Badge>;
}

export const PUBLICATION_LABELS: Record<string, string> = {
  draft: "Draft",
  published: "Published",
  withdrawn: "Withdrawn",
};

export function PublicationBadge({ status }: { status: string }) {
  const variant = status === "published" ? "success" : status === "withdrawn" ? "muted" : "info";
  return <Badge variant={variant}>{PUBLICATION_LABELS[status] ?? status}</Badge>;
}

/** Upload the official file (or a reviewed sample) as the request body. */
export async function uploadTo(
  path:
    | "/api/v1/admin/directory/imports/dry-run"
    | "/api/v1/admin/directory/imports/{run_id}/apply"
    | "/api/v1/admin/directory/program-imports/dry-run"
    | "/api/v1/admin/directory/program-imports/{run_id}/apply",
  file: File,
  query: { release?: string; confirm?: string },
  runId?: string,
): Promise<unknown> {
  const options = {
    params: { path: { run_id: runId ?? "" }, query: { ...query, file_name: file.name } },
    body: file as unknown as string,
    bodySerializer: (body: unknown) => body as BodyInit,
    headers: { "Content-Type": "application/octet-stream" },
  };
  // One generic call: both upload routes share the request shape.
  return unwrap(api.POST(path as "/api/v1/admin/directory/imports/dry-run", options as never));
}

export type UploadedRun = ImportRunDetail;

/** A background apply or rollback: wait until it finishes; a failure throws with its reason. */
export async function waitForJob(job: ImportJobOut, intervalMs = 1500): Promise<ImportJobOut> {
  let current = job;
  while (current.status === "running") {
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
    current = await unwrap(api.GET("/api/v1/admin/directory/jobs/{job_id}", { params: { path: { job_id: job.id } } }));
  }
  if (current.status !== "succeeded") {
    throw new Error(current.error_message ?? "The job didn't finish. Nothing was changed.");
  }
  return current;
}

/** What went wrong, in the server's words when it said. */
export function directoryErrorMessage(error: unknown): string {
  if (isApiError(error)) {
    if (error.status === 429) return "Too many directory changes in a short time. Wait a few minutes and try again.";
    return error.message;
  }
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong. Try again.";
}

/** "HD2024 (final)" etc., exactly as the server stores it: typed back to confirm. */
export function matchesRelease(typed: string, release: string): boolean {
  return typed.trim() === release;
}
