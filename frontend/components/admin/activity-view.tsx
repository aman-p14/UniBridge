"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { ActionList, AdminError } from "@/components/admin/admin-ui";
import { Pagination } from "@/components/shared/pagination";
import { RelativeTime } from "@/components/shared/relative-time";
import { CardListSkeleton } from "@/components/shared/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import { label, ROLE_LABELS } from "@/lib/labels";

const PAGE_SIZE = 25;

function ModerationHistory() {
  const [offset, setOffset] = useState(0);
  const params = { limit: PAGE_SIZE, offset };
  const actions = useQuery({
    queryKey: qk.admin.actions(params),
    queryFn: () => unwrap(api.GET("/api/v1/admin/moderation/actions", { params: { query: params } })),
    placeholderData: keepPreviousData,
  });
  if (actions.isLoading) return <CardListSkeleton count={2} />;
  if (actions.isError || !actions.data) return <AdminError error={actions.error} onRetry={() => void actions.refetch()} what="The history" />;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Moderation history</CardTitle>
        <CardDescription>Every decision and account action, newest first. Entries can&apos;t be edited.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <ActionList actions={actions.data.items} empty="No moderation actions yet." />
        <Pagination total={actions.data.total} limit={actions.data.limit} offset={actions.data.offset} onChange={setOffset} />
      </CardContent>
    </Card>
  );
}

function AuditLog() {
  const [offset, setOffset] = useState(0);
  const params = { limit: PAGE_SIZE, offset };
  const logs = useQuery({
    queryKey: qk.admin.audit(params),
    queryFn: () => unwrap(api.GET("/api/v1/admin/audit-logs", { params: { query: params } })),
    placeholderData: keepPreviousData,
  });
  if (logs.isLoading) return <CardListSkeleton count={2} />;
  if (logs.isError || !logs.data) return <AdminError error={logs.error} onRetry={() => void logs.refetch()} what="The audit log" />;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Audit log</CardTitle>
        <CardDescription>
          Privileged and security-relevant events, including each time a report was opened. The database refuses
          changes to these entries.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {logs.data.items.length === 0 ? (
          <p className="text-sm text-muted-foreground">No entries yet.</p>
        ) : (
          <ul className="divide-y">
            {logs.data.items.map((entry) => (
              <li key={entry.id} className="space-y-1 py-3 first:pt-0 last:pb-0">
                <p className="font-mono text-sm">{entry.action}</p>
                <p className="text-xs text-muted-foreground">
                  {entry.actor?.display_name ?? (entry.actor ? "Deleted account" : "System or command line")}
                  {entry.actor?.role ? ` (${label(ROLE_LABELS, entry.actor.role)})` : ""}
                  {entry.target_type ? ` · ${entry.target_type} ${entry.target_id?.slice(0, 8) ?? ""}` : ""} ·{" "}
                  <RelativeTime value={entry.created_at} />
                </p>
              </li>
            ))}
          </ul>
        )}
        <Pagination total={logs.data.total} limit={logs.data.limit} offset={logs.data.offset} onChange={setOffset} />
      </CardContent>
    </Card>
  );
}

/** `/admin/activity`: moderation history for all staff; the full audit log for admins only. */
export function ActivityView() {
  const { data: me } = useMe();
  if (me?.role !== "admin") return <ModerationHistory />;
  return (
    <Tabs defaultValue="history">
      <TabsList>
        <TabsTrigger value="history">Moderation history</TabsTrigger>
        <TabsTrigger value="audit">Audit log</TabsTrigger>
      </TabsList>
      <TabsContent value="history" className="pt-4">
        <ModerationHistory />
      </TabsContent>
      <TabsContent value="audit" className="pt-4">
        <AuditLog />
      </TabsContent>
    </Tabs>
  );
}
