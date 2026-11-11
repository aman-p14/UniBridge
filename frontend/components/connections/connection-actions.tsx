"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, Clock, MailOpen, UserCheck, UserPlus, UserX } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";

import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { FormError } from "@/components/shared/form-error";
import { RelativeTime } from "@/components/shared/relative-time";
import { LineSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { useConnectionActions, type ConnectionFields } from "@/hooks/use-connections";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { ConnectionReason } from "@/lib/api/types";
import { CANNOT_REQUEST_LABELS, CONNECTION_REASON_LABELS, label } from "@/lib/labels";
import { cn } from "@/lib/utils";

const MAX_TEXT = 500;
/** Reasons that say nothing useful to show (or would hint at a hidden profile). */
const SILENT_REASONS = new Set(["self", "unavailable", "request_pending", "reverse_request_pending", "already_connected"]);

type Actions = ReturnType<typeof useConnectionActions>;

/** A state, not a control: quiet text, so it never reads as a disabled button. */
function StatusChip({ icon: Icon, children }: { icon: typeof Check; children: string }) {
  return (
    <span className="inline-flex h-8 items-center gap-1.5 text-sm font-medium text-muted-foreground">
      <Icon className="size-4" aria-hidden="true" />
      {children}
    </span>
  );
}

/** Confirmation for removing a connection; shared by the visible button and the profile's "…" menu. */
export function RemoveConnectionDialog({
  userId,
  name,
  connectionId,
  open,
  onOpenChange,
}: {
  userId: string;
  name: string;
  connectionId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const actions = useConnectionActions(userId, name);
  return (
    <ConfirmDialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Remove ${name} from your connections?`}
      description={`${name} isn't notified. Profile details shown only to connections stop being visible to each of you, and ${name} can't send you a new request for 30 days.`}
      confirmLabel="Remove connection"
      cancelLabel="Keep connection"
      destructive
      pending={actions.remove.isPending}
      onConfirm={() =>
        connectionId ? actions.remove.mutate(connectionId, { onSettled: () => onOpenChange(false) }) : undefined
      }
    />
  );
}

function ConnectDialog({
  name,
  canAskQuestion,
  universityId,
  send,
  open,
  onOpenChange,
}: {
  name: string;
  canAskQuestion: boolean;
  universityId?: string | null;
  send: Actions["send"];
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const id = useId();
  const [reason, setReason] = useState<ConnectionReason | "">("");
  const [message, setMessage] = useState("");
  const [question, setQuestion] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const reasonError = submitted && !reason ? "Choose why you'd like to connect." : null;
  const reasons = Object.entries(CONNECTION_REASON_LABELS).filter(([value]) => canAskQuestion || value !== "ask_question");

  function close(next: boolean) {
    if (!next && send.isPending) return;
    onOpenChange(next);
    if (!next) {
      setSubmitted(false);
      send.reset();
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (!reason) return;
    send.mutate(
      {
        reason,
        message: message.trim(),
        question: reason === "ask_question" ? question.trim() : undefined,
        universityId,
      },
      {
        onSuccess: () => {
          setReason("");
          setMessage("");
          setQuestion("");
          close(false);
        },
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-lg">
        <form onSubmit={submit} noValidate className="space-y-5">
          <DialogHeader>
            <DialogTitle>Connect with {name}</DialogTitle>
            <DialogDescription>
              {name} sees your reason and note with the request, and can accept or decline it. Declines are private.
            </DialogDescription>
          </DialogHeader>
          <FieldGroup className="gap-4">
            <Field data-invalid={Boolean(reasonError) || undefined}>
              <FieldLabel htmlFor={`${id}-reason`}>Reason</FieldLabel>
              <Select value={reason} onValueChange={(value) => setReason(value as ConnectionReason)}>
                <SelectTrigger id={`${id}-reason`} className="h-9 w-full" aria-invalid={Boolean(reasonError) || undefined}>
                  <SelectValue placeholder="Choose a reason" />
                </SelectTrigger>
                <SelectContent>
                  {reasons.map(([value, text]) => (
                    <SelectItem key={value} value={value}>
                      {text}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FieldError>{reasonError}</FieldError>
            </Field>
            <Field>
              <FieldLabel htmlFor={`${id}-message`}>Note (optional)</FieldLabel>
              <Textarea
                id={`${id}-message`}
                value={message}
                maxLength={MAX_TEXT}
                rows={3}
                placeholder="Say hello and why you'd like to connect."
                onChange={(event) => setMessage(event.target.value)}
              />
              <FieldDescription>
                {message.length}/{MAX_TEXT} characters. Don&apos;t share contact details or anything private.
              </FieldDescription>
            </Field>
            {reason === "ask_question" ? (
              <Field>
                <FieldLabel htmlFor={`${id}-question`}>Your question (optional)</FieldLabel>
                <Textarea
                  id={`${id}-question`}
                  value={question}
                  maxLength={MAX_TEXT}
                  rows={3}
                  onChange={(event) => setQuestion(event.target.value)}
                />
              </Field>
            ) : null}
          </FieldGroup>
          <FormError message={send.isError ? errorMessage(send.error) : undefined} />
          <DialogFooter>
            <Button type="button" variant="outline" disabled={send.isPending} onClick={() => close(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={send.isPending}>
              {send.isPending ? <Spinner /> : null}
              Send request
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// Every pending request fits: the API caps how many a member can have waiting.
const INCOMING_REQUESTS = { direction: "incoming" as const, limit: 100 };

/** The incoming request's reason and note, read from the requests list (there's no single-request read). */
function RequestNote({ requestId, name }: { requestId: string; name: string }) {
  const requests = useQuery({
    queryKey: qk.connections.requests(INCOMING_REQUESTS),
    queryFn: () => unwrap(api.GET("/api/v1/connections/requests", { params: { query: INCOMING_REQUESTS } })),
  });
  const request = requests.data?.items.find((item) => item.id === requestId);
  if (requests.isLoading) return <LineSkeleton lines={2} />;
  if (requests.isError || !request) {
    return (
      <p className="text-sm text-muted-foreground">
        {requests.isError ? "The note didn't load. " : "This request isn't in your list anymore. "}
        <Link href="/connections?tab=received" className="font-medium text-primary-ink underline-offset-4 hover:underline">
          Open your requests
        </Link>
      </p>
    );
  }
  const university = request.university;
  return (
    <div className="space-y-1.5 text-sm">
      <p className="text-xs text-muted-foreground">
        {label(CONNECTION_REASON_LABELS, request.reason)}
        {university ? ` · ${university.short_name || university.name}` : null}
        {" · "}
        <RelativeTime value={request.created_at} />
      </p>
      {request.message ? (
        <p className="whitespace-pre-line text-pretty [overflow-wrap:anywhere]">{request.message}</p>
      ) : (
        <p className="text-muted-foreground">{name} didn&apos;t add a note.</p>
      )}
      {request.question ? (
        <p className="whitespace-pre-line [overflow-wrap:anywhere]">
          <span className="font-medium">Question: </span>
          {request.question}
        </p>
      ) : null}
    </div>
  );
}

/**
 * Connect / Request sent + Cancel request / Accept + Decline / Connected (+ Remove connection).
 * `state` comes from the API (card, profile viewer context or a request list) and is re-read
 * from the server after every action, so the buttons always match what's stored.
 * `compact` (cards) leaves out removal, which lives on the profile and the connections page, and
 * keeps Connect quiet so contacting someone isn't the loudest thing on a card.
 * `removeInMenu` (the profile) also leaves the Remove button out: the profile offers it in its
 * "…" menu instead (`RemoveConnectionDialog`), so it never competes with Message.
 * An incoming request is accepted only after its note has been seen: where the note isn't already
 * shown next to these buttons (`noteShown`, the requests list), "Review request" reveals it first.
 */
export function ConnectionActions({
  userId,
  name,
  state,
  universityId,
  compact = false,
  noteShown = false,
  removeInMenu = false,
  className,
}: {
  userId: string;
  name: string;
  state: Partial<ConnectionFields>;
  universityId?: string | null;
  compact?: boolean;
  noteShown?: boolean;
  removeInMenu?: boolean;
  className?: string;
}) {
  const actions = useConnectionActions(userId, name);
  const [connectOpen, setConnectOpen] = useState(false);
  const [confirm, setConfirm] = useState<"decline" | "cancel" | "remove" | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const reviewPanel = useRef<HTMLDivElement>(null);
  const reviewButton = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);
  useEffect(() => {
    if (reviewing) {
      reviewPanel.current?.focus(); // land on the note that was just revealed
    } else if (returnFocus.current) {
      returnFocus.current = false;
      reviewButton.current?.focus(); // back where you were after hiding it
    }
  }, [reviewing]);
  const status = state.connection_status ?? "none";
  const requestId = state.pending_request_id ?? null;
  const connectionId = state.connection_id ?? null;
  const respond = (action: "accept" | "decline" | "cancel") =>
    requestId
      ? actions.respond.mutate({ requestId, action }, { onSettled: () => setConfirm(null) })
      : undefined;
  const responding = actions.respond.isPending;
  // Visible label + hidden context, e.g. "Connect with Maya" (the space must sit outside the span).
  const sr = (text: string) => (
    <>
      {" "}
      <span className="sr-only">{text}</span>
    </>
  );

  let body: ReactNode = null;
  if (status === "connected") {
    body = (
      <>
        <StatusChip icon={UserCheck}>Connected</StatusChip>
        {!compact && !removeInMenu && connectionId ? (
          <Button variant="outline" disabled={actions.remove.isPending} onClick={() => setConfirm("remove")}>
            <UserX /> Remove connection{sr(`with ${name}`)}
          </Button>
        ) : null}
      </>
    );
  } else if (status === "pending_outgoing") {
    body = (
      <>
        <StatusChip icon={Clock}>Request sent</StatusChip>
        {requestId ? (
          <Button variant="ghost" size={compact ? "sm" : "default"} disabled={responding} onClick={() => setConfirm("cancel")}>
            Cancel request{sr(`to ${name}`)}
          </Button>
        ) : null}
      </>
    );
  } else if (status === "pending_incoming" && requestId) {
    const respondButtons = (
      <>
        <Button size={compact ? "sm" : "default"} disabled={responding} onClick={() => respond("accept")}>
          {responding && actions.respond.variables?.action === "accept" ? <Spinner /> : <Check />}
          Accept{sr(`${name}'s request`)}
        </Button>
        <Button variant="outline" size={compact ? "sm" : "default"} disabled={responding} onClick={() => setConfirm("decline")}>
          Decline{sr(`${name}'s request`)}
        </Button>
      </>
    );
    if (noteShown) {
      body = respondButtons;
    } else if (reviewing) {
      body = (
        <div
          ref={reviewPanel}
          role="region"
          aria-label={`${name}'s request`}
          tabIndex={-1}
          className="w-full basis-full space-y-3 rounded-lg border bg-muted/40 p-3 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          <div className="flex items-start justify-between gap-2">
            <p className="text-sm font-medium">{name} wants to connect</p>
            <Button
              variant="ghost"
              size="sm"
              className="-my-1 -mr-1.5 h-7 px-2 text-muted-foreground"
              onClick={() => {
                returnFocus.current = true;
                setReviewing(false);
              }}
            >
              Hide{sr("request")}
            </Button>
          </div>
          <RequestNote requestId={requestId} name={name} />
          <div className="flex flex-wrap items-center gap-2">{respondButtons}</div>
        </div>
      );
    } else {
      body = (
        // Replaced by the note it reveals, which takes focus.
        <Button ref={reviewButton} variant={compact ? "outline" : "default"} size={compact ? "sm" : "default"} onClick={() => setReviewing(true)}>
          <MailOpen /> Review request{sr(`from ${name}`)}
        </Button>
      );
    }
  } else if (state.can_request) {
    body = (
      <Button variant={compact ? "outline" : "default"} size={compact ? "sm" : "default"} onClick={() => setConnectOpen(true)}>
        <UserPlus /> Connect{sr(`with ${name}`)}
      </Button>
    );
  } else if (state.cannot_request_reason && !SILENT_REASONS.has(state.cannot_request_reason)) {
    body = <p className="text-sm text-muted-foreground">{label(CANNOT_REQUEST_LABELS, state.cannot_request_reason)}</p>;
  }
  if (!body) return null;

  return (
    <div className={cn("flex flex-wrap items-center gap-2", reviewing && !noteShown && "w-full basis-full", className)}>
      {body}
      {state.can_request ? (
        <ConnectDialog
          name={name}
          canAskQuestion={state.can_ask_question ?? false}
          universityId={universityId}
          send={actions.send}
          open={connectOpen}
          onOpenChange={setConnectOpen}
        />
      ) : null}
      <ConfirmDialog
        open={confirm === "decline"}
        onOpenChange={(open) => setConfirm(open ? "decline" : null)}
        title={`Decline ${name}'s request?`}
        description={`${name} isn't told that you declined, and can't send you another request for 30 days. You can still send them one yourself.`}
        confirmLabel="Decline request"
        cancelLabel="Keep request"
        destructive
        pending={responding}
        onConfirm={() => respond("decline")}
      />
      <ConfirmDialog
        open={confirm === "cancel"}
        onOpenChange={(open) => setConfirm(open ? "cancel" : null)}
        title={`Cancel your request to ${name}?`}
        description="The request and its notification are withdrawn. You can send a new request after 7 days."
        confirmLabel="Cancel request"
        cancelLabel="Keep request"
        destructive
        pending={responding}
        onConfirm={() => respond("cancel")}
      />
      {!compact && !removeInMenu && connectionId ? (
        <RemoveConnectionDialog
          userId={userId}
          name={name}
          connectionId={connectionId}
          open={confirm === "remove"}
          onOpenChange={(open) => setConfirm(open ? "remove" : null)}
        />
      ) : null}
    </div>
  );
}
