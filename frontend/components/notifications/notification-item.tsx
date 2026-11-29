"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  BadgeCheck,
  CalendarX,
  CircleAlert,
  Heart,
  MailQuestion,
  MailWarning,
  MessageCircle,
  MessagesSquare,
  PauseCircle,
  ShieldAlert,
  UserCheck,
  UserPlus,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";

import { RelativeTime } from "@/components/shared/relative-time";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { NotificationOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const ICONS: Record<string, LucideIcon> = {
  connection_request_received: UserPlus,
  connection_request_accepted: UserCheck,
  new_message: MessageCircle,
  question_answered: MessagesSquare,
  answer_marked_helpful: Heart,
  verification_completed: BadgeCheck,
  security_alert: ShieldAlert,
  moderation_notice: CircleAlert,
  // D4c: school-email verification outcomes.
  domain_request_decided: MailQuestion,
  verification_suspended: PauseCircle,
  verification_restored: BadgeCheck,
  verification_cleared: MailWarning,
  verification_expired: CalendarX,
};

export function NotificationItem({
  notification,
  compact = false,
  onNavigate,
}: {
  notification: NotificationOut;
  compact?: boolean;
  onNavigate?: () => void;
}) {
  const queryClient = useQueryClient();
  const markRead = useMutation({
    mutationFn: () =>
      unwrap(
        api.PATCH("/api/v1/notifications/{notification_id}/read", {
          params: { path: { notification_id: notification.id } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.notifications.all }),
  });
  const Icon = ICONS[notification.type] ?? CircleAlert;
  const unread = !notification.read_at;

  return (
    <Link
      href={notification.link ?? "/notifications"}
      onClick={() => {
        if (unread) markRead.mutate();
        onNavigate?.();
      }}
      className={cn(
        "flex gap-3 rounded-lg px-3 py-2.5 transition-colors hover:bg-muted",
        unread && "bg-brand-soft/60",
        !compact && "border bg-card px-4 py-3.5",
      )}
    >
      <span
        className={cn(
          "mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground",
          unread && "bg-primary/10 text-primary-ink",
        )}
      >
        <Icon className="size-4" aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm leading-snug font-medium text-pretty">{notification.title}</span>
        {notification.body ? (
          <span className="mt-0.5 block text-sm text-muted-foreground line-clamp-2">
            {notification.body}
          </span>
        ) : null}
        <RelativeTime value={notification.created_at} className="mt-1 block text-xs text-muted-foreground" />
      </span>
      {unread ? (
        <span className="mt-2 size-2 shrink-0 rounded-full bg-primary">
          <span className="sr-only">Unread</span>
        </span>
      ) : null}
    </Link>
  );
}
