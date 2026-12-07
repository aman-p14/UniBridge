"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, LogOut, Monitor, TriangleAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Controller, useForm, type FieldValues, type Path, type UseFormReturn } from "react-hook-form";
import { toast } from "sonner";

import { ResendVerificationButton } from "@/components/auth/resend-verification-button";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { FormError, SubmitButton } from "@/components/shared/form-error";
import { RelativeTime } from "@/components/shared/relative-time";
import { ErrorState, LineSkeleton } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldContent, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import { applyApiErrors, toastError } from "@/lib/forms";
import { finishSessionEnd, sessionMutationKey } from "@/lib/session-ending";
import {
  changeEmailSchema,
  changePasswordSchema,
  deleteAccountSchema,
  PASSWORD_MIN,
  type ChangeEmailValues,
  type ChangePasswordValues,
  type DeleteAccountValues,
} from "@/lib/validation/auth";

/** A wrong current password is a 401 `invalid_credentials`: show it on the password field. */
function applyPasswordError<T extends FieldValues>(form: UseFormReturn<T>, field: Path<T>, error: unknown, fallback: string) {
  if (isApiError(error) && error.code === "invalid_credentials") {
    form.setError(field, { type: "server", message: "That password isn't right." });
    return;
  }
  applyApiErrors(form, error, fallback);
}

function PasswordField<T extends FieldValues>({
  id,
  form,
  name,
  label,
  autoComplete,
  hint,
}: {
  /** Unique per page: several forms here have a field called `password`. */
  id: string;
  form: UseFormReturn<T>;
  name: Path<T>;
  label: string;
  autoComplete: string;
  hint?: string;
}) {
  const error = form.formState.errors[name];
  return (
    <Field data-invalid={Boolean(error) || undefined}>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Input id={id} type="password" autoComplete={autoComplete} aria-invalid={Boolean(error) || undefined} {...form.register(name)} />
      {hint ? <FieldDescription>{hint}</FieldDescription> : null}
      <FieldError errors={[error as { message?: string } | undefined]} />
    </Field>
  );
}

function EmailCard() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const [pendingEmail, setPendingEmail] = useState<string | null>(null);
  const form = useForm<ChangeEmailValues>({
    resolver: zodResolver(changeEmailSchema),
    defaultValues: { new_email: "", password: "" },
  });
  const change = useMutation({
    mutationFn: (values: ChangeEmailValues) => unwrap(api.POST("/api/v1/auth/change-email", { body: values })),
    onSuccess: (_result, values) => {
      setPendingEmail(values.new_email.trim());
      form.reset();
      void queryClient.invalidateQueries({ queryKey: qk.me });
    },
    onError: (error) => {
      if (isApiError(error) && error.code === "email_taken") {
        form.setError("new_email", { type: "server", message: error.message });
        return;
      }
      applyPasswordError(form, "password", error, "We couldn't start the change. Please try again.");
    },
  });
  if (!me) return null;
  const { errors } = form.formState;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Email</CardTitle>
        <CardDescription>Used to sign in and for notifications. Never shown to other members.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="flex flex-wrap items-center gap-3">
          <p className="font-medium">{me.email}</p>
          {me.email_verified ? (
            <Badge variant="success">
              <BadgeCheck aria-hidden="true" /> Confirmed
            </Badge>
          ) : (
            <>
              <Badge variant="warning">Not confirmed</Badge>
              <ResendVerificationButton email={me.email} size="sm" />
            </>
          )}
        </div>
        {pendingEmail ? (
          <p role="status" className="rounded-lg bg-muted p-3 text-sm">
            We sent a confirmation link to <span className="font-medium">{pendingEmail}</span>. Your email changes once you open it.
            We also let {me.email} know.
          </p>
        ) : null}
        <form noValidate onSubmit={form.handleSubmit((values) => change.mutate(values))} className="space-y-4">
          <FieldGroup className="gap-4 sm:grid sm:grid-cols-2">
            <Field data-invalid={Boolean(errors.new_email) || undefined}>
              <FieldLabel htmlFor="account-new-email">New email</FieldLabel>
              <Input id="account-new-email" type="email" autoComplete="email" aria-invalid={Boolean(errors.new_email) || undefined} {...form.register("new_email")} />
              <FieldError errors={[errors.new_email]} />
            </Field>
            <PasswordField id="change-email-password" form={form} name="password" label="Current password" autoComplete="current-password" />
          </FieldGroup>
          <FormError message={errors.root?.message} />
          <SubmitButton pending={change.isPending} variant="outline">
            Change email
          </SubmitButton>
        </form>
      </CardContent>
    </Card>
  );
}

function PasswordCard() {
  const queryClient = useQueryClient();
  const form = useForm<ChangePasswordValues>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: { current_password: "", new_password: "", confirm: "" },
  });
  const change = useMutation({
    mutationFn: (values: ChangePasswordValues) =>
      unwrap(
        api.POST("/api/v1/auth/change-password", {
          body: { current_password: values.current_password, new_password: values.new_password },
        }),
      ),
    onSuccess: () => {
      form.reset();
      void queryClient.invalidateQueries({ queryKey: qk.sessions });
      toast.success("Password changed. Your other devices were signed out.");
    },
    onError: (error) => applyPasswordError(form, "current_password", error, "We couldn't change your password."),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Password</CardTitle>
        <CardDescription>Changing it signs you out everywhere except this device.</CardDescription>
      </CardHeader>
      <CardContent>
        <form noValidate onSubmit={form.handleSubmit((values) => change.mutate(values))} className="space-y-4">
          <FieldGroup className="gap-4">
            <PasswordField id="change-password-current" form={form} name="current_password" label="Current password" autoComplete="current-password" />
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <PasswordField id="change-password-new" form={form} name="new_password" label="New password" autoComplete="new-password" hint={`At least ${PASSWORD_MIN} characters.`} />
              <PasswordField id="change-password-confirm" form={form} name="confirm" label="Confirm new password" autoComplete="new-password" />
            </div>
          </FieldGroup>
          <FormError message={form.formState.errors.root?.message} />
          <SubmitButton pending={change.isPending} variant="outline">
            Change password
          </SubmitButton>
        </form>
      </CardContent>
    </Card>
  );
}

/** "Chrome on macOS"-style label from a user agent, without parsing libraries. */
function deviceLabel(userAgent: string | null | undefined): string {
  if (!userAgent) return "Unknown device";
  const browser = /Edg\//.test(userAgent)
    ? "Edge"
    : /Firefox\//.test(userAgent)
      ? "Firefox"
      : /Chrome\//.test(userAgent)
        ? "Chrome"
        : /Safari\//.test(userAgent)
          ? "Safari"
          : null;
  const os = /iPhone|iPad/.test(userAgent)
    ? "iOS"
    : /Android/.test(userAgent)
      ? "Android"
      : /Mac OS X/.test(userAgent)
        ? "macOS"
        : /Windows/.test(userAgent)
          ? "Windows"
          : /Linux/.test(userAgent)
            ? "Linux"
            : null;
  if (browser && os) return `${browser} on ${os}`;
  return browser ?? os ?? userAgent.slice(0, 60);
}

function SessionsCard() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const sessions = useQuery({
    queryKey: qk.sessions,
    queryFn: () => unwrap(api.GET("/api/v1/auth/sessions")),
  });
  const revoke = useMutation({
    mutationKey: sessionMutationKey("revoke-session"),
    mutationFn: ({ id }: { id: string; current: boolean }) =>
      unwrap(api.DELETE("/api/v1/auth/sessions/{session_id}", { params: { path: { session_id: id } } })),
    onSuccess: (_result, { current }) => {
      if (current) {
        finishSessionEnd(queryClient);
        router.replace("/login");
        return;
      }
      void queryClient.invalidateQueries({ queryKey: qk.sessions });
      toast.success("Signed out of that device.");
    },
    onError: (error) => toastError(error, "We couldn't sign out that device."),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Where you’re signed in</CardTitle>
        <CardDescription>Sign out of any device you don’t recognize, then change your password.</CardDescription>
      </CardHeader>
      <CardContent>
        {sessions.isLoading ? (
          <LineSkeleton lines={3} />
        ) : sessions.isError ? (
          <ErrorState error={sessions.error} onRetry={() => void sessions.refetch()} />
        ) : (
          <ul className="divide-y">
            {(sessions.data ?? []).map((session) => (
              <li key={session.id} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
                <Monitor className="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    {deviceLabel(session.user_agent)}
                    {session.current ? <Badge variant="brand">This device</Badge> : null}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Signed in <RelativeTime value={session.created_at} /> · last active <RelativeTime value={session.last_seen_at} />
                  </p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={revoke.isPending && revoke.variables?.id === session.id}
                  onClick={() => revoke.mutate({ id: session.id, current: Boolean(session.current) })}
                >
                  {revoke.isPending && revoke.variables?.id === session.id ? <Spinner /> : <LogOut />}
                  Sign out
                </Button>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function DeleteAccountCard() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const form = useForm<DeleteAccountValues>({
    resolver: zodResolver(deleteAccountSchema),
    defaultValues: { password: "", delete_content: false },
  });
  const remove = useMutation({
    mutationKey: sessionMutationKey("delete-account"),
    mutationFn: (values: DeleteAccountValues) => unwrap(api.POST("/api/v1/users/me/delete", { body: values })),
    onSuccess: () => {
      setConfirming(false);
      finishSessionEnd(queryClient);
      toast.success("Your account was deleted.");
      router.replace("/");
    },
    onError: (error) => {
      setConfirming(false);
      applyPasswordError(form, "password", error, "We couldn't delete your account.");
    },
  });
  return (
    <Card className="ring-destructive/30">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-destructive">
          <TriangleAlert className="size-4" aria-hidden="true" /> Delete account
        </CardTitle>
        <CardDescription>
          Permanently deletes your profile, affiliations, saved items and sessions. This can’t be undone.
        </CardDescription>
      </CardHeader>
      <form noValidate onSubmit={form.handleSubmit(() => setConfirming(true))}>
        <CardContent className="space-y-4">
          <PasswordField id="delete-account-password" form={form} name="password" label="Confirm with your password" autoComplete="current-password" />
          <Controller
            control={form.control}
            name="delete_content"
            render={({ field }) => (
              <Field orientation="horizontal">
                <Checkbox id="account-delete-content" checked={field.value} onCheckedChange={(checked) => field.onChange(checked === true)} />
                <FieldContent>
                  <FieldLabel htmlFor="account-delete-content" className="font-normal">
                    Also delete my public questions and answers
                  </FieldLabel>
                  <FieldDescription>Otherwise they stay up without your name, so others can still learn from them.</FieldDescription>
                </FieldContent>
              </Field>
            )}
          />
          <FormError message={form.formState.errors.root?.message} />
        </CardContent>
        <CardFooter className="mt-4 border-t py-3">
          <SubmitButton pending={remove.isPending} variant="destructive">
            Delete my account
          </SubmitButton>
        </CardFooter>
      </form>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Delete your account permanently?"
        description="Your profile disappears immediately and you'll be signed out. We'll email you a receipt."
        confirmLabel="Delete account"
        destructive
        pending={remove.isPending}
        onConfirm={() => remove.mutate(form.getValues())}
      />
    </Card>
  );
}

export function AccountSettings() {
  return (
    <>
      <EmailCard />
      <PasswordCard />
      <SessionsCard />
      <DeleteAccountCard />
    </>
  );
}
