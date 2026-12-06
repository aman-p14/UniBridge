"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useId } from "react";
import { useForm } from "react-hook-form";

import { PasswordInput } from "@/components/auth/password-input";
import { FormError, SubmitButton } from "@/components/shared/form-error";
import { Field, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { safeNextPath } from "@/lib/format";
import { applyApiErrors } from "@/lib/forms";
import { sessionMutationKey, startSession } from "@/lib/session-ending";
import { loginSchema, type LoginValues } from "@/lib/validation/auth";
import { suspensionMessage } from "@/lib/suspension";

/** Where to go after signing in: the validated `?next=` path, keeping any `#token=` fragment. */
function destination(next: string | null): string {
  return `${safeNextPath(next)}${window.location.hash}`;
}

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = searchParams.get("next");
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  // Unique per instance: Next keeps recently visited pages mounted (hidden), so fixed ids
  // like "email" would collide between /login, /register and /forgot-password.
  const uid = useId();
  const ids = { email: `${uid}-email`, password: `${uid}-password` };

  // Already signed in (e.g. opened /login from a bookmark): continue to the destination.
  useEffect(() => {
    if (me) router.replace(destination(next));
  }, [me, next, router]);

  const form = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  const login = useMutation({
    mutationKey: sessionMutationKey("login"),
    mutationFn: (values: LoginValues) => unwrap(api.POST("/api/v1/auth/login", { body: values })),
    onSuccess: (signedIn) => {
      // A different account may have been signed in before: nothing of it reaches this one.
      startSession(queryClient, signedIn);
      router.replace(destination(next));
    },
    onError: (error) => {
      if (isApiError(error) && error.code === "invalid_credentials") {
        form.setError("root", { type: "server", message: "That email and password don't match an account." });
        form.resetField("password");
        return;
      }
      const suspended = suspensionMessage(error);
      if (suspended) {
        form.setError("root", { type: "server", message: suspended });
        form.resetField("password");
        return;
      }
      applyApiErrors(form, error, "We couldn't sign you in. Please try again.");
    },
  });

  const { errors } = form.formState;
  return (
    <form noValidate onSubmit={form.handleSubmit((values) => login.mutate(values))} className="space-y-6">
      <FieldGroup>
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
        <Field data-invalid={Boolean(errors.password) || undefined}>
          <div className="flex items-center justify-between gap-2">
            <FieldLabel htmlFor={ids.password}>Password</FieldLabel>
            <Link href="/forgot-password" className="text-sm font-medium text-primary-ink hover:underline">
              Forgot password?
            </Link>
          </div>
          <PasswordInput
            id={ids.password}
            autoComplete="current-password"
            aria-invalid={Boolean(errors.password) || undefined}
            {...form.register("password")}
          />
          <FieldError errors={[errors.password]} />
        </Field>
      </FieldGroup>
      <FormError message={errors.root?.message} />
      <SubmitButton pending={login.isPending || login.isSuccess} size="lg" className="w-full">
        Sign in
      </SubmitButton>
      <p className="text-center text-sm text-muted-foreground">
        New to UniBridge?{" "}
        <Link
          href={next ? `/register?next=${encodeURIComponent(next)}` : "/register"}
          className="font-medium text-primary-ink hover:underline"
        >
          Create an account
        </Link>
      </p>
    </form>
  );
}
