"use client";

import { Activity, Flag, LayoutDashboard, ShieldAlert, Users } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { RelativeTime } from "@/components/shared/relative-time";
import { CardListSkeleton, EmptyState, ErrorState } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useIsStaff, useMe } from "@/hooks/use-me";
import { isApiError } from "@/lib/api/errors";
import type { ModerationActionOut, StaffUserRef } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import {
  label,
  MODERATION_ACTION_LABELS,
  REPORT_STATUS_LABELS,
  ROLE_LABELS,
  USER_STATUS_LABELS,
} from "@/lib/labels";
import { cn } from "@/lib/utils";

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
export function StaffOnly({ children }: { children: ReactNode }) {
  const { data: me, isLoading } = useMe();
  const staff = useIsStaff(me);
  if (isLoading) return <CardListSkeleton count={3} />;
  if (!staff || me?.status !== "active") return <AccessDenied />;
  return <>{children}</>;
}

/** Error from a staff endpoint: 403 (role revoked meanwhile) and 404 get their own wording. */
export function AdminError({ error, onRetry, what = "This item" }: { error: unknown; onRetry?: () => void; what?: string }) {
  if (isApiError(error) && error.status === 403) return <AccessDenied />;
  if (isApiError(error) && error.status === 404) {
    return <EmptyState icon={ShieldAlert} title={`${what} isn't available`} description="It doesn't exist, or it isn't visible to your role." />;
  }
  return <ErrorState error={error} onRetry={onRetry} />;
}

const NAV = [
  { href: "/admin", label: "Overview", icon: LayoutDashboard },
  { href: "/admin/reports", label: "Reports", icon: Flag },
  { href: "/admin/users", label: "Members", icon: Users },
  { href: "/admin/activity", label: "Activity", icon: Activity },
];

function NavLinks({ pathname }: { pathname: string | null }) {
  return NAV.map(({ href, label: text, icon: Icon }) => {
    const active = pathname !== null && (href === "/admin" ? pathname === href : pathname.startsWith(href));
    return (
      <li key={href} className="shrink-0">
        <Link
          href={href}
          aria-current={active ? "page" : undefined}
          className={cn(
            "flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
            active && "bg-brand-soft text-primary-ink hover:bg-brand-soft hover:text-primary-ink",
          )}
        >
          <Icon className="size-4" aria-hidden="true" />
          {text}
        </Link>
      </li>
    );
  });
}

function ActiveNavLinks() {
  return <NavLinks pathname={usePathname()} />;
}

export function AdminNav() {
  return (
    <nav aria-label="Moderation">
      <ul className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1">
        <Suspense fallback={<NavLinks pathname={null} />}>
          <ActiveNavLinks />
        </Suspense>
      </ul>
    </nav>
  );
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
