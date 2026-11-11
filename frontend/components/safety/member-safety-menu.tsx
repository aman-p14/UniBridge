"use client";

import { CircleCheck, Flag, MoreHorizontal, ShieldBan, UserX } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { FormError } from "@/components/shared/form-error";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldContent, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { useBlockMember, useReportMember, useReportMessages, useReportPost } from "@/hooks/use-safety";
import { errorMessage, isApiError } from "@/lib/api/errors";
import type { ReportReason } from "@/lib/api/types";
import { REPORT_REASON_LABELS } from "@/lib/labels";

const MAX_DETAILS = 1000;

/** What blocking does, in the order members care about. */
export function blockConsequences(name: string) {
  return (
    <span className="block space-y-2">
      <span className="block">
        You won&apos;t see each other in search, recommendations or on profiles, and neither of you can send
        the other a connection request.
      </span>
      <span className="block">
        Pending requests between you are canceled, your connection (if any) is removed, and saved profiles and
        notifications between you are cleared. Unblocking later doesn&apos;t bring these back.
      </span>
      <span className="block">{name} isn&apos;t notified. You can unblock them in Settings → Blocked members.</span>
    </span>
  );
}

export function BlockDialog({
  userId,
  name,
  open,
  onOpenChange,
}: {
  userId: string;
  name: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const router = useRouter();
  const blockMember = useBlockMember(userId);
  return (
    <ConfirmDialog
      open={open}
      onOpenChange={(next) => {
        if (!blockMember.isPending) onOpenChange(next);
      }}
      title={`Block ${name}?`}
      description={blockConsequences(name)}
      confirmLabel="Block"
      destructive
      pending={blockMember.isPending}
      onConfirm={() =>
        blockMember.mutate(undefined, {
          onSuccess: () => {
            onOpenChange(false);
            toast.success(`You blocked ${name}.`);
            router.push("/settings/blocked");
          },
          onError: (error) => toast.error(errorMessage(error, "We couldn't block this member. Please try again.")),
        })
      }
    />
  );
}

/** A message being reported: only this message is shared with moderators. */
export interface ReportedMessage {
  conversationId: string;
  id: string;
  body: string;
}

/** A public question or answer being reported. */
export interface ReportedPost {
  kind: "question" | "answer";
  id: string;
  excerpt: string;
}

/**
 * Report an account, or (with `message`) one message the member sent you. Message reports
 * need explicit consent to share that message; moderators never see the rest of the
 * conversation.
 */
export function ReportDialog({
  userId,
  name,
  message,
  post,
  open,
  onOpenChange,
  onBlock,
}: {
  userId: string;
  name: string;
  message?: ReportedMessage;
  post?: ReportedPost;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Offered after reporting; leave out where blocking isn't possible (e.g. an unknown author). */
  onBlock?: () => void;
}) {
  const id = useId();
  const reportMember = useReportMember(userId);
  const reportMessage = useReportMessages(message?.conversationId ?? "", message ? [message.id] : []);
  const reportPost = useReportPost(post?.kind ?? "question", post?.id ?? "");
  const report = message ? reportMessage : post ? reportPost : reportMember;
  const [reason, setReason] = useState<ReportReason | "">("");
  const [details, setDetails] = useState("");
  const [consent, setConsent] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const alreadyReported = isApiError(report.error) && report.error.code === "report_already_open";
  const done = report.isSuccess || alreadyReported;
  const reasonError = submitted && !reason ? "Choose what's wrong." : null;
  const consentError = submitted && message && !consent ? "Confirm that we may show this message to moderators." : null;

  function close(next: boolean) {
    if (report.isPending) return;
    onOpenChange(next);
    if (!next) {
      setReason("");
      setDetails("");
      setConsent(false);
      setSubmitted(false);
      report.reset();
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (!reason || (message && !consent) || report.isPending) return;
    report.mutate({ reason, details: details.trim() });
  }

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-lg">
        {done ? (
          <div className="space-y-5">
            <DialogHeader>
              <CircleCheck className="size-8 text-primary-ink" aria-hidden="true" />
              <DialogTitle>
                {alreadyReported
                  ? message
                    ? "You've already reported this conversation"
                    : post
                      ? `You've already reported this ${post.kind}`
                      : "You've already reported this member"
                  : "Thanks, we received your report"}
              </DialogTitle>
              <DialogDescription>
                Our moderators review reports against the community guidelines. We can&apos;t share the outcome, and we
                never tell {name} who reported them.
              </DialogDescription>
            </DialogHeader>
            {onBlock ? (
              <p className="text-sm text-muted-foreground">
                Reporting doesn&apos;t block {name}. If you don&apos;t want any contact, you can block them as well.
              </p>
            ) : null}
            <DialogFooter>
              {onBlock ? (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    close(false);
                    onBlock();
                  }}
                >
                  <ShieldBan /> Block {name}
                </Button>
              ) : null}
              <Button type="button" onClick={() => close(false)}>
                Done
              </Button>
            </DialogFooter>
          </div>
        ) : (
          <form onSubmit={submit} noValidate className="space-y-5">
            <DialogHeader>
              <DialogTitle>
                {message ? `Report a message from ${name}` : post ? `Report this ${post.kind}` : `Report ${name}`}
              </DialogTitle>
              <DialogDescription>
                Reports are private: {name} isn&apos;t told who reported them.
                {message ? " Moderators see only the message you report, never the rest of your conversation." : null} If
                someone is in immediate danger, contact local emergency services first.
              </DialogDescription>
            </DialogHeader>
            {message || post ? (
              <blockquote className="max-h-32 overflow-y-auto rounded-lg border-l-4 bg-muted/60 px-3 py-2 text-sm break-words whitespace-pre-wrap">
                {message ? message.body : post?.excerpt}
              </blockquote>
            ) : null}
            <FieldGroup className="gap-4">
              <Field data-invalid={Boolean(reasonError) || undefined}>
                <FieldLabel htmlFor={`${id}-reason`}>What&apos;s wrong?</FieldLabel>
                <Select value={reason} onValueChange={(value) => setReason(value as ReportReason)}>
                  <SelectTrigger id={`${id}-reason`} className="h-9 w-full" aria-invalid={Boolean(reasonError) || undefined}>
                    <SelectValue placeholder="Choose a reason" />
                  </SelectTrigger>
                  <SelectContent>
                    {Object.entries(REPORT_REASON_LABELS).map(([value, text]) => (
                      <SelectItem key={value} value={value}>
                        {text}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <FieldError>{reasonError}</FieldError>
              </Field>
              <Field>
                <FieldLabel htmlFor={`${id}-details`}>Details (optional)</FieldLabel>
                <Textarea
                  id={`${id}-details`}
                  value={details}
                  maxLength={MAX_DETAILS}
                  rows={4}
                  placeholder="What happened, and when?"
                  onChange={(event) => setDetails(event.target.value)}
                />
                <FieldDescription>
                  {details.length}/{MAX_DETAILS} characters. Only moderators read this. Leave out passwords and other
                  people&apos;s private information.
                </FieldDescription>
              </Field>
              {message ? (
                <Field orientation="horizontal" data-invalid={Boolean(consentError) || undefined}>
                  <Checkbox
                    id={`${id}-consent`}
                    checked={consent}
                    onCheckedChange={(value) => setConsent(value === true)}
                    aria-invalid={Boolean(consentError) || undefined}
                    aria-describedby={consentError ? `${id}-consent-error` : undefined}
                  />
                  <FieldContent>
                    <FieldLabel htmlFor={`${id}-consent`} className="font-normal">
                      Share this message with UniBridge moderators
                    </FieldLabel>
                    <FieldError id={`${id}-consent-error`}>{consentError}</FieldError>
                  </FieldContent>
                </Field>
              ) : null}
            </FieldGroup>
            <FormError message={report.isError ? errorMessage(report.error) : undefined} />
            <DialogFooter>
              <Button type="button" variant="outline" disabled={report.isPending} onClick={() => close(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={report.isPending}>
                {report.isPending ? <Spinner /> : null}
                Send report
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

/** "More actions" on a member's profile: Report and Block (each with its own dialog). */
/**
 * "…" for another member: Report and Block, plus "Remove connection" first when the page passes
 * `onRemoveConnection` (the profile, where removal is kept out of the main actions).
 */
export function MemberSafetyMenu({
  userId,
  name,
  onRemoveConnection,
}: {
  userId: string;
  name: string;
  onRemoveConnection?: () => void;
}) {
  const [dialog, setDialog] = useState<"report" | "block" | null>(null);
  return (
    <>
      {/* Non-modal so the dialog opened from it gets focus cleanly. */}
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="icon" aria-label={`More actions for ${name}`} className="max-sm:size-11">
            <MoreHorizontal />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-56">
          {onRemoveConnection ? (
            <>
              <DropdownMenuItem onSelect={onRemoveConnection}>
                <UserX /> Remove connection
              </DropdownMenuItem>
              <DropdownMenuSeparator />
            </>
          ) : null}
          <DropdownMenuItem onSelect={() => setDialog("report")}>
            <Flag /> Report {name}
          </DropdownMenuItem>
          <DropdownMenuItem variant="destructive" onSelect={() => setDialog("block")}>
            <ShieldBan /> Block {name}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <ReportDialog
        userId={userId}
        name={name}
        open={dialog === "report"}
        onOpenChange={(open) => setDialog(open ? "report" : null)}
        onBlock={() => setDialog("block")}
      />
      <BlockDialog userId={userId} name={name} open={dialog === "block"} onOpenChange={(open) => setDialog(open ? "block" : null)} />
    </>
  );
}
