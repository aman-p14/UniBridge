"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AtSign, BookOpen, Building2, Flag, KeyRound, LayoutDashboard, ShieldAlert, Users } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { SubNav, type SubNavItem } from "@/components/layout/sub-nav";
import { RelativeTime } from "@/components/shared/relative-time";
import { FormError } from "@/components/shared/form-error";
import { CardListSkeleton, EmptyState, ErrorState } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { useIsStaff, useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { ModerationActionOut, StaffUserRef } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { isPasskeyCancelled, signInWithPasskey } from "@/lib/staff-passkeys";
import {
  label,
  MODERATION_ACTION_LABELS,
  REPORT_STATUS_LABELS,
  ROLE_LABELS,
  USER_STATUS_LABELS,
} from "@/lib/labels";

function AccessDenied() {
  return (
    <EmptyState
      icon={ShieldAlert}
      title="You don't have access to moderation"
      description="This area is for UniBridge moderators and administrators. If you think you should have access, ask an administrator."
      action={
        <Button asChild variant="outline">
          <Link href="/dashboard">Back to the dashboard</Link>
        </Button>
      }
    />
  );
}

/**
 * Renders staff pages only for moderators and admins. This only avoids showing (and fetching)
 * staff screens for members: every `/admin` API call enforces the role on the server.
 */
/** The staff area (security plan, stage C): an active staff account *and* a staff session, which
 * only a passkey sign-in to the staff service opens. The public session alone shows the sign-in
 * panel; the staff API refuses everything without a staff session regardless. */
export function StaffOnly({ children }: { children: ReactNode }) {
  const { data: me, isLoading } = useMe();
  const staff = useIsStaff(me);
  const eligible = staff && me?.status === "active";
  const session = useQuery({
    queryKey: qk.staff.me,
    queryFn: () => unwrap(api.GET("/api/v1/staff/me")),
    enabled: eligible,
    retry: false,
    staleTime: 60_000,
  });
  if (isLoading || (eligible && session.isLoading)) return <CardListSkeleton count={3} />;
  if (!eligible) return <AccessDenied />;
  if (isApiError(session.error) && session.error.status === 401) return <StaffSignIn email={me?.email ?? ""} />;
  if (session.error) return <ErrorState error={session.error} onRetry={() => void session.refetch()} />;
  return <>{children}</>;
}

function StaffSignIn({ email }: { email: string }) {
  const queryClient = useQueryClient();
  const signIn = useMutation({
    mutationFn: () => signInWithPasskey(email),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: qk.staff.me });
      await queryClient.invalidateQueries({ queryKey: qk.admin.all });
    },
  });
  const failed = signIn.isError && !isPasskeyCancelled(signIn.error);
  return (
    <Card className="mx-auto max-w-md">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="size-5 text-muted-foreground" aria-hidden="true" />
          Sign in to staff tools
        </CardTitle>
        <CardDescription>
          Staff tools use your passkey, separately from your member sign-in. Sessions last up to eight hours.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <FormError message={failed ? "That passkey check didn't work. Try again, or ask an administrator to re-issue your passkey." : undefined} />
        <Button type="button" className="w-full" disabled={signIn.isPending} onClick={() => signIn.mutate()}>
          {signIn.isPending ? <Spinner /> : <KeyRound />} Sign in with passkey
        </Button>
        <p className="text-sm text-muted-foreground">
          New to staff tools or lost your passkey? An administrator sends you a one-time setup link.
        </p>
      </CardContent>
    </Card>
  );
}

/** Error from a staff endpoint: 403 (role revoked meanwhile) and 404 get their own wording. */
export function AdminError({ error, onRetry, what = "This item" }: { error: unknown; onRetry?: () => void; what?: string }) {
  if (isApiError(error) && error.status === 401) return <StaffSessionEnded />;
  if (isApiError(error) && error.status === 403) return <AccessDenied />;
  if (isApiError(error) && error.status === 404) {
    return <EmptyState icon={ShieldAlert} title={`${what} isn't available`} description="It doesn't exist, or it isn't visible to your role." />;
  }
  return <ErrorState error={error} onRetry={onRetry} />;
}

/** The staff session ended mid-use (eight hours, sign-out elsewhere, a revoked passkey). */
function StaffSessionEnded() {
  const queryClient = useQueryClient();
  return (
    <EmptyState
      icon={KeyRound}
      title="Your staff session has ended"
      description="Sign in with your passkey again to continue."
      action={
        <Button type="button" onClick={() => void queryClient.invalidateQueries({ queryKey: qk.staff.me })}>
          Sign in again
        </Button>
      }
    />
  );
}

const NAV: SubNavItem[] = [
  { href: "/admin", label: "Overview", icon: LayoutDashboard },
  { href: "/admin/reports", label: "Reports", icon: Flag, prefix: true },
  { href: "/admin/users", label: "Members", icon: Users, prefix: true },
  { href: "/admin/courses", label: "Courses", icon: BookOpen, prefix: true },
  { href: "/admin/activity", label: "Activity", icon: Activity, prefix: true },
  { href: "/admin/domains", label: "Email domains", icon: AtSign, prefix: true },
];

export function AdminNav() {
  const { data: me } = useMe();
  // The directory is administrators' work (the staff service refuses moderators anyway).
  const items: SubNavItem[] =
    me?.role === "admin" ? [...NAV, { href: "/admin/directory", label: "Directory", icon: Building2, prefix: true }] : NAV;
  return <SubNav label="Moderation" items={items} />;
}

const REPORT_STATUS_VARIANT: Record<string, "warning" | "info" | "success" | "muted"> = {
  open: "warning",
  in_review: "info",
  resolved: "success",
  resolved_no_action: "muted",
  dismissed: "muted",
};

export function ReportStatusBadge({ status }: { status: string }) {
  return <Badge variant={REPORT_STATUS_VARIANT[status] ?? "muted"}>{label(REPORT_STATUS_LABELS, status)}</Badge>;
}

export function UserStatusBadge({ user }: { user: Pick<StaffUserRef, "status" | "status_until"> }) {
  // The normal state stays neutral; green is reserved for things that were verified or completed.
  if (!user.status || user.status === "active") return <Badge variant="muted">Active</Badge>;
  const until = user.status_until ? ` until ${formatDate(user.status_until)}` : user.status === "suspended" ? " (disabled)" : "";
  return <Badge variant="destructive">{`${label(USER_STATUS_LABELS, user.status)}${until}`}</Badge>;
}

/** Name, masked email, role and status of a member, as staff see them. */
export function StaffUserLine({ user, link = true }: { user: StaffUserRef | null | undefined; link?: boolean }) {
  if (!user) return <span className="text-muted-foreground">Account deleted</span>;
  if (user.deleted) return <span className="text-muted-foreground">Deleted account</span>;
  const name = user.display_name ?? "Unnamed member";
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
      {link ? (
        <Link href={`/admin/users/${user.id}`} className="font-medium hover:text-primary-ink hover:underline">
          {name}
        </Link>
      ) : (
        <span className="font-medium">{name}</span>
      )}
      {user.email_masked ? <span className="text-sm text-muted-foreground">{user.email_masked}</span> : null}
      {user.role && user.role !== "user" ? <Badge variant="brand">{label(ROLE_LABELS, user.role)}</Badge> : null}
      {user.is_demo ? <Badge variant="muted">Demo</Badge> : null}
      <UserStatusBadge user={user} />
    </span>
  );
}

export function ActionList({
  actions = [],
  empty = "No moderation history.",
}: {
  actions?: ModerationActionOut[] | null;
  empty?: string;
}) {
  if (!actions || actions.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="divide-y">
      {actions.map((action) => (
        <li key={action.id} className="space-y-1 py-3 first:pt-0 last:pb-0">
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium">{label(MODERATION_ACTION_LABELS, action.action)}</span>
            {action.target_type === "user" && action.target_user ? (
              <span className="text-muted-foreground">
                for <StaffUserInline user={action.target_user} />
              </span>
            ) : null}
            {(action.target_type === "question" || action.target_type === "answer") ? (
              <span className="text-muted-foreground">
                on {action.target_type === "question" ? "a question" : "an answer"}
                {action.target_user ? (
                  <>
                    {" "}by <StaffUserInline user={action.target_user} />
                  </>
                ) : null}
              </span>
            ) : null}
            {action.expires_at ? <span className="text-muted-foreground">until {formatDate(action.expires_at)}</span> : null}
          </p>
          {action.reason ? <p className="text-sm whitespace-pre-line text-pretty">{action.reason}</p> : null}
          <p className="text-xs text-muted-foreground">
            {action.moderator?.display_name ?? (action.moderator?.role === "cli" ? "Command line" : "Deleted staff account")}
            {action.moderator?.role && action.moderator.role !== "cli" ? ` (${label(ROLE_LABELS, action.moderator.role)})` : ""} · <RelativeTime value={action.created_at} />
            {action.report_id ? (
              <>
                {" · "}
                <Link href={`/admin/reports/${action.report_id}`} className="hover:text-primary-ink hover:underline">
                  report
                </Link>
              </>
            ) : null}
          </p>
        </li>
      ))}
    </ul>
  );
}

function StaffUserInline({ user }: { user: StaffUserRef }) {
  if (user.deleted) return <>a deleted account</>;
  return (
    <Link href={`/admin/users/${user.id}`} className="hover:text-primary-ink hover:underline">
      {user.display_name ?? "a member"}
    </Link>
  );
}
