"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Inbox } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useId } from "react";

import { AdminError, ReportStatusBadge, StaffUserLine } from "@/components/admin/admin-ui";
import { Pagination } from "@/components/shared/pagination";
import { RelativeTime } from "@/components/shared/relative-time";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ReportReason, ReportStatus } from "@/lib/api/types";
import { label, REPORT_REASON_LABELS, REPORT_STATUS_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 20;
const ANY = "any";
/** "Active" = open + in review: the default work queue. */
const ACTIVE = "active";

function FilterSelect({
  label: text,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
}) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{text}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger id={id} className="h-9 w-full sm:w-52">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map(([optionValue, optionLabel]) => (
            <SelectItem key={optionValue} value={optionValue}>
              {optionLabel}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

/** `/admin/reports`: filter by status and reason, newest or oldest first, paged; all in the URL. */
export function ReportQueue() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const status = searchParams.get("status") ?? ACTIVE;
  const reason = searchParams.get("reason") ?? ANY;
  const order = searchParams.get("order") === "oldest" ? "oldest" : "newest";
  const offset = Math.max(0, Number(searchParams.get("offset")) || 0);
  const targetUserId = searchParams.get("target_user_id");

  function update(changes: Record<string, string | null>, keepOffset = false) {
    const params = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries(changes)) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    if (!keepOffset) params.delete("offset");
    const query = params.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  const statuses: ReportStatus[] = status === ACTIVE ? ["open", "in_review"] : status === ANY ? [] : [status as ReportStatus];
  const query = {
    status: statuses.length ? statuses : undefined,
    reason: reason === ANY ? undefined : [reason as ReportReason],
    order: order as "newest" | "oldest",
    target_user_id: targetUserId ?? undefined,
    limit: PAGE_SIZE,
    offset,
  };
  const reports = useQuery({
    queryKey: qk.admin.reports(query),
    queryFn: () => unwrap(api.GET("/api/v1/admin/reports", { params: { query } })),
    placeholderData: keepPreviousData,
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap">
        <FilterSelect
          label="Status"
          value={status}
          onChange={(value) => update({ status: value === ACTIVE ? null : value })}
          options={[[ACTIVE, "Open and in review"], [ANY, "All statuses"], ...Object.entries(REPORT_STATUS_LABELS)]}
        />
        <FilterSelect
          label="Reason"
          value={reason}
          onChange={(value) => update({ reason: value === ANY ? null : value })}
          options={[[ANY, "All reasons"], ...Object.entries(REPORT_REASON_LABELS)]}
        />
        <FilterSelect
          label="Sort"
          value={order}
          onChange={(value) => update({ order: value === "oldest" ? "oldest" : null })}
          options={[
            ["newest", "Newest first"],
            ["oldest", "Oldest first"],
          ]}
        />
      </div>
      {targetUserId ? (
        <p className="flex flex-wrap items-center gap-2 text-sm">
          Showing reports about one account.
          <Button variant="link" size="sm" className="h-auto p-0" onClick={() => update({ target_user_id: null })}>
            Show all accounts
          </Button>
        </p>
      ) : null}
      {reports.isLoading ? (
        <CardListSkeleton count={3} />
      ) : reports.isError || !reports.data ? (
        <AdminError error={reports.error} onRetry={() => void reports.refetch()} what="The report queue" />
      ) : reports.data.items.length === 0 ? (
        <EmptyState icon={Inbox} title="No reports match" description="Nothing to review with these filters." />
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {reports.data.total} report{reports.data.total === 1 ? "" : "s"}
          </p>
          <ul className={cn("space-y-3 transition-opacity", reports.isPlaceholderData && "opacity-60")} aria-busy={reports.isFetching}>
            {reports.data.items.map((report) => (
              <li key={report.id} className="rounded-xl border bg-card p-4 shadow-xs">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 space-y-2">
                    <p className="flex flex-wrap items-center gap-2">
                      <Link href={`/admin/reports/${report.id}`} className="font-heading font-semibold hover:text-primary-ink hover:underline">
                        {label(REPORT_REASON_LABELS, report.reason)}
                      </Link>
                      <ReportStatusBadge status={report.status} />
                      {report.target_type === "conversation" ? <Badge variant="muted">Messages</Badge> : null}
                      {report.target_type === "question" ? <Badge variant="muted">Question</Badge> : null}
                      {report.target_type === "answer" ? <Badge variant="muted">Answer</Badge> : null}
                    </p>
                    <p className="text-sm">
                      <span className="text-muted-foreground">Reported account: </span>
                      <StaffUserLine user={report.target_user} link={false} />
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Submitted <RelativeTime value={report.created_at} />
                      {report.note_count ? ` · ${report.note_count} note${report.note_count === 1 ? "" : "s"}` : ""}
                    </p>
                  </div>
                  <Link
                    href={`/admin/reports/${report.id}`}
                    className="shrink-0 text-sm font-medium text-primary-ink hover:underline"
                  >
                    Review<span className="sr-only"> report: {label(REPORT_REASON_LABELS, report.reason)}</span>
                  </Link>
                </div>
              </li>
            ))}
          </ul>
          <Pagination
            total={reports.data.total}
            limit={reports.data.limit}
            offset={reports.data.offset}
            onChange={(next) => update({ offset: next ? String(next) : null }, true)}
          />
        </div>
      )}
    </div>
  );
}
