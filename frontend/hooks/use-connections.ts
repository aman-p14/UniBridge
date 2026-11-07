"use client";

import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ConnectionReason, ConnectionState, PublicProfile, RequestAction } from "@/lib/api/types";
import { toastError } from "@/lib/forms";

/** The connection fields shared by `StudentCard`, `PublicProfile.viewer_context` and `ConnectionState`. */
export type ConnectionFields = Pick<
  ConnectionState,
  "connection_status" | "pending_request_id" | "connection_id" | "can_request" | "cannot_request_reason" | "can_ask_question"
>;

function fields(state: ConnectionState): ConnectionFields {
  return {
    connection_status: state.connection_status,
    pending_request_id: state.pending_request_id ?? null,
    connection_id: state.connection_id ?? null,
    can_request: state.can_request,
    cannot_request_reason: state.cannot_request_reason ?? null,
    can_ask_question: state.can_ask_question,
  };
}

/**
 * Apply a member's fresh `ConnectionState` to any cached list of student cards
 * (`{items: StudentCard[]}`: search, recommendations, university students). Returns `data`
 * unchanged (same reference) when it holds no card for that member.
 */
export function withConnectionState<T>(data: T, state: ConnectionState): T {
  if (!data || typeof data !== "object" || !("items" in data) || !Array.isArray(data.items)) return data;
  let changed = false;
  const items = (data.items as unknown[]).map((item) => {
    const card = item as { user?: { id?: string }; match_score?: unknown };
    if (card && typeof card === "object" && "match_score" in card && card.user?.id === state.user_id) {
      changed = true;
      return { ...card, ...fields(state) };
    }
    return item;
  });
  return changed ? { ...data, items } : data;
}

/** Same for an open profile (`viewer_context`). */
export function profileWithConnectionState(profile: PublicProfile | undefined, state: ConnectionState) {
  if (!profile || profile.id !== state.user_id) return profile;
  return {
    ...profile,
    viewer_context: {
      ...profile.viewer_context,
      ...fields(state),
      request_direction: state.request_direction ?? null,
      // No Message button without a live connection (the refetch below fills in the rest).
      can_message: state.connection_status === "connected" && profile.viewer_context.can_message,
    },
  };
}

const isStudentList = (key: readonly unknown[]) =>
  key[0] === "students" || (key[0] === "universities" && key[2] === "students");

/**
 * After any connection change with `userId`: read the server's answer for that member and put it
 * into every cached card and profile (so buttons never guess), then refresh the connection lists.
 * Student lists are only marked stale: a recommendation you just asked stays on screen showing
 * "Request sent" instead of vanishing, and the next visit refetches.
 */
export async function syncConnectionState(queryClient: QueryClient, userId: string) {
  void queryClient.invalidateQueries({ queryKey: qk.connections.all });
  void queryClient.invalidateQueries({ queryKey: qk.notifications.all });
  void queryClient.invalidateQueries({ queryKey: qk.conversations.all }); // can_send follows the connection
  try {
    const state = await unwrap(api.GET("/api/v1/connections/status/{user_id}", { params: { path: { user_id: userId } } }));
    queryClient.setQueriesData({ predicate: (query) => isStudentList(query.queryKey) }, (data: unknown) =>
      withConnectionState(data, state),
    );
    queryClient.setQueryData<PublicProfile>(qk.profile.detail(userId), (old) => profileWithConnectionState(old, state));
    void queryClient.invalidateQueries({ predicate: (query) => isStudentList(query.queryKey), refetchType: "none" });
  } catch {
    // Couldn't read the new state: refetch what's on screen instead of showing a stale button.
    void queryClient.invalidateQueries({ predicate: (query) => isStudentList(query.queryKey) });
  }
  void queryClient.invalidateQueries({ queryKey: qk.profile.detail(userId) });
}

export interface SendRequestInput {
  reason: ConnectionReason;
  message: string;
  question?: string;
  universityId?: string | null;
}

/** Send / respond / remove, for one member. Toasts the outcome and re-syncs that member's state. */
export function useConnectionActions(userId: string, name: string) {
  const queryClient = useQueryClient();
  const sync = () => syncConnectionState(queryClient, userId);
  const onError = (fallback: string) => (error: unknown) => {
    toastError(error, fallback);
    return sync(); // e.g. they accepted, declined or canceled in the meantime
  };

  const send = useMutation({
    mutationFn: (input: SendRequestInput) =>
      unwrap(
        api.POST("/api/v1/connections/requests", {
          body: {
            recipient_id: userId,
            reason: input.reason,
            message: input.message,
            question: input.question || null,
            university_id: input.universityId ?? null,
          },
        }),
      ),
    onSuccess: async () => {
      await sync();
      toast.success(`Request sent to ${name}.`);
    },
    onError: () => sync(), // the dialog shows the message
  });

  const respond = useMutation({
    mutationFn: ({ requestId, action }: { requestId: string; action: RequestAction }) =>
      unwrap(
        api.PATCH("/api/v1/connections/requests/{request_id}", {
          params: { path: { request_id: requestId } },
          body: { action },
        }),
      ),
    onSuccess: async (_data, { action }) => {
      await sync();
      if (action === "accept") toast.success(`You're now connected with ${name}.`);
      else if (action === "decline") toast.success("Request declined.");
      else toast.success("Request canceled.");
    },
    onError: onError("We couldn't update that request."),
  });

  const remove = useMutation({
    mutationFn: (connectionId: string) =>
      unwrap(api.DELETE("/api/v1/connections/{connection_id}", { params: { path: { connection_id: connectionId } } })),
    onSuccess: async () => {
      await sync();
      toast.success(`Removed ${name} from your connections.`);
    },
    onError: onError("We couldn't remove that connection."),
  });

  return { send, respond, remove };
}
