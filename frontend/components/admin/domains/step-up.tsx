"use client";

import { useCallback, useId, useRef, useState, type ReactNode } from "react";

import { FormError } from "@/components/shared/form-error";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage, isApiError } from "@/lib/api/errors";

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

/**
 * A step-up method. Today only the password exists (`POST /auth/reauth`); an external sign-in
 * provider adds its own method here (for example a re-prompt that sets the same server marker),
 * without changing the hook or any caller (D4-3).
 */
interface StepUpMethod {
  id: "password";
  title: string;
}

const METHODS: StepUpMethod[] = [{ id: "password", title: "Confirm with your password" }];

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

export function StepUpDialog({
  open,
  onConfirmed,
  onCancel,
}: {
  open: boolean;
  onConfirmed: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  // Held only in this component's state while the dialog is open; never logged or stored.
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [submitting, setSubmitting] = useState(false);
  const method = METHODS[0]!;

  const reset = () => {
    setPassword("");
    setError(null);
    setSubmitting(false);
  };

  async function submit() {
    if (!password || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await unwrap(api.POST("/api/v1/auth/reauth", { body: { password } }));
      reset();
      onConfirmed();
    } catch (failure) {
      setPassword("");
      setError(failure);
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
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <DialogHeader>
            <DialogTitle>Confirm it&apos;s you</DialogTitle>
            <DialogDescription>
              This decision changes which school email addresses UniBridge trusts. {method.title} to continue; we&apos;ll then
              finish what you started.
            </DialogDescription>
          </DialogHeader>
          <FormError message={error ? stepUpErrorMessage(error) : undefined} />
          <Field>
            <FieldLabel htmlFor={`${id}-password`}>Your password</FieldLabel>
            <Input
              id={`${id}-password`}
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              autoFocus
            />
          </Field>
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
            <Button type="submit" disabled={!password || submitting}>
              {submitting ? <Spinner /> : null} Confirm
            </Button>
          </DialogFooter>
        </form>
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
