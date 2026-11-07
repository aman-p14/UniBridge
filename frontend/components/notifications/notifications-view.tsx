"use client";

import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { BellOff, CheckCheck } from "lucide-react";
import { useState } from "react";

import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { NotificationItem } from "@/components/notifications/notification-item";
import { CardListSkeleton, EmptyState, ErrorState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import { toastError } from "@/lib/forms";

const PAGE_SIZE = 20;

export function NotificationsView() {
  const queryClient = useQueryClient();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const feed = useInfiniteQuery({
    queryKey: [...qk.notifications.list(unreadOnly), "feed"],
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/notifications", {
          params: { query: { unread_only: unreadOnly, limit: PAGE_SIZE, cursor: pageParam ?? undefined } },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? (last.next_cursor ?? null) : null),
    refetchInterval: 30_000,
  });
  const readAll = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/notifications/read-all")),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.notifications.all }),
    onError: (error) => toastError(error),
  });
  const items = feed.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <Container size="narrow" className="py-8 sm:py-10">
      <PageHeader
        title="Notifications"
        actions={
          <Button variant="outline" disabled={readAll.isPending || items.every((n) => n.read_at)} onClick={() => readAll.mutate()}>
            {readAll.isPending ? <Spinner /> : <CheckCheck />} Mark all read
          </Button>
        }
      />
      <Tabs value={unreadOnly ? "unread" : "all"} onValueChange={(value) => setUnreadOnly(value === "unread")} className="gap-4">
        <TabsList>
          <TabsTrigger value="all">All</TabsTrigger>
          <TabsTrigger value="unread">Unread</TabsTrigger>
        </TabsList>
        {/* The list is the active tab's panel, so each tab's aria-controls points at it. */}
        {(["all", "unread"] as const).map((value) => (
          <TabsContent key={value} value={value}>
            {feed.isLoading ? (
              <CardListSkeleton count={4} />
            ) : feed.isError ? (
              <ErrorState error={feed.error} onRetry={() => void feed.refetch()} />
            ) : items.length === 0 ? (
              <EmptyState
                icon={BellOff}
                title={unreadOnly ? "No unread notifications" : "No notifications yet"}
                description="Verification results and account security alerts will show up here."
              />
            ) : (
              <div className="space-y-2">
                <ul className="space-y-2">
                  {items.map((notification) => (
                    <li key={notification.id}>
                      <NotificationItem notification={notification} />
                    </li>
                  ))}
                </ul>
                {feed.hasNextPage ? (
                  <div className="flex justify-center pt-4">
                    <Button variant="outline" disabled={feed.isFetchingNextPage} onClick={() => void feed.fetchNextPage()}>
                      {feed.isFetchingNextPage ? <Spinner /> : null} Load older
                    </Button>
                  </div>
                ) : null}
              </div>
            )}
          </TabsContent>
        ))}
      </Tabs>
    </Container>
  );
}
