"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CheckCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { NotificationItem } from "@/components/notifications/notification-item";
import { LineSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";

export function NotificationBell() {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const unread = useQuery({
    queryKey: qk.notifications.unread,
    queryFn: () => unwrap(api.GET("/api/v1/notifications/unread-count")),
    refetchInterval: 30_000,
  });
  const recent = useQuery({
    queryKey: qk.notifications.list(false),
    queryFn: () => unwrap(api.GET("/api/v1/notifications", { params: { query: { limit: 8 } } })),
    enabled: open,
  });
  const readAll = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/notifications/read-all")),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.notifications.all }),
  });
  const count = unread.data?.count ?? 0;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="relative max-sm:size-11"
          aria-label={count ? `Notifications, ${count} unread` : "Notifications"}
        >
          <Bell className="size-5" />
          {count ? (
            <span className="absolute top-0.5 right-0.5 flex min-w-[1.125rem] items-center justify-center rounded-full bg-primary px-1 text-[0.6875rem] leading-[1.125rem] font-semibold text-primary-foreground tabular-nums max-sm:top-1.5 max-sm:right-1.5">
              {count > 9 ? "9+" : count}
            </span>
          ) : null}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[22rem] p-0">
        <div className="flex items-center justify-between border-b px-4 py-3">
          <p className="font-heading text-sm font-semibold">Notifications</p>
          <Button
            variant="ghost"
            size="xs"
            disabled={!count || readAll.isPending}
            onClick={() => readAll.mutate()}
          >
            <CheckCheck className="size-3.5" /> Mark all read
          </Button>
        </div>
        <div className="max-h-96 overflow-y-auto p-1.5">
          {recent.isLoading ? (
            <LineSkeleton lines={4} className="p-3" />
          ) : recent.data && recent.data.items.length > 0 ? (
            recent.data.items.map((notification) => (
              <NotificationItem
                key={notification.id}
                notification={notification}
                compact
                onNavigate={() => setOpen(false)}
              />
            ))
          ) : (
            <p className="px-3 py-8 text-center text-sm text-muted-foreground">
              You’re all caught up.
            </p>
          )}
        </div>
        <div className="border-t p-2">
          <Button variant="ghost" size="sm" className="w-full" asChild>
            <Link href="/notifications" onClick={() => setOpen(false)}>
              View all notifications
            </Link>
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}
