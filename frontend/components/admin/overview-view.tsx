"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { ActionList, AdminError } from "@/components/admin/admin-ui";
import { CardListSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";

function Stat({ label, value, href }: { label: string; value: number; href?: string }) {
  const body = (
    <>
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="font-heading text-3xl font-semibold tabular-nums">{value}</p>
    </>
  );
  return (
    <li className="rounded-xl border bg-card p-4 shadow-xs">
      {href ? (
        <Link href={href} className="block space-y-1 rounded-md hover:text-primary-ink">
          {body}
        </Link>
      ) : (
        <div className="space-y-1">{body}</div>
      )}
    </li>
  );
}

/** `/admin`: live counts from the API and the latest moderation actions. */
export function ModerationOverviewView() {
  const overview = useQuery({
    queryKey: qk.admin.overview,
    queryFn: () => unwrap(api.GET("/api/v1/admin/overview")),
  });
  if (overview.isLoading) return <CardListSkeleton count={2} />;
  if (overview.isError || !overview.data) {
    return <AdminError error={overview.error} onRetry={() => void overview.refetch()} what="The overview" />;
  }
  const data = overview.data;
  return (
    <div className="space-y-6">
      <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label="Report counts">
        <Stat label="Open reports" value={data.open_reports} href="/admin/reports?status=open" />
        <Stat label="In review" value={data.in_review_reports} href="/admin/reports?status=in_review" />
        <Stat label="Closed in the last 7 days" value={data.resolved_last_7_days} />
        <Stat label="Actions in the last 7 days" value={data.actions_last_7_days} href="/admin/activity" />
      </ul>
      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-3">
          <div className="space-y-1.5">
            <CardTitle>Recent moderation actions</CardTitle>
            <CardDescription>The latest decisions by all staff.</CardDescription>
          </div>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/admin/activity">
              All activity <ArrowRight />
            </Link>
          </Button>
        </CardHeader>
        <CardContent>
          <ActionList actions={data.recent_actions} empty="No moderation actions yet." />
        </CardContent>
      </Card>
    </div>
  );
}
