"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { toast } from "sonner";

import { actionErrorMessage, CopyRequestId, useStaffRole } from "@/components/admin/domains/domain-ui";
import { isStepUpCancelled, useStepUp } from "@/components/admin/domains/step-up";
import { FormError } from "@/components/shared/form-error";
import { RelativeTime } from "@/components/shared/relative-time";
import { LineSkeleton } from "@/components/shared/states";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";

/**
 * The school-email verification switch (D4c-2), for administrators. Pausing stops new codes and
 * confirmations of pending codes; existing verifications, staff review, revocation and suspension
 * are untouched. Every change needs a reason and step-up, and is recorded.
 */
export function VerificationSwitchCard() {
  const role = useStaffRole();
  const id = useId();
  const queryClient = useQueryClient();
  const stepUp = useStepUp();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const state = useQuery({
    queryKey: qk.admin.verificationSwitch,
    queryFn: () => unwrap(api.GET("/api/v1/admin/verification-switch")),
    enabled: role === "admin",
  });
  const change = useMutation({
    mutationFn: (paused: boolean) =>
      stepUp.run(() => unwrap(api.POST("/api/v1/admin/verification-switch", { body: { paused, reason: reason.trim() } }))),
    onSuccess: (next) => {
      queryClient.setQueryData(qk.admin.verificationSwitch, next);
      void queryClient.invalidateQueries({ queryKey: qk.verificationAvailability });
      toast.success(next.paused ? "New school-email verifications are paused." : "School-email verification is on again.");
      setOpen(false);
      setReason("");
    },
  });
  if (role !== "admin") return null;
  const paused = state.data?.paused ?? false;
  const error = change.error && !isStepUpCancelled(change.error) ? change.error : null;

  return (
    <Card>
      {stepUp.dialog}
      <CardHeader>
        <CardTitle as="h2" className="flex flex-wrap items-center gap-2">
          School-email verification
          {state.data ? <Badge variant={paused ? "warning" : "success"}>{paused ? "Paused" : "On"}</Badge> : null}
        </CardTitle>
        <CardDescription>
          {paused
            ? "New codes and confirmations are stopped. Existing verifications, review, revocation and suspension are unaffected."
            : "Members can request and confirm verification codes."}
        </CardDescription>
        {state.data && !state.data.forced ? (
          <CardAction>
            <Button
              type="button"
              size="sm"
              variant={paused ? "default" : "outline"}
              className="max-sm:h-11"
              onClick={() => {
                change.reset();
                setOpen(true);
              }}
            >
              {paused ? "Resume verification" : "Pause verification"}
            </Button>
          </CardAction>
        ) : null}
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        {state.isLoading ? (
          <LineSkeleton lines={1} />
        ) : state.isError ? (
          <FormError message={actionErrorMessage(state.error)} />
        ) : state.data ? (
          <>
            {state.data.forced ? (
              <p role="note" className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2">
                The server configuration is holding verification off (VERIFICATION_FORCE_PAUSED). It can&apos;t be turned on
                here until that setting is removed.
              </p>
            ) : null}
            {state.data.changed_at ? (
              <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                <span>
                  Last changed <RelativeTime value={state.data.changed_at} />
                  {state.data.reason ? ` · “${state.data.reason}”` : ""}
                </span>
                {state.data.request_id ? (
                  <span className="inline-flex items-center gap-1">
                    Request <CopyRequestId value={state.data.request_id} />
                  </span>
                ) : null}
              </p>
            ) : null}
          </>
        ) : null}
      </CardContent>

      <AlertDialog open={open} onOpenChange={(next) => !change.isPending && setOpen(next)}>
        <AlertDialogContent className="sm:max-w-md">
          <AlertDialogHeader>
            <AlertDialogTitle>{paused ? "Resume school-email verification?" : "Pause school-email verification?"}</AlertDialogTitle>
            <AlertDialogDescription>
              {paused
                ? "Members can request and confirm codes again."
                : "Members can't request new codes or confirm codes already sent. Nothing already verified changes, and staff review keeps working."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          {error ? <FormError message={actionErrorMessage(error)} /> : null}
          <Field>
            <FieldLabel htmlFor={`${id}-reason`}>Reason</FieldLabel>
            <Textarea id={`${id}-reason`} value={reason} onChange={(event) => setReason(event.target.value)} rows={2} maxLength={1000} />
            <FieldDescription>Recorded with your name and the time.</FieldDescription>
          </Field>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={change.isPending}>Cancel</AlertDialogCancel>
            <Button
              type="button"
              variant={paused ? "default" : "destructive"}
              disabled={change.isPending || reason.trim().length < 3}
              onClick={() => change.mutate(!paused)}
            >
              {change.isPending ? <Spinner /> : null} {paused ? "Resume" : "Pause"}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}
