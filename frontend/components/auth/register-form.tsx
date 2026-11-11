"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Info, MailCheck } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";

import { AuthHeader } from "@/components/auth/auth-header";
import { PasswordInput } from "@/components/auth/password-input";
import { FormError, SubmitButton } from "@/components/shared/form-error";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import { applyApiErrors } from "@/lib/forms";
import { rememberPostAuthPath } from "@/lib/post-auth-redirect";
import { PASSWORD_MIN, registerSchema, type RegisterValues } from "@/lib/validation/auth";

const EMAIL_SHAPE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Signing in, then the page where a signed-in member can request a new confirmation link. */
const RESEND_AFTER_SIGN_IN = `/login?next=${encodeURIComponent("/verify-email")}`;

export function RegisterForm() {
  // Where the visitor was headed (e.g. a university page); used after verification + onboarding.
  const next = useSearchParams().get("next");
  const loginHref = next ? `/login?next=${encodeURIComponent(next)}` : "/login";
  const [sentTo, setSentTo] = useState<string | null>(null);
  // The form is replaced by "Check your inbox": move focus to its heading so it's announced.
  const sentRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!sentTo) return;
    const heading = sentRef.current?.querySelector("h1");
    heading?.setAttribute("tabindex", "-1");
    heading?.focus();
  }, [sentTo]);
  // Unique per instance: Next keeps recently visited pages mounted (hidden), so fixed ids
  // like "email" would collide between /login, /register and /forgot-password.
  const uid = useId();
  const ids = { display_name: `${uid}-display_name`, email: `${uid}-email`, password: `${uid}-password`, age_confirmed: `${uid}-age_confirmed`, terms_accepted: `${uid}-terms_accepted` };
  const [checkedEmail, setCheckedEmail] = useState("");

  const form = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { display_name: "", email: "", password: "", age_confirmed: false, terms_accepted: false },
  });

  // Hint only (never blocks): suggest a personal address when this one belongs to a university.
  const domainCheck = useQuery({
    queryKey: qk.catalog.emailDomain(checkedEmail),
    queryFn: () =>
      unwrap(api.GET("/api/v1/email-domains/check", { params: { query: { email: checkedEmail } } })),
    enabled: EMAIL_SHAPE.test(checkedEmail),
    staleTime: 5 * 60_000,
  });

  const register = useMutation({
    mutationFn: (values: RegisterValues) =>
      unwrap(
        api.POST("/api/v1/auth/register", {
          body: { ...values, age_confirmed: true, terms_accepted: true },
        }),
      ),
    onSuccess: (_result, values) => {
      rememberPostAuthPath(next);
      setSentTo(values.email.trim());
    },
    onError: (error) => applyApiErrors(form, error, "We couldn't create your account. Please try again."),
  });

  if (sentTo) {
    // The API accepting the request doesn't mean the email arrived: say what was done, how long it
    // usually takes, and what to do if nothing comes. Resending needs a session (sign in first).
    return (
      <div className="space-y-6" ref={sentRef}>
        <AuthHeader
          icon={MailCheck}
          title="Check your inbox"
          description={
            <>
              We&apos;ve asked our email service to send a confirmation link to{" "}
              <span className="font-medium text-foreground [overflow-wrap:anywhere]">{sentTo}</span>. It usually
              arrives within a few minutes. The link works for 48 hours, and opening it signs you in on that device.
            </>
          }
        />
        <div className="space-y-2 rounded-xl border bg-card p-4 text-sm">
          <h2 className="font-medium">Nothing yet?</h2>
          <ul className="list-disc space-y-1 pl-5 text-pretty text-muted-foreground">
            <li>Give it a few minutes, and check your spam or junk folder.</li>
            <li>Check the address above. If it&apos;s wrong, use a different email.</li>
            <li>
              Still nothing?{" "}
              <Link href={RESEND_AFTER_SIGN_IN} className="font-medium text-primary-ink underline-offset-4 hover:underline">
                Sign in to request a new link
              </Link>
              . Earlier links stop working when you do.
            </li>
          </ul>
          <p className="text-pretty text-muted-foreground">
            If this address already has an account, it gets a reminder instead of a new link.
          </p>
        </div>
        {/* Signing in works before confirming; requesting a new link cancels the one on its way, so it isn't the main action. */}
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button asChild>
            <Link href={loginHref}>Sign in and start setting up</Link>
          </Button>
          <Button variant="outline" onClick={() => setSentTo(null)}>
            Use a different email
          </Button>
        </div>
      </div>
    );
  }

  const { errors } = form.formState;
  const institutional = domainCheck.data?.institutional ? domainCheck.data.university : null;
  const emailField = form.register("email");
  return (
    <>
      <AuthHeader
        title="Create your account"
        description="Free for students. Use a personal email; you can verify your university email later."
      />
      {/* Eligibility comes first, so nobody fills in the form before learning they can't use it.
          A standing note, not an alert: nothing went wrong, so it shouldn't interrupt. */}
      <Alert role="note" className="mb-6">
        <Info aria-hidden="true" />
        <AlertTitle>Accounts are for people 18 and older</AlertTitle>
        <AlertDescription>
          Under 18? You can still <Link href="/universities">browse universities</Link> and{" "}
          <Link href="/questions">read questions</Link> without an account.
        </AlertDescription>
      </Alert>
      <form noValidate onSubmit={form.handleSubmit((values) => register.mutate(values))} className="space-y-6">
        <FieldGroup>
          <Field data-invalid={Boolean(errors.display_name) || undefined}>
            <FieldLabel htmlFor={ids.display_name}>Name</FieldLabel>
            <Input
              id={ids.display_name}
              autoComplete="name"
              autoFocus
              aria-invalid={Boolean(errors.display_name) || undefined}
              {...form.register("display_name")}
            />
            <FieldDescription>Shown on your profile and posts. Use the name classmates know you by.</FieldDescription>
            <FieldError errors={[errors.display_name]} />
          </Field>
          <Field data-invalid={Boolean(errors.email) || undefined}>
            <FieldLabel htmlFor={ids.email}>Email</FieldLabel>
            <Input
              id={ids.email}
              type="email"
              autoComplete="email"
              aria-invalid={Boolean(errors.email) || undefined}
              {...emailField}
              onBlur={(event) => {
                void emailField.onBlur(event);
                setCheckedEmail(event.target.value.trim().toLowerCase());
              }}
            />
            <FieldError errors={[errors.email]} />
            {institutional ? (
              <Alert>
                <Info aria-hidden="true" />
                <AlertDescription>
                  This looks like a {institutional.short_name || institutional.name} address. We recommend a
                  personal email for your account so you keep access after you graduate. You can verify your
                  university email separately.
                </AlertDescription>
              </Alert>
            ) : null}
          </Field>
          <Field data-invalid={Boolean(errors.password) || undefined}>
            <FieldLabel htmlFor={ids.password}>Password</FieldLabel>
            <PasswordInput
              id={ids.password}
              autoComplete="new-password"
              aria-invalid={Boolean(errors.password) || undefined}
              {...form.register("password")}
            />
            <FieldDescription>At least {PASSWORD_MIN} characters. A short phrase works well.</FieldDescription>
            <FieldError errors={[errors.password]} />
          </Field>
          <Controller
            control={form.control}
            name="age_confirmed"
            render={({ field, fieldState }) => (
              <Field orientation="horizontal" data-invalid={fieldState.invalid || undefined}>
                <Checkbox
                  id={ids.age_confirmed}
                  checked={field.value}
                  onCheckedChange={(checked) => field.onChange(checked === true)}
                  aria-invalid={fieldState.invalid || undefined}
                />
                <FieldContent>
                  <FieldLabel htmlFor={ids.age_confirmed} className="font-normal">
                    I confirm I am 18 or older.
                  </FieldLabel>
                  <FieldError errors={[fieldState.error]} />
                </FieldContent>
              </Field>
            )}
          />
          <Controller
            control={form.control}
            name="terms_accepted"
            render={({ field, fieldState }) => (
              <Field orientation="horizontal" data-invalid={fieldState.invalid || undefined}>
                <Checkbox
                  id={ids.terms_accepted}
                  checked={field.value}
                  onCheckedChange={(checked) => field.onChange(checked === true)}
                  aria-invalid={fieldState.invalid || undefined}
                />
                <FieldContent>
                  <FieldLabel htmlFor={ids.terms_accepted} className="font-normal">
                    I agree to the terms and community guidelines.
                  </FieldLabel>
                  <FieldDescription>
                    Read the <Link href="/terms">terms</Link>, <Link href="/guidelines">guidelines</Link> and{" "}
                    <Link href="/privacy">privacy notes</Link>.
                  </FieldDescription>
                  <FieldError errors={[fieldState.error]} />
                </FieldContent>
              </Field>
            )}
          />
        </FieldGroup>
        <FormError message={errors.root?.message} />
        <SubmitButton pending={register.isPending} size="lg" className="w-full">
          Create account
        </SubmitButton>
        <p className="text-center text-sm text-muted-foreground">
          Already have an account?{" "}
          <Link href={loginHref} className="font-medium text-primary-ink hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </>
  );
}
