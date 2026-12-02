"use client";

import { KeyRound } from "lucide-react";
import { useCallback, useRef, useState, type ReactNode } from "react";

import { FormError } from "@/components/shared/form-error";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { errorMessage, isApiError } from "@/lib/api/errors";
import { isPasskeyCancelled, stepUpWithPasskey } from "@/lib/staff-passkeys";

/** The backend's explicit "confirm it's you" signal. Nothing else opens the step-up dialog. */
export function isStepUpRequired(error: unknown): boolean {
  return isApiError(error) && error.status === 403 && error.code === "reauth_required";
}

/** Thrown when the person closes the step-up dialog: callers stay silent (nothing went wrong). */
export class StepUpCancelledError extends Error {
  constructor() {
    super("Step-up cancelled");
    this.name = "StepUpCancelledError";
  }
}

export function isStepUpCancelled(error: unknown): boolean {
  return error instanceof StepUpCancelledError;
}

type Pending = { resolve: () => void; reject: (error: Error) => void };

/**
 * `run(op)`: runs `op`; if, and only if, the backend answers `reauth_required`, asks the person to
 * confirm it's them and retries `op` **once**. Any other error (including a 401 or another 403)
 * is passed through unchanged. Render `dialog` once in the component.
 */
export function useStepUp(): { run: <T>(op: () => Promise<T>) => Promise<T>; dialog: ReactNode } {
  const [pending, setPending] = useState<Pending | null>(null);
  const pendingRef = useRef<Pending | null>(null);

  const run = useCallback(async <T,>(op: () => Promise<T>): Promise<T> => {
    try {
      return await op();
    } catch (error) {
      if (!isStepUpRequired(error)) throw error;
      await new Promise<void>((resolve, reject) => {
        const next = { resolve, reject };
        pendingRef.current = next;
        setPending(next);
      });
      return op(); // once: a second reauth_required (or any error) is the caller's to show
    }
  }, []);

  const close = (outcome: "done" | "cancelled") => {
    const current = pendingRef.current;
    pendingRef.current = null;
    setPending(null);
    if (!current) return;
    if (outcome === "done") current.resolve();
    else current.reject(new StepUpCancelledError());
  };

  return {
    run,
    dialog: <StepUpDialog open={pending !== null} onConfirmed={() => close("done")} onCancel={() => close("cancelled")} />,
  };
}

/**
 * Staff step-up (security plan, stage C): a fresh check with the staff member's passkey, valid
 * five minutes. The staff service verifies it and the database records it; a password re-check
 * on the public service doesn't count.
 */
export function StepUpDialog({
  open,
  onConfirmed,
  onCancel,
}: {
  open: boolean;
  onConfirmed: () => void;
  onCancel: () => void;
}) {
  const [error, setError] = useState<unknown>(null);
  const [submitting, setSubmitting] = useState(false);

  const reset = () => {
    setError(null);
    setSubmitting(false);
  };

  async function confirm() {
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await stepUpWithPasskey();
      reset();
      onConfirmed();
    } catch (failure) {
      setError(isPasskeyCancelled(failure) ? null : failure);
      setSubmitting(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !submitting) {
          reset();
          onCancel();
        }
      }}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Confirm it&apos;s you</DialogTitle>
          <DialogDescription>
            This decision changes what UniBridge trusts. Confirm with your passkey; we&apos;ll then finish what you
            started.
          </DialogDescription>
        </DialogHeader>
        <FormError message={error ? stepUpErrorMessage(error) : undefined} />
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            disabled={submitting}
            onClick={() => {
              reset();
              onCancel();
            }}
          >
            Cancel
          </Button>
          <Button type="button" disabled={submitting} onClick={() => void confirm()} autoFocus>
            {submitting ? <Spinner /> : <KeyRound />} Use passkey
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function stepUpErrorMessage(error: unknown): string {
  if (isApiError(error) && error.code === "rate_limited") return rateLimitMessage(error);
  return errorMessage(error);
}

export function rateLimitMessage(error: unknown): string {
  const details = isApiError(error) ? (error.details as { retry_after_seconds?: number } | null) : null;
  const seconds = details?.retry_after_seconds ?? 0;
  const minutes = Math.max(1, Math.ceil(seconds / 60));
  return `Too many attempts in a short time. Try again in ${minutes} minute${minutes === 1 ? "" : "s"}.`;
}
