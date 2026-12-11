"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { AdminError } from "@/components/admin/admin-ui";
import {
  directoryErrorMessage,
  matchesRelease,
  RunStatusBadge,
  uploadTo,
  waitForJob,
} from "@/components/admin/directory/directory-ui";
import { ReasonDialog } from "@/components/admin/domains/domain-forms";
import { isStepUpCancelled, useStepUp } from "@/components/admin/domains/step-up";
import { FormError } from "@/components/shared/form-error";
import { CardListSkeleton } from "@/components/shared/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ImportJobOut, ImportRunDetail, SampleDecisionOut } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

type Report = {
  scope?: { in_scope?: number; excluded?: number; invalid?: number; excluded_by_reason?: Record<string, number> };
  changes?: { insert?: number; update?: number; unchanged?: number; closed?: unknown[]; merged?: unknown[]; renamed?: unknown[] };
  groups?: {
    new?: number;
    district_candidates_count?: number;
    district_candidates_for_review?: { name: string; system_code: string }[];
  };
  conflicts?: { count?: number; items?: Record<string, unknown>[] };
  invalid?: { count?: number };
  email_domains?: { candidate_hosts?: number; approved_by_import?: number; hosts_shared_by_several_institutions?: number };
  validation_sample?: unknown[];
};

export function Fact({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b py-2 last:border-b-0">
      <dt className="text-muted-foreground">{term}</dt>
      <dd className="text-right font-medium tabular-nums">{children}</dd>
    </div>
  );
}

function ReportCard({ run }: { run: ImportRunDetail }) {
  const report = run.report as Report;
  const excluded = Object.entries(report.scope?.excluded_by_reason ?? {}).sort((a, b) => b[1] - a[1]);
  const districts = report.groups?.district_candidates_for_review ?? [];
  const conflicts = report.conflicts?.items ?? [];
  return (
    <Card>
      <CardHeader>
        <CardTitle>{run.dry_run ? "What this import would do" : "What this import did"}</CardTitle>
        <CardDescription>
          {run.file_name} · {run.row_count} rows · SHA-256 {run.file_sha256.slice(0, 12)}…
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6 text-sm lg:grid-cols-2">
        <dl>
          <Fact term="In scope">{report.scope?.in_scope ?? 0}</Fact>
          <Fact term="Excluded">{report.scope?.excluded ?? 0}</Fact>
          <Fact term="Invalid rows">{report.invalid?.count ?? 0}</Fact>
          <Fact term="New institutions">{report.changes?.insert ?? 0}</Fact>
          <Fact term="Updated">{report.changes?.update ?? 0}</Fact>
          <Fact term="Unchanged">{report.changes?.unchanged ?? 0}</Fact>
          <Fact term="Closed or merged">{(report.changes?.closed?.length ?? 0) + (report.changes?.merged?.length ?? 0)}</Fact>
          <Fact term="Conflicts to review">{report.conflicts?.count ?? 0}</Fact>
          <Fact term="Email domain candidates">{report.email_domains?.candidate_hosts ?? 0}</Fact>
          <Fact term="Domains approved by the import">{report.email_domains?.approved_by_import ?? 0}</Fact>
        </dl>
        <div className="space-y-4">
          {excluded.length ? (
            <div>
              <h3 className="mb-1 font-medium">Excluded, by reason</h3>
              <ul className="space-y-1 text-muted-foreground">
                {excluded.map(([reason, count]) => (
                  <li key={reason}>
                    {count} · {reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {districts.length ? (
            <div>
              <h3 className="mb-1 font-medium">Possible districts ({report.groups?.district_candidates_count ?? districts.length})</h3>
              <p className="mb-1 text-muted-foreground">
                Only the name suggests a district. Nothing is classified until an administrator does it in{" "}
                <Link href="/admin/domains/groups" className="text-primary-ink hover:underline">
                  Groups
                </Link>
                .
              </p>
              <ul className="space-y-1 text-muted-foreground">
                {districts.map((d) => (
                  <li key={d.system_code}>
                    {d.name} · IPEDS {d.system_code}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {conflicts.length ? (
            <div>
              <h3 className="mb-1 font-medium">Conflicts</h3>
              <ul className="space-y-1 text-muted-foreground">
                {conflicts.slice(0, 20).map((c, index) => (
                  <li key={index}>{Object.entries(c).map(([k, v]) => `${k}: ${String(v)}`).join(" · ")}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}

/** A step that repeats the release name, and (for apply) the same file. Runs behind step-up. */
export function ConfirmedStep({
  run,
  title,
  description,
  action,
  needsFile = false,
  destructive = false,
  disabled = false,
  onDone,
  perform,
}: {
  run: { release: string };
  title: string;
  description: ReactNode;
  action: string;
  needsFile?: boolean;
  destructive?: boolean;
  disabled?: boolean;
  onDone: (result: unknown) => void;
  perform: (input: { file: File | null }) => Promise<unknown>;
}) {
  const id = useId();
  const stepUp = useStepUp();
  const [typed, setTyped] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const step = useMutation({
    mutationFn: () => stepUp.run(() => perform({ file })),
    onSuccess: (result) => {
      setTyped("");
      onDone(result);
    },
  });
  const ready = matchesRelease(typed, run.release) && (!needsFile || file !== null) && !disabled;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (ready) step.mutate();
          }}
        >
          {step.error && !isStepUpCancelled(step.error) ? <FormError message={directoryErrorMessage(step.error)} /> : null}
          <div className="grid gap-4 sm:grid-cols-2">
            {needsFile ? (
              <Field>
                <FieldLabel htmlFor={`${id}-file`}>File</FieldLabel>
                <Input id={`${id}-file`} type="file" accept=".zip,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              </Field>
            ) : null}
            <Field>
              <FieldLabel htmlFor={`${id}-confirm`}>Type {run.release} to confirm</FieldLabel>
              <Input id={`${id}-confirm`} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
              <FieldDescription>You&apos;ll confirm with your passkey.</FieldDescription>
            </Field>
          </div>
          <Button type="submit" variant={destructive ? "destructive" : "default"} disabled={!ready || step.isPending} className="max-sm:h-11">
            {step.isPending ? <Spinner /> : null} {action}
          </Button>
        </form>
        {stepUp.dialog}
      </CardContent>
    </Card>
  );
}

function PublishStep({ run, onDone }: { run: ImportRunDetail; onDone: () => void }) {
  const preview = useQuery({
    queryKey: qk.admin.directoryPreview(run.id),
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/directory/imports/{run_id}/publication-preview", { params: { path: { run_id: run.id } } })),
  });
  if (preview.isLoading) return <CardListSkeleton count={1} />;
  if (preview.isError || !preview.data) {
    return <AdminError error={preview.error} onRetry={() => void preview.refetch()} what="The publication preview" />;
  }
  const { would_publish: count, held, blocked, review_complete: reviewed, preview_token: token } = preview.data;
  return (
    <ConfirmedStep
      run={run}
      title="Publish"
      description={
        <>
          {count} draft institution{count === 1 ? "" : "s"} would become visible in the directory. {held} on hold and{" "}
          {blocked} not yet publishable stay as they are. If anything changes before you confirm, nothing is published and
          you review the new numbers. Publishing never approves an email domain.
        </>
      }
      action={`Publish ${count} institution${count === 1 ? "" : "s"}`}
      disabled={count === 0 || blocked > 0 || !reviewed}
      onDone={(result) => {
        toast.success(`Published ${(result as { published: number }).published} institutions.`);
        onDone();
      }}
      perform={() =>
        unwrap(
          api.POST("/api/v1/admin/directory/imports/{run_id}/publish", {
            params: { path: { run_id: run.id } },
            body: { confirm: run.release, preview_token: token },
          }),
        )
      }
    />
  );
}

function DecisionBadge({ item }: { item: SampleDecisionOut }) {
  if (item.decision === "accept") return <Badge variant="success">Accepted</Badge>;
  if (item.decision === "hold") return <Badge variant="warning">On hold</Badge>;
  return <Badge variant="muted">Not reviewed</Badge>;
}

/** One decision per sampled institution, recorded in the signed-in administrator's name. */
function ReviewStep({ run }: { run: ImportRunDetail }) {
  const queryClient = useQueryClient();
  const stepUp = useStepUp();
  const [holding, setHolding] = useState<SampleDecisionOut | null>(null);
  const review = useQuery({
    queryKey: qk.admin.directoryReview(run.id),
    queryFn: () => unwrap(api.GET("/api/v1/admin/directory/imports/{run_id}/review", { params: { path: { run_id: run.id } } })),
  });
  const decide = useMutation({
    mutationFn: ({ unitid, decision, note }: { unitid: number; decision: "accept" | "hold"; note?: string }) =>
      stepUp.run(() =>
        unwrap(
          api.PUT("/api/v1/admin/directory/imports/{run_id}/review/{unitid}", {
            params: { path: { run_id: run.id, unitid } },
            body: { decision, note: note ?? null },
          }),
        ),
      ),
    // Stay pending until the refreshed review is in: otherwise the decided row's button is
    // briefly enabled again with the old data, inviting a second click.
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
          Check each institution against an authoritative source (College Navigator, College Scorecard, the institution)
          and record a decision. Hold anything unresolved: it stays unpublished. {data.decided} of {data.total} decided ·{" "}
          {data.accepted} accepted · {data.held} on hold.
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
                  {[`UNITID ${item.unitid}`, [item.city, item.state].filter(Boolean).join(", "), item.sector, item.picked_as]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <p className="break-all text-muted-foreground">
                  {item.website ?? "No website listed"} ·{" "}
                  <a
                    href={`https://nces.ed.gov/collegenavigator/?id=${item.unitid}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary-ink hover:underline"
                  >
                    College Navigator
                  </a>
                </p>
                {item.note ? <p>Note: {item.note}</p> : null}
                {item.decided_at ? (
                  <p className="text-muted-foreground">Decided {formatDate(item.decided_at, { timeZone: "UTC" })}</p>
                ) : null}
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
            title={`Hold ${holding.name}`}
            description="Say what is unresolved. The institution is placed on hold and stays unpublished until the hold is released and it is reviewed again."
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

export function ImportDetail({ runId }: { runId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const detail = useQuery({
    queryKey: qk.admin.directoryImport(runId),
    queryFn: () => unwrap(api.GET("/api/v1/admin/directory/imports/{run_id}", { params: { path: { run_id: runId } } })),
  });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["admin", "directory"] });
  if (detail.isLoading) return <CardListSkeleton count={3} />;
  if (detail.isError || !detail.data) {
    return <AdminError error={detail.error} onRetry={() => void detail.refetch()} what="This import" />;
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
        <dl className="grid gap-3 text-sm sm:grid-cols-4">
          {(
            [
              ["Institutions", run.institutions],
              ["Validated", run.validated],
              ["Published", run.published],
              ["On hold", run.held],
            ] as const
          ).map(([term, value]) => (
            <div key={term} className="rounded-xl border bg-card p-3">
              <dt className="text-muted-foreground">{term}</dt>
              <dd className="text-lg font-semibold tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <ReportCard run={run} />
      {run.status === "dry_run" ? (
        <ConfirmedStep
          run={run}
          title="Apply this import"
          description="Choose the same file you previewed. New institutions arrive as unpublished drafts and email domains as unreviewed candidates. If the file or the directory changed since the preview, nothing happens."
          action="Apply"
          needsFile
          onDone={(result) => {
            toast.success("Import applied. Nothing is published yet.");
            refresh();
            router.push(`/admin/directory/imports/${(result as ImportJobOut).result_run_id}`);
          }}
          perform={async ({ file }) =>
            waitForJob(
              (await uploadTo("/api/v1/admin/directory/imports/{run_id}/apply", file!, { confirm: run.release }, run.id)) as ImportJobOut,
            )
          }
        />
      ) : null}
      {run.status === "applied" ? (
        <>
          <Alert>
            <AlertTitle>Review before publishing</AlertTitle>
            <AlertDescription>
              <span>
                Record a decision for every sampled institution below, then validate. Held institutions are never
                published. You can also{" "}
                <Link href={`/admin/directory/institutions?run=${run.id}`} className="text-primary-ink hover:underline">
                  review every institution from this import
                </Link>
                .
              </span>
            </AlertDescription>
          </Alert>
          <ReviewStep run={run} />
          <ConfirmedStep
            run={run}
            title="Validate the release"
            description="Possible once every sampled institution has a decision and every held one is still on hold. This records that the release was checked; it publishes nothing."
            action="Validate"
            onDone={(result) => {
              toast.success(`Validated ${(result as { validated: number }).validated} institutions.`);
              refresh();
            }}
            perform={() =>
              unwrap(
                api.POST("/api/v1/admin/directory/imports/{run_id}/validate", {
                  params: { path: { run_id: run.id } },
                  body: { confirm: run.release },
                }),
              )
            }
          />
          <PublishStep run={run} onDone={refresh} />
          <ConfirmedStep
            run={run}
            title="Roll back"
            description="Withdraws the institutions this import added and restores what it changed. Refused if anything changed since; never deletes an institution or anything someone reviewed."
            action="Roll back"
            destructive
            onDone={() => {
              toast.success("Import rolled back.");
              refresh();
            }}
            perform={async () =>
              waitForJob(
                await unwrap(
                  api.POST("/api/v1/admin/directory/imports/{run_id}/rollback", {
                    params: { path: { run_id: run.id } },
                    body: { confirm: run.release },
                  }),
                ),
              )
            }
          />
        </>
      ) : null}
    </div>
  );
}
