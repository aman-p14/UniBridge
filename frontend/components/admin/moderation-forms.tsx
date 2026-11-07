"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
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
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { ReportDecisionType, StaffUserRef, UserActionType, UserRole } from "@/lib/api/types";
import { ROLE_LABELS } from "@/lib/labels";

/** Mirrors the API limits (moderation settings); the server enforces them either way. */
export const MODERATOR_MAX_DAYS = 30;
export const ADMIN_MAX_DAYS = 365;

type Choice = ReportDecisionType | UserActionType;
const TIMED = new Set<Choice>(["restrict", "suspend"]);

const CHOICE_LABELS: Record<Choice, string> = {
  dismiss: "Dismiss: the report is unfounded",
  no_action: "Resolve without action",
  warn: "Warn the member",
  restrict: "Restrict for a number of days",
  suspend: "Suspend for a number of days",
  disable: "Disable the account (indefinitely)",
  reinstate: "Reinstate: lift the current restriction",
  hide_content: "Hide the post (restorable)",
  remove_content: "Remove the post (serious violation)",
};

function endDate(days: number): string {
  return new Intl.DateTimeFormat("en", { dateStyle: "medium" }).format(Date.now() + days * 86_400_000);
}

function confirmation(choice: Choice, name: string, days: number): { title: string; description: string; label: string } {
  const notice = `${name} gets a generic email and notification with the support address. They aren't told who reported them.`;
  switch (choice) {
    case "dismiss":
      return { title: "Dismiss this report?", description: "The report is closed as unfounded. Nobody is notified.", label: "Dismiss report" };
    case "no_action":
      return { title: "Resolve without action?", description: "The report is closed; nothing changes for the account and nobody is notified.", label: "Resolve" };
    case "warn":
      return { title: `Warn ${name}?`, description: `Nothing is restricted. ${notice}`, label: "Send warning" };
    case "restrict":
      return {
        title: `Restrict ${name} for ${days} day${days === 1 ? "" : "s"}?`,
        description: `Until ${endDate(days)} they can sign in but can't post, send requests or browse members. ${notice}`,
        label: "Restrict",
      };
    case "suspend":
      return {
        title: `Suspend ${name} for ${days} day${days === 1 ? "" : "s"}?`,
        description: `They're signed out everywhere and can't sign in until ${endDate(days)}. Their data is kept. ${notice}`,
        label: "Suspend",
      };
    case "disable":
      return {
        title: `Disable ${name}'s account?`,
        description: `They're signed out everywhere and can't sign in until an administrator reinstates them. Their data is kept. ${notice}`,
        label: "Disable account",
      };
    case "reinstate":
      return { title: `Reinstate ${name}?`, description: "The current restriction or suspension ends now, and they're told it was lifted.", label: "Reinstate" };
    case "hide_content":
      return {
        title: "Hide this post?",
        description: `Nobody but ${name} sees it until staff restore it. An accepted answer stops being accepted. They get a generic notice, never who reported them.`,
        label: "Hide post",
      };
    case "remove_content":
      return {
        title: "Remove this post?",
        description: `For serious violations. It's gone for everyone but ${name} and staff (staff can still restore it). They get a generic notice, never who reported them.`,
        label: "Remove post",
      };
  }
}

/**
 * Decide a report (``mode="report"``) or act on an account directly (``mode="user"``).
 * Consequential choices are confirmed in a dialog; success is shown only after the API answered.
 */
export function ModerationActionForm({
  mode,
  reportId,
  user,
  isAdmin,
  postReport = false,
}: {
  mode: "report" | "user";
  reportId?: string;
  user: StaffUserRef | null | undefined;
  isAdmin: boolean;
  /** A report about a question or answer that is still visible: offer hiding or removing it. */
  postReport?: boolean;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const [choice, setChoice] = useState<Choice | "">("");
  const [days, setDays] = useState("7");
  const [reason, setReason] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const maxDays = isAdmin ? ADMIN_MAX_DAYS : MODERATOR_MAX_DAYS;
  const name = user?.display_name ?? "this member";
  const accountGone = !user || user.deleted;
  const sanctioned = Boolean(user?.status && user.status !== "active");

  const options: Choice[] =
    mode === "report"
      ? [
          "dismiss",
          "no_action",
          ...(postReport ? (["hide_content", "remove_content"] as Choice[]) : []),
          ...(accountGone ? [] : (["warn", "restrict", "suspend"] as Choice[])),
          ...(isAdmin && !accountGone ? (["disable"] as Choice[]) : []),
        ]
      : ["warn", "restrict", "suspend", ...(isAdmin ? (["disable"] as Choice[]) : []), ...(sanctioned ? (["reinstate"] as Choice[]) : [])];

  const dayCount = Number(days);
  const timed = choice !== "" && TIMED.has(choice);
  const choiceError = submitted && !choice ? "Choose an action." : null;
  const daysError = submitted && timed && (!Number.isInteger(dayCount) || dayCount < 1 || dayCount > maxDays) ? `Enter 1 to ${maxDays} days.` : null;
  const reasonError = submitted && reason.trim().length < 3 ? "Write a short reason (it's kept in the audit trail)." : null;

  const act = useMutation({
    mutationFn: (): Promise<unknown> => {
      const body = { reason: reason.trim(), duration_days: timed ? dayCount : null };
      if (mode === "report") {
        return unwrap(
          api.POST("/api/v1/admin/reports/{report_id}/decision", {
            params: { path: { report_id: reportId! } },
            body: { ...body, decision: choice as ReportDecisionType },
          }),
        );
      }
      return unwrap(
        api.POST("/api/v1/admin/users/{user_id}/actions", {
          params: { path: { user_id: user!.id } },
          body: { ...body, action: choice as UserActionType },
        }),
      );
    },
    onSuccess: () => {
      setConfirming(false);
      toast.success(mode === "report" ? "Decision saved. The report is closed." : "Action saved.");
      setChoice("");
      setReason("");
      setSubmitted(false);
      void queryClient.invalidateQueries({ queryKey: qk.admin.all });
    },
    onError: () => setConfirming(false),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (!choice || reason.trim().length < 3 || (timed && (!Number.isInteger(dayCount) || dayCount < 1 || dayCount > maxDays))) return;
    act.reset();
    setConfirming(true);
  }

  const summary = choice ? confirmation(choice, name, dayCount) : null;
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <FieldGroup className="gap-4">
        <Field data-invalid={Boolean(choiceError) || undefined}>
          <FieldLabel htmlFor={`${id}-choice`}>{mode === "report" ? "Decision" : "Action"}</FieldLabel>
          <Select value={choice} onValueChange={(value) => setChoice(value as Choice)}>
            <SelectTrigger id={`${id}-choice`} className="h-9 w-full" aria-invalid={Boolean(choiceError) || undefined}>
              <SelectValue placeholder="Choose…" />
            </SelectTrigger>
            <SelectContent>
              {options.map((value) => (
                <SelectItem key={value} value={value}>
                  {CHOICE_LABELS[value]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {mode === "report" && accountGone ? (
            <FieldDescription>
              {postReport
                ? "The author's account no longer exists. You can still hide or remove the post, or close the report."
                : "The reported account no longer exists, so only closing the report is possible."}
            </FieldDescription>
          ) : null}
          <FieldError>{choiceError}</FieldError>
        </Field>
        {timed ? (
          <Field data-invalid={Boolean(daysError) || undefined}>
            <FieldLabel htmlFor={`${id}-days`}>Days</FieldLabel>
            <Input
              id={`${id}-days`}
              inputMode="numeric"
              value={days}
              maxLength={3}
              aria-invalid={Boolean(daysError) || undefined}
              onChange={(event) => setDays(event.target.value.replace(/\D/g, ""))}
              className="max-w-28"
            />
            <FieldDescription>
              Up to {maxDays} days{isAdmin ? "" : " for moderators (administrators can set longer)"}.
            </FieldDescription>
            <FieldError>{daysError}</FieldError>
          </Field>
        ) : null}
        <Field data-invalid={Boolean(reasonError) || undefined}>
          <FieldLabel htmlFor={`${id}-reason`}>Reason (staff only)</FieldLabel>
          <Textarea
            id={`${id}-reason`}
            value={reason}
            maxLength={1000}
            rows={3}
            aria-invalid={Boolean(reasonError) || undefined}
            onChange={(event) => setReason(event.target.value)}
          />
          <FieldDescription>Recorded with your name in the moderation history. The member never sees it.</FieldDescription>
          <FieldError>{reasonError}</FieldError>
        </Field>
      </FieldGroup>
      <FormError message={act.isError ? errorMessage(act.error) : undefined} />
      <Button type="submit" disabled={act.isPending}>
        {mode === "report" ? "Review decision" : "Review action"}
      </Button>
      {summary ? (
        <ConfirmDialog
          open={confirming}
          onOpenChange={(open) => {
            if (!act.isPending) setConfirming(open);
          }}
          title={summary.title}
          description={summary.description}
          confirmLabel={summary.label}
          destructive={choice === "restrict" || choice === "suspend" || choice === "disable" || choice === "remove_content"}
          pending={act.isPending}
          onConfirm={() => act.mutate()}
        />
      ) : null}
    </form>
  );
}

/** Admins only: change a member's role after confirming their own password (server re-checks). */
export function RoleForm({ user }: { user: StaffUserRef }) {
  const id = useId();
  const queryClient = useQueryClient();
  const [role, setRole] = useState<UserRole>(user.role ?? "user");
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const change = useMutation({
    mutationFn: async () => {
      await unwrap(api.POST("/api/v1/auth/reauth", { body: { password } }));
      return unwrap(
        api.PATCH("/api/v1/admin/users/{user_id}/role", { params: { path: { user_id: user.id } }, body: { role } }),
      );
    },
    onSuccess: (updated) => {
      setOpen(false);
      setPassword("");
      toast.success(`${updated.display_name ?? "The member"} is now ${ROLE_LABELS[updated.role ?? "user"]?.toLowerCase()}.`);
      void queryClient.invalidateQueries({ queryKey: qk.admin.all });
    },
  });
  return (
    <div className="space-y-3">
      <Field>
        <FieldLabel htmlFor={`${id}-role`}>Role</FieldLabel>
        <div className="flex flex-wrap gap-2">
          <Select value={role} onValueChange={(value) => setRole(value as UserRole)}>
            <SelectTrigger id={`${id}-role`} className="h-9 w-48">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(ROLE_LABELS).map(([value, text]) => (
                <SelectItem key={value} value={value}>
                  {text}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button type="button" variant="outline" disabled={role === user.role} onClick={() => setOpen(true)}>
            Change role
          </Button>
        </div>
        <FieldDescription>Moderators review reports and can restrict or suspend members for up to {MODERATOR_MAX_DAYS} days.</FieldDescription>
      </Field>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          if (!change.isPending) {
            setOpen(next);
            change.reset();
          }
        }}
      >
        <DialogContent className="sm:max-w-md">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (password) change.mutate();
            }}
            className="space-y-4"
          >
            <DialogHeader>
              <DialogTitle>
                Make {user.display_name ?? "this member"} {ROLE_LABELS[role]?.toLowerCase()}?
              </DialogTitle>
              <DialogDescription>Confirm with your password. Role changes are recorded in the audit log.</DialogDescription>
            </DialogHeader>
            <Field>
              <FieldLabel htmlFor={`${id}-password`}>Your password</FieldLabel>
              <Input
                id={`${id}-password`}
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </Field>
            <FormError message={change.isError ? errorMessage(change.error) : undefined} />
            <DialogFooter>
              <Button type="button" variant="outline" disabled={change.isPending} onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={change.isPending || !password}>
                {change.isPending ? <Spinner /> : null}
                Change role
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
