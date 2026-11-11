"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { KeyRound, MailCheck } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";
import { useForm } from "react-hook-form";

import { AuthHeader } from "@/components/auth/auth-header";
import { FormError, SubmitButton } from "@/components/shared/form-error";
import { Button } from "@/components/ui/button";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api, unwrap } from "@/lib/api/client";
import { applyApiErrors } from "@/lib/forms";
import { forgotPasswordSchema, type ForgotPasswordValues } from "@/lib/validation/auth";

export function ForgotPasswordForm() {
  const [sentTo, setSentTo] = useState<string | null>(null);
  // Unique per instance: Next keeps recently visited pages mounted (hidden), so fixed ids
  // like "email" would collide between /login, /register and /forgot-password.
  const uid = useId();
  const ids = { email: `${uid}-email` };
  const form = useForm<ForgotPasswordValues>({
    resolver: zodResolver(forgotPasswordSchema),
    defaultValues: { email: "" },
  });
  const request = useMutation({
    mutationFn: (values: ForgotPasswordValues) =>
      unwrap(api.POST("/api/v1/auth/forgot-password", { body: values })),
    onSuccess: (_result, values) => setSentTo(values.email.trim()),
    onError: (error) => applyApiErrors(form, error, "We couldn't send the email. Please try again."),
  });

  if (sentTo) {
    // The API answers the same way whether or not the account exists (no enumeration).
    return (
      <div className="space-y-6">
        <AuthHeader
          icon={MailCheck}
          title="Check your inbox"
          description={
            <>
              If an account exists for <span className="font-medium text-foreground [overflow-wrap:anywhere]">{sentTo}</span>,
              we&apos;ve asked our email service to send it a link to reset your password. It usually arrives within a
              few minutes; check your spam folder if it doesn&apos;t. The link works once and expires in 60 minutes.
            </>
          }
        />
        <Button asChild variant="outline">
          <Link href="/login">Back to sign in</Link>
        </Button>
      </div>
    );
  }

  const { errors } = form.formState;
  return (
    <>
      <AuthHeader
        icon={KeyRound}
        title="Reset your password"
        description="Enter the email you sign in with and we'll send you a reset link."
      />
      <form noValidate onSubmit={form.handleSubmit((values) => request.mutate(values))} className="space-y-6">
        <Field data-invalid={Boolean(errors.email) || undefined}>
          <FieldLabel htmlFor={ids.email}>Email</FieldLabel>
          <Input
            id={ids.email}
            type="email"
            autoComplete="email"
            autoFocus
            aria-invalid={Boolean(errors.email) || undefined}
            {...form.register("email")}
          />
          <FieldError errors={[errors.email]} />
        </Field>
        <FormError message={errors.root?.message} />
        <SubmitButton pending={request.isPending} size="lg" className="w-full">
          Send reset link
        </SubmitButton>
        <p className="text-center text-sm text-muted-foreground">
          Remembered it?{" "}
          <Link href="/login" className="font-medium text-primary-ink hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </>
  );
}
