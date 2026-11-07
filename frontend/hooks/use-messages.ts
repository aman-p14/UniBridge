"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useCallback, useRef } from "react";

import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { ConversationDetail, MessageOut } from "@/lib/api/types";

/** Same limit as the API (`MESSAGE_MAX_LENGTH`). */
export const MESSAGE_MAX_LENGTH = 4000;

/*
 * Delivery is REST + polling (docs/architecture.md D8, D43): messages are stored before the
 * API answers, every client catches up from the last `seq` it has, and pages merge by `seq`, so
 * a retry, a reconnect or an overlapping poll can never show a message twice. Polling pauses
 * while the tab is hidden (React Query's `refetchIntervalInBackground: false`) and catches up
 * on focus and when the network comes back. The thread poll and sends use
 * `networkMode: "always"`: a dropped network shows up as an error (banner, kept draft) instead
 * of a silent pause, and the retry is safe because of the idempotency key.
 */
export const THREAD_POLL_MS = 4_000;
export const INBOX_POLL_MS = 15_000;
export const UNREAD_POLL_MS = 30_000;
const PAGE = 30;
const SYNC_PAGE = 100;
const MAX_SYNC_PAGES = 5;

/** Poll every `ms`, but stop after a client error (404 not a participant, 403 signed out of
 * access...): those won't fix themselves. Network and server errors keep retrying. */
function pollUnlessRefused(ms: number) {
  return (query: { state: { error: unknown } }) => {
    const error = query.state.error;
    return isApiError(error) && error.status >= 400 && error.status < 500 && error.status !== 429 ? false : ms;
  };
}

export interface Thread {
  messages: MessageOut[];
  /** Older messages exist before the first one loaded. */
  hasOlder: boolean;
}

/** Union by `seq` (unique per conversation), oldest first. */
export function mergeMessages(current: MessageOut[], incoming: MessageOut[]): MessageOut[] {
  if (incoming.length === 0) return current;
  const bySeq = new Map<number, MessageOut>();
  for (const message of current) bySeq.set(message.seq, message);
  for (const message of incoming) bySeq.set(message.seq, message);
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq);
}

function getMessages(conversationId: string, query: { before_seq?: number; after_seq?: number; limit: number }) {
  return unwrap(
    api.GET("/api/v1/conversations/{conversation_id}/messages", {
      params: { path: { conversation_id: conversationId }, query },
    }),
  );
}

async function latest(conversationId: string): Promise<Thread> {
  const page = await getMessages(conversationId, { limit: PAGE });
  return { messages: page.items, hasOlder: page.has_more };
}

/** Everything after `afterSeq`, a few pages at most; `null` when too far behind to page through. */
async function since(conversationId: string, afterSeq: number): Promise<MessageOut[] | null> {
  const found: MessageOut[] = [];
  let cursor = afterSeq;
  for (let page = 0; page < MAX_SYNC_PAGES; page += 1) {
    const result = await getMessages(conversationId, { after_seq: cursor, limit: SYNC_PAGE });
    found.push(...result.items);
    if (!result.has_more || !result.next_cursor) return found;
    cursor = Number(result.next_cursor);
  }
  return null;
}

/**
 * The open conversation's messages. The first load fetches the latest page; every later fetch
 * (poll, focus, reconnect) asks only for what came after the newest message held, and merges
 * into whatever is cached by then (older pages loaded meanwhile are kept).
 */
export function useThread(conversationId: string, enabled = true) {
  const queryClient = useQueryClient();
  const key = qk.conversations.messages(conversationId);
  const query = useQuery({
    queryKey: key,
    enabled,
    refetchInterval: pollUnlessRefused(THREAD_POLL_MS),
    staleTime: 0,
    networkMode: "always",
    queryFn: async (): Promise<Thread> => {
      const held = queryClient.getQueryData<Thread>(key);
      const newest = held?.messages.at(-1)?.seq;
      if (newest === undefined) return latest(conversationId);
      const fresh = await since(conversationId, newest);
      if (fresh === null) return latest(conversationId); // far behind: restart from the latest window
      const now = queryClient.getQueryData<Thread>(key) ?? held!;
      return { ...now, messages: mergeMessages(now.messages, fresh) };
    },
  });

  const loadingOlder = useRef(false);
  const loadOlder = useMutation({
    mutationFn: async () => {
      const first = queryClient.getQueryData<Thread>(key)?.messages[0]?.seq;
      if (first === undefined || loadingOlder.current) return;
      loadingOlder.current = true;
      try {
        const page = await getMessages(conversationId, { before_seq: first, limit: PAGE });
        queryClient.setQueryData<Thread>(key, (old) =>
          old ? { messages: mergeMessages(old.messages, page.items), hasOlder: page.has_more } : old,
        );
      } finally {
        loadingOlder.current = false;
      }
    },
  });
  return { ...query, loadOlder };
}

export function useConversation(conversationId: string) {
  return useQuery({
    queryKey: qk.conversations.detail(conversationId),
    queryFn: () =>
      unwrap(api.GET("/api/v1/conversations/{conversation_id}", { params: { path: { conversation_id: conversationId } } })),
    // Picks up a removal, block or suspension on the other side (can_send).
    refetchInterval: pollUnlessRefused(INBOX_POLL_MS),
  });
}

export function useInbox(q: string, enabled = true) {
  return useInfiniteQuery({
    queryKey: qk.conversations.list(q),
    enabled,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/conversations", {
          params: { query: { q: q || undefined, cursor: pageParam ?? undefined, limit: 20 } },
        }),
      ),
    getNextPageParam: (page) => (page.has_more ? (page.next_cursor ?? null) : null),
    refetchInterval: pollUnlessRefused(INBOX_POLL_MS),
  });
}

export function useUnreadMessages(enabled = true) {
  return useQuery({
    queryKey: qk.conversations.unread,
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/conversations/unread-count")),
    refetchInterval: pollUnlessRefused(UNREAD_POLL_MS),
    // An unverified account gets 403 here; the badge simply stays hidden.
    retry: false,
  });
}

/** After anything that changes the inbox (a send, a read): refresh lists and badges. */
function refreshInbox(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: ["conversations", "list"] });
  void queryClient.invalidateQueries({ queryKey: qk.conversations.unread });
  void queryClient.invalidateQueries({ queryKey: qk.notifications.all });
}

/** Version 4 UUID, also outside secure contexts (where `crypto.randomUUID` is missing). */
export function newClientMessageId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/** Errors after which the conversation's state (can_send) changed on the server. */
const STATE_CHANGED = new Set(["not_connected", "unavailable", "account_restricted"]);

/**
 * Send with an idempotency key. A failed attempt keeps its key for the *same* text, so pressing
 * Send again after a timeout can't store the message twice (the API answers with the stored
 * one). The message appears only once the API confirms it was stored.
 */
export function useSendMessage(conversationId: string) {
  const queryClient = useQueryClient();
  const attempt = useRef<{ body: string; clientId: string } | null>(null);
  const mutation = useMutation({
    networkMode: "always",
    mutationFn: (body: string) => {
      if (attempt.current?.body !== body) attempt.current = { body, clientId: newClientMessageId() };
      return unwrap(
        api.POST("/api/v1/conversations/{conversation_id}/messages", {
          params: { path: { conversation_id: conversationId } },
          body: { body, client_message_id: attempt.current.clientId },
        }),
      );
    },
    onSuccess: (message) => {
      attempt.current = null;
      queryClient.setQueryData<Thread>(qk.conversations.messages(conversationId), (old) =>
        old ? { ...old, messages: mergeMessages(old.messages, [message]) } : { messages: [message], hasOlder: false },
      );
      refreshInbox(queryClient);
    },
    onError: (error) => {
      if (isApiError(error) && STATE_CHANGED.has(error.code)) {
        attempt.current = null;
        void queryClient.invalidateQueries({ queryKey: qk.conversations.detail(conversationId) });
      }
    },
  });
  return mutation;
}

/** Mark read up to `seq` (only ever forward; skipped when nothing new was seen). */
export function useMarkRead(conversationId: string) {
  const queryClient = useQueryClient();
  const sent = useRef(0);
  const mutation = useMutation({
    mutationFn: (seq: number) =>
      unwrap(
        api.POST("/api/v1/conversations/{conversation_id}/read", {
          params: { path: { conversation_id: conversationId } },
          body: { up_to_seq: seq },
        }),
      ),
    onSuccess: (state) => {
      queryClient.setQueryData<ConversationDetail>(qk.conversations.detail(conversationId), (old) =>
        old ? { ...old, last_read_seq: state.last_read_seq, unread_count: state.unread_count } : old,
      );
      refreshInbox(queryClient);
    },
    onError: () => {
      sent.current = 0; // try again on the next change
    },
  });
  const { mutate } = mutation;
  return useCallback(
    (seq: number, lastRead: number) => {
      if (seq <= lastRead || seq <= sent.current) return;
      sent.current = seq;
      mutate(seq);
    },
    [mutate],
  );
}

/** Open (or find) the conversation with a connected member; resolves to its id. */
export function useOpenConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) => unwrap(api.POST("/api/v1/conversations", { body: { user_id: userId } })),
    onSuccess: (conversation) => {
      queryClient.setQueryData(qk.conversations.detail(conversation.id), conversation);
    },
  });
}
