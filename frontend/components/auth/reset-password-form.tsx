"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, KeyRound } from "lucide-react";
import Link from "next/link";
import { useId } from "react";
import { useForm } from "react-hook-form";

import { AuthHeader } from "@/components/auth/auth-header";
import { PasswordInput } from "@/components/auth/password-input";
import { TokenLoading, TokenProblem } from "@/components/auth/token-states";
import { FormError, SubmitButton } from "@/components/shared/form-error";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { useHashToken, useResetOnNewToken } from "@/hooks/use-hash-token";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { applyApiErrors } from "@/lib/forms";
import { finishSessionEnd, sessionMutationKey } from "@/lib/session-ending";
import { PASSWORD_MIN, resetPasswordSchema, type ResetPasswordValues } from "@/lib/validation/auth";

const requestNewLink = (
  <Button asChild>
    <Link href="/forgot-password">Request a new link</Link>
  </Button>
);

export function ResetPasswordForm() {
  const token = useHashToken();
  const queryClient = useQueryClient();
  // Unique per instance: Next keeps recently visited pages mounted (hidden), so fixed ids
  // like "email" would collide between /login, /register and /forgot-password.
  const uid = useId();
  const ids = { password: `${uid}-password`, confirm: `${uid}-confirm` };
  const form = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { password: "", confirm: "" },
  });
  const reset = useMutation({
    mutationKey: sessionMutationKey("reset-password"),
    mutationFn: (values: ResetPasswordValues) =>
      unwrap(api.POST("/api/v1/auth/reset-password", { body: { token: token ?? "", password: values.password } })),
    onSuccess: () => {
      // Every session (including this browser's) was signed out.
      finishSessionEnd(queryClient);
    },
    onError: (error) => applyApiErrors(form, error, "We couldn't reset your password. Please try again."),
  });
  useResetOnNewToken(token, reset.reset);

  if (token === undefined) return <TokenLoading />;
  if (token === null) {
    return (
      <TokenProblem
        title="This reset link is incomplete"
        description="Open the link from your email again, or request a new one."
        action={requestNewLink}
      />
    );
  }
  if (reset.isError && isApiError(reset.error) && reset.error.code === "invalid_token") {
    return (
      <TokenProblem
        title="This reset link has expired"
        description="Reset links work once and expire after 60 minutes. Request a new one to continue."
        action={requestNewLink}
      />
    );
  }
  if (reset.isSuccess) {
    return (
      <div className="space-y-6">
        <AuthHeader
          icon={CircleCheck}
          title="Password updated"
          description="Your new password is set. For your security, we signed you out everywhere, including this device."
        />
        <Button asChild size="lg">
          <Link href="/login">Sign in</Link>
        </Button>
      </div>
    );
  }

  const { errors } = form.formState;
  return (
    <>
      <AuthHeader icon={KeyRound} title="Choose a new password" description="You'll be signed out of every device after the change." />
      <form noValidate onSubmit={form.handleSubmit((values) => reset.mutate(values))} className="space-y-6">
        <FieldGroup>
          <Field data-invalid={Boolean(errors.password) || undefined}>
            <FieldLabel htmlFor={ids.password}>New password</FieldLabel>
            <PasswordInput
              id={ids.password}
              autoComplete="new-password"
              autoFocus
              aria-invalid={Boolean(errors.password) || undefined}
              {...form.register("password")}
            />
            <FieldDescription>At least {PASSWORD_MIN} characters.</FieldDescription>
            <FieldError errors={[errors.password]} />
          </Field>
          <Field data-invalid={Boolean(errors.confirm) || undefined}>
            <FieldLabel htmlFor={ids.confirm}>Confirm new password</FieldLabel>
            <PasswordInput
              id={ids.confirm}
              autoComplete="new-password"
              aria-invalid={Boolean(errors.confirm) || undefined}
              {...form.register("confirm")}
            />
            <FieldError errors={[errors.confirm]} />
          </Field>
        </FieldGroup>
        <FormError message={errors.root?.message} />
        <SubmitButton pending={reset.isPending} size="lg" className="w-full">
          Update password
        </SubmitButton>
      </form>
    </>
  );
}
