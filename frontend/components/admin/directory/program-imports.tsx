"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, GraduationCap } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { toast } from "sonner";

import { AdminError } from "@/components/admin/admin-ui";
import { directoryErrorMessage, RunStatusBadge, uploadTo, waitForJob } from "@/components/admin/directory/directory-ui";
import { ConfirmedStep, Fact } from "@/components/admin/directory/import-detail";
import { ReasonDialog } from "@/components/admin/domains/domain-forms";
import { isStepUpCancelled, useStepUp } from "@/components/admin/domains/step-up";
import { FormError } from "@/components/shared/form-error";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ImportJobOut, ProgramRunDetail, ProgramSampleOut } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 20;

type ProgramReport = {
  file?: { member?: string; revised?: boolean; award_year?: string; rows_read?: number; summary_rows_skipped?: number };
  invalid?: { count?: number; by_reason?: Record<string, number> };
  institutions?: {
    in_file?: number;
    matched?: number;
    matched_published?: number;
    unmatched?: number;
    directory_without_programs?: number;
  };
  programs?: {
    total?: number;
    undergraduate?: number;
    graduate?: number;
    with_zero_awards?: number;
    unique_cip_codes?: number;
    by_award_level?: Record<string, number>;
  };
  changes?: { new?: number; changed?: number; unchanged?: number; would_be_withdrawn_from_older_releases?: number };
};

function UploadForm() {
  const id = useId();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [release, setRelease] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const preview = useMutation({
    mutationFn: () =>
      uploadTo("/api/v1/admin/directory/program-imports/dry-run", file!, { release: release.trim() }) as Promise<ProgramRunDetail>,
    onSuccess: (run) => {
      void queryClient.invalidateQueries({ queryKey: ["admin", "directory"] });
      router.push(`/admin/directory/programs/${run.id}`);
    },
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Preview official programs</CardTitle>
        <CardDescription>
          Upload the official IPEDS Completions archive (C2023_A.zip from NCES). The preview matches programs to directory
          institutions and reports what an import would add. It changes nothing.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (file && release.trim()) preview.mutate();
          }}
        >
          {preview.error ? <FormError message={directoryErrorMessage(preview.error)} /> : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field>
              <FieldLabel htmlFor={`${id}-release`}>Release</FieldLabel>
              <Input
                id={`${id}-release`}
                value={release}
                onChange={(event) => setRelease(event.target.value)}
                placeholder="C2023_A (final)"
                maxLength={40}
                autoComplete="off"
              />
              <FieldDescription>Final releases only.</FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor={`${id}-file`}>File</FieldLabel>
              <Input id={`${id}-file`} type="file" accept=".zip" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
              <FieldDescription>C2023_A.zip, unchanged. The revised file inside is used when present.</FieldDescription>
            </Field>
          </div>
          <Button type="submit" disabled={!file || !release.trim() || preview.isPending} className="max-sm:h-11">
            {preview.isPending ? <Spinner /> : <FileUp aria-hidden="true" />} Preview
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

export function ProgramImportsView() {
  const [offset, setOffset] = useState(0);
  const query = { limit: PAGE_SIZE, offset };
  const list = useQuery({
    queryKey: qk.admin.programImports(query),
    queryFn: () => unwrap(api.GET("/api/v1/admin/directory/program-imports", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="space-y-6">
      <UploadForm />
      <section className="space-y-3" aria-labelledby="program-imports-heading">
        <h2 id="program-imports-heading" className="text-base font-semibold">
          Program imports
        </h2>
        {list.isLoading ? (
          <CardListSkeleton count={3} />
        ) : list.isError || !list.data ? (
          <AdminError error={list.error} onRetry={() => void list.refetch()} what="The program import list" />
        ) : list.data.items.length === 0 ? (
          <EmptyState icon={GraduationCap} title="No program imports yet" description="Previews and applied imports appear here." />
        ) : (
          <>
            <div className={cn("overflow-x-auto rounded-xl border", list.isPlaceholderData && "opacity-60")}>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Release</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>File</TableHead>
                    <TableHead>Started</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {list.data.items.map((run) => (
                    <TableRow key={run.id}>
                      <TableCell>
                        <Link href={`/admin/directory/programs/${run.id}`} className="font-medium hover:text-primary-ink hover:underline">
                          {run.release}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <RunStatusBadge status={run.status} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {run.file_name} · {run.row_count} rows
                      </TableCell>
                      <TableCell className="text-muted-foreground">{formatDate(run.started_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <Pagination total={list.data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} />
          </>
        )}
      </section>
    </div>
  );
}

function ProgramReportCard({ run }: { run: ProgramRunDetail }) {
  const report = run.report as ProgramReport;
  const invalid = Object.entries(report.invalid?.by_reason ?? {});
  const levels = Object.entries(report.programs?.by_award_level ?? {}).sort((a, b) => b[1] - a[1]);
  return (
    <Card>
      <CardHeader>
        <CardTitle>{run.dry_run ? "What this import would do" : "What this import did"}</CardTitle>
        <CardDescription>
          Awards reported for {report.file?.award_year ?? "the award year"} ({report.file?.member}
          {report.file?.revised ? ", NCES's revised file" : ""}). A program here had awards reported that year; it isn&apos;t a
          statement that it admits students now.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6 lg:grid-cols-2">
        <dl className="text-sm">
          <Fact term="Rows read">{report.file?.rows_read ?? 0}</Fact>
          <Fact term="Total rows skipped (2-digit CIP)">{report.file?.summary_rows_skipped ?? 0}</Fact>
          <Fact term="Invalid rows">{report.invalid?.count ?? 0}</Fact>
          <Fact term="Institutions in the file">{report.institutions?.in_file ?? 0}</Fact>
          <Fact term="Matched to the directory">{report.institutions?.matched ?? 0}</Fact>
          <Fact term="Not in the directory">{report.institutions?.unmatched ?? 0}</Fact>
          <Fact term="Directory institutions without programs">{report.institutions?.directory_without_programs ?? 0}</Fact>
        </dl>
        <dl className="text-sm">
          <Fact term="Programs">{report.programs?.total ?? 0}</Fact>
          <Fact term="Undergraduate · graduate">
            {report.programs?.undergraduate ?? 0} · {report.programs?.graduate ?? 0}
          </Fact>
          <Fact term="Reported with no awards that year">{report.programs?.with_zero_awards ?? 0}</Fact>
          <Fact term="Distinct CIP codes">{report.programs?.unique_cip_codes ?? 0}</Fact>
          <Fact term="New · changed · unchanged">
            {report.changes?.new ?? 0} · {report.changes?.changed ?? 0} · {report.changes?.unchanged ?? 0}
          </Fact>
          <Fact term="Older programs that publishing withdraws">{report.changes?.would_be_withdrawn_from_older_releases ?? 0}</Fact>
        </dl>
        {levels.length > 0 ? (
          <div className="space-y-2 lg:col-span-2">
            <h3 className="text-sm font-semibold">By award level</h3>
            <ul className="flex flex-wrap gap-1.5">
              {levels.map(([name, n]) => (
                <li key={name}>
                  <Badge variant="secondary">
                    {name}: {n}
                  </Badge>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {invalid.length > 0 ? (
          <div className="space-y-2 lg:col-span-2">
            <h3 className="text-sm font-semibold">Invalid rows (not imported)</h3>
            <ul className="text-sm text-muted-foreground">
              {invalid.map(([reason, n]) => (
                <li key={reason}>
                  {reason}: {n}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function DecisionBadge({ item }: { item: ProgramSampleOut }) {
  if (item.decision === "accept") return <Badge variant="success">Accepted</Badge>;
  if (item.decision === "hold") return <Badge variant="warning">On hold</Badge>;
  return <Badge variant="muted">Not reviewed</Badge>;
}

function ProgramReviewStep({ run }: { run: ProgramRunDetail }) {
  const queryClient = useQueryClient();
  const stepUp = useStepUp();
  const [holding, setHolding] = useState<ProgramSampleOut | null>(null);
  const review = useQuery({
    queryKey: qk.admin.programReview(run.id),
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/directory/program-imports/{run_id}/review", { params: { path: { run_id: run.id } } })),
  });
  const decide = useMutation({
    mutationFn: ({ unitid, decision, note }: { unitid: number; decision: "accept" | "hold"; note?: string }) =>
      stepUp.run(() =>
        unwrap(
          api.PUT("/api/v1/admin/directory/program-imports/{run_id}/review/{unitid}", {
            params: { path: { run_id: run.id, unitid } },
            body: { decision, note: note ?? null },
          }),
        ),
      ),
    onSuccess: async () => {
      setHolding(null);
      await queryClient.invalidateQueries({ queryKey: ["admin", "directory"] });
    },
  });
  const visibleError = decide.error && !isStepUpCancelled(decide.error) ? decide.error : null;
  if (review.isLoading) return <CardListSkeleton count={2} />;
  if (review.isError || !review.data) {
    return <AdminError error={review.error} onRetry={() => void review.refetch()} what="The review" />;
  }
  const data = review.data;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Review the validation sample</CardTitle>
        <CardDescription>
          Compare each institution&apos;s program list with an authoritative source (College Navigator&apos;s Programs/Majors
          section, or the institution&apos;s catalog) and record a decision. Hold anything unresolved: that institution&apos;s
          programs stay unpublished. {data.decided} of {data.total} decided · {data.accepted} accepted · {data.held} on hold.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {visibleError && !holding ? <FormError message={directoryErrorMessage(visibleError)} /> : null}
        <ul className="divide-y rounded-xl border">
          {data.items.map((item) => (
            <li key={item.unitid} className="flex flex-wrap items-start justify-between gap-3 p-3 text-sm">
              <div className="min-w-0 space-y-0.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{item.name}</span>
                  <DecisionBadge item={item} />
                </div>
                <p className="text-muted-foreground">
                  UNITID {item.unitid} · {item.programs} programs ({item.undergraduate} undergraduate) · {item.picked_as}
                </p>
                <a
                  href={`https://nces.ed.gov/collegenavigator/?id=${item.unitid}#programs`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-primary-ink hover:underline"
                >
                  College Navigator
                </a>
                {item.note ? <p>Note: {item.note}</p> : null}
              </div>
              <div className="flex gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="max-sm:h-11"
                  disabled={decide.isPending || item.decision === "accept"}
                  onClick={() => decide.mutate({ unitid: item.unitid, decision: "accept" })}
                  aria-label={`Accept ${item.name}`}
                >
                  Accept
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="max-sm:h-11"
                  disabled={decide.isPending || item.decision === "hold"}
                  onClick={() => setHolding(item)}
                  aria-label={`Hold ${item.name}`}
                >
                  Hold
                </Button>
              </div>
            </li>
          ))}
        </ul>
        {holding ? (
          <ReasonDialog
            open
            onOpenChange={(open) => !open && setHolding(null)}
            title={`Hold ${holding.name ?? holding.unitid}`}
            description="Say what is unresolved. This institution's programs stay unpublished."
            confirmLabel="Hold"
            pending={decide.isPending}
            error={visibleError}
            onConfirm={(note) => decide.mutate({ unitid: holding.unitid, decision: "hold", note })}
          />
        ) : null}
        {stepUp.dialog}
      </CardContent>
    </Card>
  );
}

function ProgramPublishStep({ run, onDone }: { run: ProgramRunDetail; onDone: () => void }) {
  const preview = useQuery({
    queryKey: qk.admin.programPreview(run.id),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/admin/directory/program-imports/{run_id}/publication-preview", { params: { path: { run_id: run.id } } }),
      ),
  });
  if (preview.isLoading) return <CardListSkeleton count={1} />;
  if (preview.isError || !preview.data) {
    return <AdminError error={preview.error} onRetry={() => void preview.refetch()} what="The publication preview" />;
  }
  const p = preview.data;
  return (
    <ConfirmedStep
      run={run}
      title="Publish"
      description={
        <>
          {p.would_publish} program records at {p.institutions} institutions would appear on university pages and in the
          major filter. {p.held_institutions} held institution{p.held_institutions === 1 ? "" : "s"} stay unpublished. The
          same institutions&apos; programs from older releases are withdrawn, never edited.
          {!p.review_complete ? " Record a decision for every sampled institution first." : ""}
        </>
      }
      action={`Publish ${p.would_publish} programs`}
      disabled={p.would_publish === 0 || !p.review_complete}
      onDone={(result) => {
        toast.success(`Published ${(result as { counts: { published: number } }).counts.published} programs.`);
        onDone();
      }}
      perform={() =>
        unwrap(
          api.POST("/api/v1/admin/directory/program-imports/{run_id}/publish", {
            params: { path: { run_id: run.id } },
            body: { confirm: run.release, preview_token: p.preview_token },
          }),
        )
      }
    />
  );
}

export function ProgramImportDetail({ runId }: { runId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const detail = useQuery({
    queryKey: qk.admin.programImport(runId),
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/directory/program-imports/{run_id}", { params: { path: { run_id: runId } } })),
  });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["admin", "directory"] });
  if (detail.isLoading) return <CardListSkeleton count={3} />;
  if (detail.isError || !detail.data) {
    return <AdminError error={detail.error} onRetry={() => void detail.refetch()} what="This program import" />;
  }
  const run = detail.data;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">{run.release}</h2>
        <RunStatusBadge status={run.status} />
        <span className="text-sm text-muted-foreground">Started {formatDate(run.started_at)}</span>
      </div>
      {!run.dry_run ? (
        <dl className="grid gap-3 text-sm sm:grid-cols-3">
          {(
            [
              ["Drafts", run.drafts],
              ["Published", run.published],
              ["Withdrawn", run.withdrawn],
            ] as const
          ).map(([term, value]) => (
            <div key={term} className="rounded-xl border bg-card p-3">
              <dt className="text-muted-foreground">{term}</dt>
              <dd className="text-lg font-semibold tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <ProgramReportCard run={run} />
      {run.status === "dry_run" ? (
        <ConfirmedStep
          run={run}
          title="Apply this import"
          description="Choose the same file you previewed. Programs arrive as unpublished drafts. If the file or the directory changed since the preview, nothing happens."
          action="Apply"
          needsFile
          onDone={(result) => {
            toast.success("Import applied. Nothing is published yet.");
            refresh();
            router.push(`/admin/directory/programs/${(result as ImportJobOut).result_run_id}`);
          }}
          perform={async ({ file }) =>
            waitForJob(
              (await uploadTo(
                "/api/v1/admin/directory/program-imports/{run_id}/apply",
                file!,
                { confirm: run.release },
                run.id,
              )) as ImportJobOut,
            )
          }
        />
      ) : null}
      {run.status === "applied" ? (
        <>
          {run.drafts > 0 ? (
            <>
              <Alert>
                <AlertTitle>Review before publishing</AlertTitle>
                <AlertDescription>
                  Record a decision for every sampled institution below, then publish. Nothing is visible to members until
                  then.
                </AlertDescription>
              </Alert>
              <ProgramReviewStep run={run} />
              <ProgramPublishStep run={run} onDone={refresh} />
              <ConfirmedStep
                run={run}
                title="Roll back"
                description="Deletes this import's unpublished drafts. Refused once anything from it is published."
                action="Roll back"
                destructive
                onDone={() => {
                  toast.success("Import rolled back.");
                  refresh();
                }}
                perform={async () =>
                  waitForJob(
                    await unwrap(
                      api.POST("/api/v1/admin/directory/program-imports/{run_id}/rollback", {
                        params: { path: { run_id: run.id } },
                        body: { confirm: run.release },
                      }),
                    ),
                  )
                }
              />
            </>
          ) : null}
          {run.published > 0 ? (
            <ConfirmedStep
              run={run}
              title="Withdraw"
              description="Hides this import's programs from university pages and the major filter. They're kept, never deleted."
              action="Withdraw"
              destructive
              onDone={() => {
                toast.success("Programs withdrawn.");
                refresh();
              }}
              perform={() =>
                unwrap(
                  api.POST("/api/v1/admin/directory/program-imports/{run_id}/withdraw", {
                    params: { path: { run_id: run.id } },
                    body: { confirm: run.release },
                  }),
                )
              }
            />
          ) : null}
        </>
      ) : null}
    </div>
  );
}
