"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Search, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useId, type FormEvent } from "react";

import { ActionList, AdminError, StaffUserLine } from "@/components/admin/admin-ui";
import { ModerationActionForm, RoleForm } from "@/components/admin/moderation-forms";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useMe } from "@/hooks/use-me";
import { useSyncedText } from "@/hooks/use-synced-text";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { UserRole, UserStatus } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { ROLE_LABELS, USER_STATUS_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 20;
const ANY = "any";

/** `/admin/users`: find accounts by name (admins: also exact email), filter by status and role. */
export function MemberSearch() {
  const { data: me } = useMe();
  const ids = { q: useId(), status: useId(), role: useId() };
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const q = searchParams.get("q") ?? "";
  const status = searchParams.get("status") ?? ANY;
  const role = searchParams.get("role") ?? ANY;
  const offset = Math.max(0, Number(searchParams.get("offset")) || 0);
  const [text, setText] = useSyncedText(q);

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

  const query = {
    q: q || undefined,
    status: status === ANY ? undefined : (status as UserStatus),
    role: role === ANY ? undefined : (role as UserRole),
    limit: PAGE_SIZE,
    offset,
  };
  const users = useQuery({
    queryKey: qk.admin.users(query),
    queryFn: () => unwrap(api.GET("/api/v1/admin/users", { params: { query } })),
    placeholderData: keepPreviousData,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    update({ q: text.trim() || null });
  }

  return (
    <div className="space-y-5">
      <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
        <div className="min-w-0 flex-1 space-y-1.5 sm:max-w-sm">
          <Label htmlFor={ids.q}>Name{me?.role === "admin" ? " or exact email" : ""}</Label>
          <Input id={ids.q} type="search" value={text} maxLength={320} onChange={(event) => setText(event.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={ids.status}>Status</Label>
          <Select value={status} onValueChange={(value) => update({ status: value === ANY ? null : value })}>
            <SelectTrigger id={ids.status} className="h-9 w-full sm:w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>Any status</SelectItem>
              {Object.entries(USER_STATUS_LABELS).map(([value, text]) => (
                <SelectItem key={value} value={value}>
                  {text}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={ids.role}>Role</Label>
          <Select value={role} onValueChange={(value) => update({ role: value === ANY ? null : value })}>
            <SelectTrigger id={ids.role} className="h-9 w-full sm:w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>Any role</SelectItem>
              {Object.entries(ROLE_LABELS).map(([value, text]) => (
                <SelectItem key={value} value={value}>
                  {text}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <Button type="submit">
          <Search /> Search
        </Button>
      </form>
      {users.isLoading ? (
        <CardListSkeleton count={3} />
      ) : users.isError || !users.data ? (
        <AdminError error={users.error} onRetry={() => void users.refetch()} what="Member search" />
      ) : users.data.items.length === 0 ? (
        <EmptyState icon={Users} title="No accounts match" description="Try another name or filter." />
      ) : (
        <div className="space-y-4">
          <ul className={cn("divide-y rounded-xl border bg-card shadow-xs transition-opacity", users.isPlaceholderData && "opacity-60")} aria-busy={users.isFetching}>
            {users.data.items.map((user) => (
              <li key={user.id} className="px-4 py-3">
                <StaffUserLine user={user} />
              </li>
            ))}
          </ul>
          <Pagination
            total={users.data.total}
            limit={users.data.limit}
            offset={users.data.offset}
            onChange={(next) => update({ offset: next ? String(next) : null }, true)}
          />
        </div>
      )}
    </div>
  );
}

/** `/admin/users/[id]`: an account's status, reports and history, plus staff actions. */
export function MemberModerationView({ userId }: { userId: string }) {
  const { data: me } = useMe();
  const user = useQuery({
    queryKey: qk.admin.user(userId),
    queryFn: () => unwrap(api.GET("/api/v1/admin/users/{user_id}", { params: { path: { user_id: userId } } })),
  });
  const back = (
    <Button variant="ghost" size="sm" asChild className="-ml-2">
      <Link href="/admin/users">
        <ArrowLeft /> Members
      </Link>
    </Button>
  );
  if (user.isLoading) {
    return (
      <div className="space-y-4">
        {back}
        <CardListSkeleton count={2} />
      </div>
    );
  }
  if (user.isError || !user.data) {
    return (
      <div className="space-y-4">
        {back}
        <AdminError error={user.error} onRetry={() => void user.refetch()} what="This account" />
      </div>
    );
  }
  const data = user.data;
  const isAdmin = me?.role === "admin";
  const isSelf = me?.id === data.id;
  const isStaffTarget = data.role === "moderator" || data.role === "admin";
  const canAct = !isSelf && (isAdmin || !isStaffTarget);
  return (
    <div className="space-y-6">
      {back}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">
            <StaffUserLine user={data} link={false} />
          </CardTitle>
          <CardDescription>
            Joined {data.created_at ? formatDate(data.created_at) : "—"} · email {data.email_verified ? "verified" : "not verified"}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-1 text-sm">
          <p>
            Reports about this account: {data.reports_against_open} open, {data.reports_against_total} in total{" "}
            {data.reports_against_total ? (
              <Link href={`/admin/reports?status=any&target_user_id=${data.id}`} className="text-primary-ink hover:underline">
                View these reports
              </Link>
            ) : null}
          </p>
          <p>Reports filed by this account: {data.reports_filed}</p>
        </CardContent>
      </Card>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>History</CardTitle>
          </CardHeader>
          <CardContent>
            <ActionList actions={data.history} />
          </CardContent>
        </Card>
        <div className="min-w-0 space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Account action</CardTitle>
              <CardDescription>
                {canAct
                  ? "For actions that don't belong to a single report, such as lifting a suspension."
                  : isSelf
                    ? "You can't moderate your own account."
                    : "Only administrators can act on staff accounts."}
              </CardDescription>
            </CardHeader>
            {canAct ? (
              <CardContent>
                <ModerationActionForm mode="user" user={data} isAdmin={isAdmin} />
              </CardContent>
            ) : null}
          </Card>
          {isAdmin && !isSelf ? (
            <Card>
              <CardHeader>
                <CardTitle>Role</CardTitle>
                <CardDescription>Administrators only.</CardDescription>
              </CardHeader>
              <CardContent>
                <RoleForm user={data} />
              </CardContent>
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  );
}
