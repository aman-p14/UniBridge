"use client";

import { ArrowDown, ArrowLeft, Flag, MessageSquare, SendHorizontal, WifiOff } from "lucide-react";
import Link from "next/link";
import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";

import { BlockDialog, MemberSafetyMenu, ReportDialog, type ReportedMessage } from "@/components/safety/member-safety-menu";
import { VerificationBadge } from "@/components/shared/badges";
import { EmptyState, ErrorState, LineSkeleton } from "@/components/shared/states";
import { UserAvatar } from "@/components/shared/user-avatar";
import { MemberAccessError } from "@/components/students/member-access-gate";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { MESSAGE_MAX_LENGTH, useConversation, useMarkRead, useSendMessage, useThread } from "@/hooks/use-messages";
import { errorMessage, isApiError } from "@/lib/api/errors";
import type { ConversationDetail, MessageOut } from "@/lib/api/types";
import { formatDate, formatTime } from "@/lib/format";
import { CANNOT_SEND_LABELS, CONNECTION_REASON_PHRASES, label } from "@/lib/labels";
import { cn } from "@/lib/utils";

/** Unsent text per conversation, kept while you switch conversations (memory only). */
const drafts = new Map<string, string>();
const NEAR_BOTTOM_PX = 80;
const COUNTER_FROM = MESSAGE_MAX_LENGTH - 500;

function dayLabel(iso: string): string {
  const day = new Date(iso);
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (day.toDateString() === today.toDateString()) return "Today";
  if (day.toDateString() === yesterday.toDateString()) return "Yesterday";
  return formatDate(iso, { dateStyle: "medium" });
}

function sendError(error: unknown): string {
  if (isApiError(error)) {
    // The message may have been stored before the answer got lost: a retry reuses its key.
    if (error.status === 0) {
      return "We couldn't confirm your message was sent. Check your connection and press Send again; it won't be sent twice.";
    }
    if (error.status >= 500) {
      return "We couldn't confirm your message was sent. Press Send again in a moment; it won't be sent twice.";
    }
    if (error.code === "rate_limited") return "You're sending messages too quickly. Wait a moment, then try again.";
    if (error.code === "validation_error") return `Messages can be up to ${MESSAGE_MAX_LENGTH.toLocaleString()} characters.`;
  }
  return errorMessage(error, "Your message wasn't sent. Please try again.");
}

/** Screen-reader text for messages that arrived while the conversation was open. */
function arrivalAnnouncement(arrived: MessageOut[], name: string): string {
  if (arrived.length > 1) return `${arrived.length} new messages from ${name}`;
  const body = arrived[0]!.body;
  return `New message from ${name}: ${body.length > 200 ? `${body.slice(0, 200)}…` : body}`;
}

function Header({ conversation, headingId }: { conversation: ConversationDetail; headingId: string }) {
  const other = conversation.other_user;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true }); // land on the conversation after opening it
  }, [conversation.id]);
  return (
    <header className="flex items-center gap-3 border-b px-3 py-2.5 sm:px-4">
      <Button variant="ghost" size="icon" asChild className="max-sm:size-11 lg:hidden">
        <Link href="/messages" aria-label="Back to conversations">
          <ArrowLeft />
        </Link>
      </Button>
      <UserAvatar name={other.display_name} seed={other.masked ? null : other.id} size="sm" />
      <div className="min-w-0 flex-1">
        <h2 id={headingId} ref={heading} tabIndex={-1} className="truncate font-heading text-base font-semibold outline-none">
          <span className="sr-only">Conversation with</span>{" "}
          {other.masked ? (
            other.display_name
          ) : (
            <Link href={`/students/${other.id}`} className="hover:text-primary-ink hover:underline">
              {other.display_name}
            </Link>
          )}
        </h2>
        {/* What was verified sits next to the name, where you decide whether to reply. */}
        {!other.masked && (other.affiliation || other.headline) ? (
          <div className="mt-0.5 flex min-w-0 items-center gap-2">
            {other.affiliation ? <VerificationBadge affiliation={other.affiliation} /> : null}
            {other.headline ? (
              <p className={cn("min-w-0 flex-1 truncate text-xs text-muted-foreground", other.affiliation && "max-sm:hidden")}>
                {other.headline}
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
      {!other.masked ? <MemberSafetyMenu userId={other.id} name={other.display_name} /> : null}
    </header>
  );
}

function RequestContext({ conversation }: { conversation: ConversationDetail }) {
  const context = conversation.context;
  if (!context) return null;
  const name = conversation.other_user.display_name;
  return (
    <div className="mx-auto mb-4 max-w-md rounded-xl border bg-muted/40 px-4 py-3 text-sm">
      <p className="text-xs font-medium text-muted-foreground">
        {context.sent_by_me ? `You asked to connect with ${name}` : `${name} asked to connect with you`} ·{" "}
        Reason: {label(CONNECTION_REASON_PHRASES, context.reason)} · {formatDate(context.created_at)}
      </p>
      {context.message ? <p className="mt-1.5 whitespace-pre-wrap [overflow-wrap:anywhere]">{context.message}</p> : null}
      {context.question ? (
        <p className="mt-1.5 border-l-2 pl-3 whitespace-pre-wrap [overflow-wrap:anywhere]">
          <span className="font-medium">Question: </span>
          {context.question}
        </p>
      ) : null}
    </div>
  );
}

function Bubble({
  message,
  name,
  onReport,
}: {
  message: MessageOut;
  name: string;
  onReport?: (message: MessageOut) => void;
}) {
  const mine = message.is_mine;
  return (
    <li className={cn("flex", mine ? "justify-end" : "justify-start")} data-seq={message.seq}>
      <div className={cn("group max-w-[85%] min-w-0 sm:max-w-[75%]", mine && "text-right")}>
        {/* Plain text only: React escapes it, and nothing is ever parsed as HTML or markdown. */}
        <p
          className={cn(
            "inline-block rounded-xl px-3.5 py-2 text-left text-sm whitespace-pre-wrap [overflow-wrap:anywhere]",
            mine ? "rounded-br-md bg-primary text-primary-foreground" : "rounded-bl-md bg-muted text-foreground",
          )}
        >
          {/* The space stays inside the hidden label: under pre-wrap, one outside it would indent the first line. */}
          <span className="sr-only">{`${mine ? "You" : name}: `}</span>
          {message.body}
        </p>
        <div className={cn("mt-0.5 flex items-center gap-1 px-1 text-xs text-muted-foreground", mine ? "justify-end" : "justify-start")}>
          <time dateTime={message.created_at} title={formatDate(message.created_at, { dateStyle: "medium", timeStyle: "short" })}>
            {formatTime(message.created_at)}
          </time>
          {onReport ? (
            <button
              type="button"
              onClick={() => onReport(message)}
              className="inline-flex min-h-6 items-center gap-1 rounded px-1.5 hover:text-foreground focus-visible:outline-2 sm:opacity-0 sm:group-focus-within:opacity-100 sm:group-hover:opacity-100"
            >
              <Flag className="size-3" aria-hidden="true" />
              Report <span className="sr-only">this message</span>
            </button>
          ) : null}
        </div>
      </div>
    </li>
  );
}

function Thread({ conversation }: { conversation: ConversationDetail }) {
  const thread = useThread(conversation.id);
  const markRead = useMarkRead(conversation.id);
  const scroller = useRef<HTMLDivElement>(null);
  const [atBottom, setAtBottom] = useState(true);
  const [unseen, setUnseen] = useState(0);
  // Where "New" starts: your read position when you opened the conversation.
  const [readAtOpen] = useState(conversation.last_read_seq ?? 0);
  const [reporting, setReporting] = useState<ReportedMessage | null>(null);
  const [blocking, setBlocking] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const messages = thread.data?.messages ?? [];
  const newest = messages.at(-1);
  const oldestSeq = messages[0]?.seq;
  const previous = useRef<{ newest?: number; oldest?: number; height: number }>({ height: 0 });
  const other = conversation.other_user;

  // Keep the view anchored: scroll to the bottom on open, after your own send or when you're
  // already at the bottom; keep your place when older messages load above.
  useLayoutEffect(() => {
    const element = scroller.current;
    if (!element) return;
    const before = previous.current;
    const grewAbove = before.oldest !== undefined && oldestSeq !== undefined && oldestSeq < before.oldest;
    if (grewAbove) {
      element.scrollTop += element.scrollHeight - before.height;
    } else if (newest && newest.seq !== before.newest) {
      // Messages received since the last render (none on the first load, which isn't "new").
      const arrived = before.newest === undefined ? [] : messages.filter((m) => m.seq > before.newest! && !m.is_mine);
      if (arrived.length > 0) setAnnouncement(arrivalAnnouncement(arrived, other.display_name));
      if (before.newest === undefined || newest.is_mine || atBottom) {
        element.scrollTop = element.scrollHeight;
      } else {
        setUnseen((count) => count + arrived.length);
      }
    }
    previous.current = { newest: newest?.seq, oldest: oldestSeq, height: element.scrollHeight };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs when the window of messages changes
  }, [newest?.seq, oldestSeq]);

  // Read up to the newest message while it's on screen and the tab is visible.
  useEffect(() => {
    const read = () => {
      if (newest && atBottom && document.visibilityState === "visible") markRead(newest.seq, conversation.last_read_seq ?? 0);
    };
    read();
    document.addEventListener("visibilitychange", read);
    return () => document.removeEventListener("visibilitychange", read);
  }, [newest, atBottom, conversation.last_read_seq, markRead]);

  function onScroll() {
    const element = scroller.current;
    if (!element) return;
    const bottom = element.scrollHeight - element.scrollTop - element.clientHeight < NEAR_BOTTOM_PX;
    setAtBottom(bottom);
    if (bottom) setUnseen(0);
  }

  function jumpToNewest() {
    const element = scroller.current;
    if (element) element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
    setUnseen(0);
  }

  let body: ReactNode;
  if (thread.isLoading) body = <LineSkeleton lines={6} className="p-4" />;
  else if (thread.isError && !thread.data) {
    body = <ErrorState error={thread.error} title="Messages didn't load" onRetry={() => void thread.refetch()} className="m-4" />;
  } else {
    const items: ReactNode[] = [];
    let day = "";
    let dividerShown = false;
    for (const message of messages) {
      const thisDay = dayLabel(message.created_at);
      if (thisDay !== day) {
        day = thisDay;
        // A plain list item: a list may only contain list items, so this can't be presentational.
        items.push(
          <li key={`day-${message.seq}`} className="py-2 text-center text-xs font-medium text-muted-foreground">
            {thisDay}
          </li>,
        );
      }
      if (!dividerShown && !message.is_mine && message.seq > readAtOpen) {
        dividerShown = true;
        items.push(
          <li key="new" className="flex items-center gap-3 py-1 text-xs font-medium text-primary-ink">
            <span className="h-px flex-1 bg-primary/30" aria-hidden="true" />
            New messages
            <span className="h-px flex-1 bg-primary/30" aria-hidden="true" />
          </li>,
        );
      }
      items.push(
        <Bubble
          key={message.id}
          message={message}
          name={other.display_name}
          onReport={
            message.is_mine || message.sender_id === null
              ? undefined
              : (m) => setReporting({ conversationId: conversation.id, id: m.id, body: m.body })
          }
        />,
      );
    }
    body = (
      <div className="space-y-3 px-3 py-4 sm:px-5">
        {thread.data?.hasOlder ? (
          <div className="text-center">
            <Button variant="outline" size="sm" disabled={thread.loadOlder.isPending} onClick={() => thread.loadOlder.mutate()}>
              {thread.loadOlder.isPending ? <Spinner /> : null}
              Load earlier messages
            </Button>
            {thread.loadOlder.isError ? (
              <p role="alert" className="mt-2 text-xs text-destructive">
                {errorMessage(thread.loadOlder.error, "Earlier messages didn't load.")}
              </p>
            ) : null}
          </div>
        ) : (
          <RequestContext conversation={conversation} />
        )}
        {messages.length === 0 ? (
          <EmptyState
            icon={MessageSquare}
            title="No messages yet"
            description={conversation.can_send ? `Say hello to ${other.display_name}.` : undefined}
            className="border-none bg-transparent"
          />
        ) : (
          <ol aria-label={`Messages with ${other.display_name}`} className="space-y-2">
            {items}
          </ol>
        )}
      </div>
    );
  }

  return (
    <div className="relative min-h-0 flex-1">
      <div ref={scroller} onScroll={onScroll} className="h-full overflow-y-auto overscroll-contain">
        {body}
      </div>
      <p className="sr-only" role="status">
        {announcement}
      </p>
      {thread.isRefetchError ? (
        <p className="absolute inset-x-3 top-2 flex items-center justify-center gap-2 rounded-lg bg-warning/15 px-3 py-1.5 text-xs" role="status">
          <WifiOff className="size-3.5" aria-hidden="true" /> Can&apos;t reach UniBridge right now. New messages will appear once
          the connection is back.
        </p>
      ) : null}
      {unseen > 0 ? (
        <Button size="sm" className="absolute bottom-3 left-1/2 -translate-x-1/2 shadow-lifted" onClick={jumpToNewest}>
          <ArrowDown /> {unseen === 1 ? "1 new message" : `${unseen} new messages`}
        </Button>
      ) : null}
      {reporting ? (
        <ReportDialog
          userId={other.id}
          name={other.display_name}
          message={reporting}
          open
          onOpenChange={(open) => {
            if (!open) setReporting(null);
          }}
          onBlock={() => setBlocking(true)}
        />
      ) : null}
      <BlockDialog userId={other.id} name={other.display_name} open={blocking} onOpenChange={setBlocking} />
    </div>
  );
}

function Composer({ conversation }: { conversation: ConversationDetail }) {
  const id = useId();
  const send = useSendMessage(conversation.id);
  const [draft, setDraftState] = useState(() => drafts.get(conversation.id) ?? "");
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const name = conversation.other_user.display_name;

  function setDraft(value: string) {
    drafts.set(conversation.id, value);
    setDraftState(value);
  }

  if (!conversation.can_send) {
    return (
      <p className="border-t bg-muted/40 px-4 py-3 text-sm text-muted-foreground" role="note">
        {label(CANNOT_SEND_LABELS, conversation.cannot_send_reason)}
      </p>
    );
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    const body = draft.trim();
    if (!body || send.isPending) return;
    if (body.length > MESSAGE_MAX_LENGTH) {
      setError(`Messages can be up to ${MESSAGE_MAX_LENGTH.toLocaleString()} characters.`);
      return;
    }
    setError(null);
    send.mutate(body, {
      onSuccess: () => {
        setDraft("");
        input.current?.focus();
      },
      onError: (failure) => setError(sendError(failure)), // the draft stays for another try
    });
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form onSubmit={submit} className="border-t p-3 max-lg:pb-[max(0.75rem,env(safe-area-inset-bottom))]" noValidate>
      <label htmlFor={`${id}-body`} className="sr-only">
        Message {name}
      </label>
      <div className="flex items-end gap-2">
        <Textarea
          ref={input}
          id={`${id}-body`}
          value={draft}
          rows={1}
          maxLength={MESSAGE_MAX_LENGTH}
          readOnly={send.isPending}
          placeholder={`Message ${name}`}
          aria-invalid={Boolean(error) || undefined}
          aria-describedby={`${id}-hint${error ? ` ${id}-error` : ""}`}
          className="max-h-40 min-h-10 resize-none"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
        />
        <Button type="submit" size="icon" className="size-10 shrink-0" disabled={send.isPending || !draft.trim()} aria-label="Send message">
          {send.isPending ? <Spinner /> : <SendHorizontal />}
        </Button>
      </div>
      {error ? (
        <p id={`${id}-error`} role="alert" className="mt-2 text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <p id={`${id}-hint`} className="mt-1.5 text-xs text-muted-foreground">
        <span className="max-sm:sr-only">Enter to send, Shift + Enter for a new line.</span>
        {draft.length >= COUNTER_FROM ? ` ${draft.length.toLocaleString()}/${MESSAGE_MAX_LENGTH.toLocaleString()} characters.` : null}
      </p>
    </form>
  );
}

/** One conversation: header, thread (polled) and composer. */
export function ConversationView({ conversationId }: { conversationId: string }) {
  const headingId = useId();
  const conversation = useConversation(conversationId);
  if (conversation.isLoading) return <LineSkeleton lines={6} className="p-4" />;
  if (conversation.isError || !conversation.data) {
    const missing = isApiError(conversation.error) && conversation.error.status === 404;
    return (
      <div className="p-4">
        {missing ? (
          <EmptyState
            icon={MessageSquare}
            title="We couldn't find that conversation"
            description="It may have been deleted, or the link is wrong."
            action={
              <Button variant="outline" size="sm" asChild>
                <Link href="/messages">All conversations</Link>
              </Button>
            }
          />
        ) : (
          <MemberAccessError error={conversation.error} onRetry={() => void conversation.refetch()} />
        )}
      </div>
    );
  }
  return (
    <section aria-labelledby={headingId} className="flex min-h-0 flex-1 flex-col">
      <Header conversation={conversation.data} headingId={headingId} />
      <Thread conversation={conversation.data} />
      <Composer conversation={conversation.data} />
    </section>
  );
}
