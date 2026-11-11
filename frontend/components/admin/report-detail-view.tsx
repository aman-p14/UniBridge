"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";

import { ActionList, AdminError, ReportStatusBadge, StaffUserLine } from "@/components/admin/admin-ui";
import { ModerationActionForm } from "@/components/admin/moderation-forms";
import { FormError } from "@/components/shared/form-error";
import { RelativeTime } from "@/components/shared/relative-time";
import { CardListSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldLabel } from "@/components/ui/field";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { ContentActionType, ReportDetail } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { label, REPORT_REASON_LABELS, ROLE_LABELS } from "@/lib/labels";

const ACTIVE = new Set(["open", "in_review"]);

function Row({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-1 gap-1 sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-4">
      <dt className="text-sm text-muted-foreground">{term}</dt>
      <dd className="min-w-0 text-sm">{children}</dd>
    </div>
  );
}

/**
 * Message reports (D30): the detail never carries message text. Admins can read the reported
 * messages, and only those, after stating why; each reading goes into the audit log.
 */
function MessageEvidencePanel({ report, isAdmin }: { report: ReportDetail; isAdmin: boolean }) {
  const id = useId();
  const [reason, setReason] = useState("");
  const count = Number(report.evidence?.message_count ?? 0);
  const captured = typeof report.evidence?.captured_at === "string" ? report.evidence.captured_at : null;
  const read = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/reports/{report_id}/evidence", {
          params: { path: { report_id: report.id } },
          body: { reason: reason.trim() },
        }),
      ),
  });
  const summary = (
    <p className="text-sm">
      {count === 1 ? "1 reported message" : `${count} reported messages`}
      {captured ? `, captured ${formatDate(captured, { dateStyle: "medium", timeStyle: "short" })}` : ""}. Only the messages
      the reporter chose to share are stored; the rest of the conversation is never available to staff.
    </p>
  );
  if (report.evidence?.purged) return <p className="text-sm text-muted-foreground">The message evidence was purged.</p>;
  if (!isAdmin) {
    return (
      <div className="space-y-2">
        {summary}
        <p className="text-sm text-muted-foreground">
          Only admins can read reported messages, and each reading is logged with a reason. Ask an admin to review the
          messages, or decide from the reporter&apos;s details and the account history.
        </p>
      </div>
    );
  }
  if (read.data) {
    return (
      <div className="space-y-3">
        <ol aria-label="Reported messages" className="space-y-2">
          {read.data.messages.map((message) => (
            <li key={message.id} className="rounded-lg border bg-muted/40 p-3 text-sm">
              <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{message.body}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {read.data.reported_member_name ?? "Reported member"} ·{" "}
                {formatDate(message.sent_at, { dateStyle: "medium", timeStyle: "short" })}
              </p>
            </li>
          ))}
        </ol>
        <p className="text-xs text-muted-foreground">This reading was recorded in the audit log.</p>
      </div>
    );
  }
  return (
    <form
      className="space-y-3"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        if (reason.trim().length >= 3) read.mutate();
      }}
    >
      {summary}
      <Field>
        <FieldLabel htmlFor={`${id}-reason`}>Why do you need to read them?</FieldLabel>
        <Textarea
          id={`${id}-reason`}
          value={reason}
          maxLength={1000}
          rows={2}
          placeholder="e.g. Reviewing the harassment claim in this report"
          onChange={(event) => setReason(event.target.value)}
        />
      </Field>
      <FormError message={read.isError ? errorMessage(read.error) : undefined} />
      <Button type="submit" variant="outline" disabled={read.isPending || reason.trim().length < 3}>
        {read.isPending ? <Spinner /> : null}
        Read the reported messages
      </Button>
    </form>
  );
}

const PURGED_NOTE = "The snapshot was deleted after the retention period (12 months after the report closed).";

const TARGET_LABELS: Record<string, string> = {
  user: "Account and profile",
  conversation: "Private messages",
  question: "Public question",
  answer: "Public answer",
};

/** Hide, remove or restore the reported post (works after the report is closed too). */
function ContentActions({ report }: { report: ReportDetail }) {
  const id = useId();
  const queryClient = useQueryClient();
  const content = report.content;
  const [action, setAction] = useState<ContentActionType | null>(null);
  const [reason, setReason] = useState("");
  const act = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/content/{content_type}/{content_id}/actions", {
          params: { path: { content_type: content!.content_type, content_id: content!.id } },
          body: { action: action!, reason: reason.trim(), report_id: report.id },
        }),
      ),
    onSuccess: () => {
      toast.success(action === "restore" ? "Post restored." : action === "hide" ? "Post hidden." : "Post removed.");
      setAction(null);
      setReason("");
      void queryClient.invalidateQueries({ queryKey: qk.admin.all });
    },
  });
  if (!content || content.deleted) return null;
  const choices: ContentActionType[] = content.status === "visible" ? ["hide", "remove"] : ["restore"];
  return (
    <div className="space-y-3 border-t pt-4">
      <div className="flex flex-wrap gap-2">
        {choices.map((choice) => (
          <Button key={choice} type="button" size="sm" variant={choice === "restore" ? "default" : "outline"} onClick={() => setAction(choice)}>
            {choice === "hide" ? "Hide post" : choice === "remove" ? "Remove post" : "Restore post"}
          </Button>
        ))}
      </div>
      {action ? (
        <form
          className="space-y-2"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            if (reason.trim().length >= 3) act.mutate();
          }}
        >
          <Field>
            <FieldLabel htmlFor={`${id}-reason`}>Reason for {action === "restore" ? "restoring" : action === "hide" ? "hiding" : "removing"} (staff only)</FieldLabel>
            <Textarea id={`${id}-reason`} value={reason} maxLength={1000} rows={2} onChange={(event) => setReason(event.target.value)} />
          </Field>
          <FormError message={act.isError ? errorMessage(act.error) : undefined} />
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={act.isPending || reason.trim().length < 3}>
              {act.isPending ? <Spinner /> : null}
              Confirm
            </Button>
            <Button type="button" size="sm" variant="ghost" disabled={act.isPending} onClick={() => setAction(null)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : null}
    </div>
  );
}

function PostEvidence({ report }: { report: ReportDetail }) {
  const evidence = (report.evidence ?? {}) as {
    question?: { title?: string; body?: string; university?: string | null };
    answer?: { body?: string; question_title?: string };
    captured_at?: string;
  };
  const content = report.content;
  const link = content
    ? content.content_type === "answer"
      ? `/questions/${content.question_id}#answer-${content.id}`
      : `/questions/${content.question_id}`
    : null;
  const state = !content
    ? "No longer exists"
    : content.deleted
      ? "Deleted by its author"
      : content.status === "visible"
        ? "Visible"
        : content.status === "hidden"
          ? "Hidden by moderators"
          : "Removed by moderators";
  return (
    <div className="space-y-3">
      <div className="space-y-2 rounded-lg border bg-muted/40 p-3 text-sm">
        {evidence.question ? (
          <>
            <p className="font-medium [overflow-wrap:anywhere]">{evidence.question.title}</p>
            <p className="whitespace-pre-line text-pretty [overflow-wrap:anywhere]">{evidence.question.body}</p>
            {evidence.question.university ? <p className="text-xs text-muted-foreground">{evidence.question.university}</p> : null}
          </>
        ) : evidence.answer ? (
          <>
            <p className="text-xs text-muted-foreground">Answer to: {evidence.answer.question_title}</p>
            <p className="whitespace-pre-line text-pretty [overflow-wrap:anywhere]">{evidence.answer.body}</p>
          </>
        ) : (
          <p className="text-muted-foreground">{report.evidence?.purged ? PURGED_NOTE : "No snapshot was stored."}</p>
        )}
        {evidence.captured_at ? (
          <p className="text-xs text-muted-foreground">Captured {formatDate(evidence.captured_at, { dateStyle: "medium", timeStyle: "short" })}</p>
        ) : null}
      </div>
      <p className="text-sm">
        <span className="text-muted-foreground">Current state: </span>
        {state}
        {content?.is_accepted ? " · accepted answer" : ""}
        {link && content && !content.deleted && content.status === "visible" ? (
          <>
            {" · "}
            <Link href={link} className="text-primary-ink hover:underline">
              Open the post
            </Link>
          </>
        ) : null}
      </p>
      <ContentActions report={report} />
    </div>
  );
}

function Evidence({ report }: { report: ReportDetail }) {
  const profile = (report.evidence?.profile ?? null) as { display_name?: string; headline?: string | null; bio?: string | null } | null;
  if (report.evidence?.purged) return <p className="text-sm text-muted-foreground">{PURGED_NOTE}</p>;
  if (!profile) return <p className="text-sm text-muted-foreground">No snapshot was stored.</p>;
  const captured = typeof report.evidence?.captured_at === "string" ? report.evidence.captured_at : null;
  return (
    <div className="space-y-2 rounded-lg border bg-muted/40 p-3 text-sm">
      <p>
        <span className="text-muted-foreground">Name: </span>
        {profile.display_name || "—"}
      </p>
      <p>
        <span className="text-muted-foreground">Headline: </span>
        {profile.headline || "—"}
      </p>
      <div>
        <p className="text-muted-foreground">Bio:</p>
        <p className="whitespace-pre-line text-pretty">{profile.bio || "—"}</p>
      </div>
      {captured ? <p className="text-xs text-muted-foreground">Captured {formatDate(captured, { dateStyle: "medium", timeStyle: "short" })}</p> : null}
    </div>
  );
}

function Notes({ report }: { report: ReportDetail }) {
  const notes = report.notes ?? [];
  const id = useId();
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");
  const add = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/admin/reports/{report_id}/notes", { params: { path: { report_id: report.id } }, body: { body: body.trim() } })),
    onSuccess: () => {
      setBody("");
      toast.success("Note added.");
      void queryClient.invalidateQueries({ queryKey: qk.admin.report(report.id) });
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (body.trim()) add.mutate();
  }
  return (
    <div className="space-y-4">
      {notes.length === 0 ? (
        <p className="text-sm text-muted-foreground">No notes yet.</p>
      ) : (
        <ul className="space-y-3">
          {notes.map((note) => (
            <li key={note.id} className="rounded-lg border p-3">
              <p className="text-sm whitespace-pre-line text-pretty">{note.body}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {note.author.display_name ?? "Deleted staff account"}
                {note.author.role ? ` (${label(ROLE_LABELS, note.author.role)})` : ""} · <RelativeTime value={note.created_at} />
              </p>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit} className="space-y-2">
        <Field>
          <FieldLabel htmlFor={`${id}-note`}>Add a note</FieldLabel>
          <Textarea id={`${id}-note`} value={body} maxLength={2000} rows={3} onChange={(event) => setBody(event.target.value)} />
        </Field>
        <FormError message={add.isError ? errorMessage(add.error) : undefined} />
        <Button type="submit" variant="outline" disabled={add.isPending || !body.trim()}>
          {add.isPending ? <Spinner /> : null}
          Add note
        </Button>
        <p className="text-xs text-muted-foreground">Notes are visible to staff only and can&apos;t be edited or deleted.</p>
      </form>
    </div>
  );
}

function ReviewToggle({ report }: { report: ReportDetail }) {
  const queryClient = useQueryClient();
  const next = report.status === "in_review" ? "open" : "in_review";
  const change = useMutation({
    mutationFn: () =>
      unwrap(api.PATCH("/api/v1/admin/reports/{report_id}", { params: { path: { report_id: report.id } }, body: { status: next } })),
    onSuccess: () => {
      toast.success(next === "in_review" ? "Marked as in review." : "Released back to the queue.");
      void queryClient.invalidateQueries({ queryKey: qk.admin.all });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  return (
    <Button variant="outline" size="sm" disabled={change.isPending} onClick={() => change.mutate()}>
      {change.isPending ? <Spinner /> : null}
      {next === "in_review" ? "Start review" : "Release to queue"}
    </Button>
  );
}

/** `/admin/reports/[id]`. Each load is recorded in the audit log by the API. */
export function ReportDetailView({ reportId }: { reportId: string }) {
  const { data: me } = useMe();
  const report = useQuery({
    queryKey: qk.admin.report(reportId),
    queryFn: () => unwrap(api.GET("/api/v1/admin/reports/{report_id}", { params: { path: { report_id: reportId } } })),
  });
  const back = (
    <Button variant="ghost" size="sm" asChild className="-ml-2">
      <Link href="/admin/reports">
        <ArrowLeft /> Reports
      </Link>
    </Button>
  );
  if (report.isLoading) {
    return (
      <div className="space-y-4">
        {back}
        <CardListSkeleton count={2} />
      </div>
    );
  }
  if (report.isError || !report.data) {
    return (
      <div className="space-y-4">
        {back}
        <AdminError error={report.error} onRetry={() => void report.refetch()} what="This report" />
      </div>
    );
  }
  const data = report.data;
  const open = ACTIVE.has(data.status);
  return (
    <div className="space-y-6">
      {back}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="flex flex-wrap items-center gap-2 text-xl font-semibold">
          {label(REPORT_REASON_LABELS, data.reason)}
          <ReportStatusBadge status={data.status} />
        </h2>
        {open ? <ReviewToggle report={data} /> : null}
      </div>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="min-w-0 space-y-6">
          <Card>
            <CardHeader>
              <CardTitle as="h3">Report</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="space-y-3">
                <Row term={data.target_type === "question" || data.target_type === "answer" ? "Post author" : "Reported account"}>
                  <StaffUserLine user={data.target_user} />
                </Row>
                <Row term="What was reported">{TARGET_LABELS[data.target_type] ?? data.target_type}</Row>
                <Row term="Reported by">
                  <StaffUserLine user={data.reporter} />
                </Row>
                <Row term="Submitted">{formatDate(data.created_at, { dateStyle: "medium", timeStyle: "short" })}</Row>
                <Row term="Reporter's details">
                  {data.details ? <span className="whitespace-pre-line text-pretty">{data.details}</span> : <span className="text-muted-foreground">None given</span>}
                </Row>
                <Row term="Reports on this account">
                  {data.target_open_reports} open of {data.target_total_reports} in total{" "}
                  {data.target_user && !data.target_user.deleted ? (
                    <Link href={`/admin/users/${data.target_user.id}`} className="text-primary-ink hover:underline">
                      (account history)
                    </Link>
                  ) : null}
                </Row>
                {!open ? (
                  <Row term="Decision">
                    <span className="whitespace-pre-line">{data.resolution_note}</span>
                    <span className="block text-xs text-muted-foreground">
                      {data.resolved_by?.display_name ?? "Staff"}
                      {data.resolved_at ? ` · ${formatDate(data.resolved_at, { dateStyle: "medium", timeStyle: "short" })}` : ""}
                    </span>
                  </Row>
                ) : null}
              </dl>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle as="h3">Evidence</CardTitle>
              <CardDescription>
                {data.target_type === "conversation"
                  ? "Messages the reporter chose to share, as they were when the report was submitted."
                  : data.target_type === "question" || data.target_type === "answer"
                    ? "The post as it was when the report was submitted, and its current state."
                  : "The reported profile as it was when the report was submitted."}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {data.target_type === "conversation" ? (
                <MessageEvidencePanel report={data} isAdmin={me?.role === "admin"} />
              ) : data.target_type === "question" || data.target_type === "answer" ? (
                <PostEvidence report={data} />
              ) : (
                <Evidence report={data} />
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle as="h3">Notes</CardTitle>
            </CardHeader>
            <CardContent>
              <Notes report={data} />
            </CardContent>
          </Card>
        </div>
        <div className="min-w-0 space-y-6">
          <Card>
            <CardHeader>
              <CardTitle as="h3">{open ? "Decide" : "Closed"}</CardTitle>
              <CardDescription>
                {open
                  ? "Reports never act on their own: you decide. Every decision is recorded with your name."
                  : "This report has a decision. Further account actions can be taken from the account's page."}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {open ? (
                <ModerationActionForm
                  mode="report"
                  reportId={data.id}
                  user={data.target_user}
                  isAdmin={me?.role === "admin"}
                  postReport={Boolean(data.content && !data.content.deleted && data.content.status === "visible")}
                />
              ) : (
                <ActionList actions={data.actions} />
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle as="h3">Account history</CardTitle>
              <CardDescription>Recent moderation actions on the reported account.</CardDescription>
            </CardHeader>
            <CardContent>
              <ActionList actions={data.target_history} />
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
