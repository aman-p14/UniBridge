"use client";

import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ReportReason } from "@/lib/api/types";

/**
 * Everything a block (or unblock) changes on the server: discovery lists, connections and
 * requests, saved profiles, notifications, conversations (sending stops), the member's profile
 * and your block list. Refetched
 * right away so no stale "Connect" button or card survives the block.
 */
export function refreshAfterBlockChange(queryClient: QueryClient, userId: string) {
  queryClient.removeQueries({ queryKey: qk.profile.detail(userId) });
  const keys = [qk.blocks, qk.students.all, qk.connections.all, qk.saved.profiles, qk.notifications.all, qk.conversations.all];
  for (const queryKey of keys) {
    void queryClient.invalidateQueries({ queryKey });
  }
  void queryClient.invalidateQueries({
    predicate: (query) => query.queryKey[0] === "universities" && query.queryKey[2] === "students",
  });
}

export function useBlockMember(userId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/blocks", { body: { user_id: userId } })),
    onSuccess: () => refreshAfterBlockChange(queryClient, userId),
  });
}

export function useUnblockMember(userId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/blocks/{user_id}", { params: { path: { user_id: userId } } })),
    onSuccess: () => refreshAfterBlockChange(queryClient, userId),
  });
}

export function useReportMember(userId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ reason, details }: { reason: ReportReason; details: string }) =>
      unwrap(
        api.POST("/api/v1/reports", {
          body: { target_type: "user", target_id: userId, reason, details: details || null },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: qk.notifications.all }),
  });
}

/** Report messages from one conversation (the API snapshots exactly these, with consent). */
export function useReportMessages(conversationId: string, messageIds: string[]) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ reason, details }: { reason: ReportReason; details: string }) =>
      unwrap(
        api.POST("/api/v1/reports", {
          body: {
            target_type: "conversation",
            target_id: conversationId,
            reason,
            details: details || null,
            message_ids: messageIds,
            share_messages: true,
          },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: qk.notifications.all }),
  });
}

/** Report a public question or answer (the API snapshots its text for moderators). */
export function useReportPost(kind: "question" | "answer", postId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ reason, details }: { reason: ReportReason; details: string }) =>
      unwrap(api.POST("/api/v1/reports", { body: { target_type: kind, target_id: postId, reason, details: details || null } })),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: qk.notifications.all }),
  });
}
