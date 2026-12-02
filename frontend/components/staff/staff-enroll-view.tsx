"use client";

import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, KeyRound } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";

import { FormError } from "@/components/shared/form-error";
import { EmptyState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useHashToken } from "@/hooks/use-hash-token";
import { enrollPasskey, isPasskeyCancelled } from "@/lib/staff-passkeys";

/**
 * Staff passkey setup (security plan, stage C), from a one-time link an administrator issues with
 * `python -m app.scripts.staff_access enroll`. The token travels in the URL fragment (never sent
 * to a server log) and is removed from the address bar once read.
 */
export function StaffEnrollView() {
  const id = useId();
  const token = useHashToken();
  const [label, setLabel] = useState("");
  const enroll = useMutation({ mutationFn: () => enrollPasskey(token ?? "", label.trim()) });

  if (token === undefined) return null;
  if (!token) {
    return (
      <EmptyState
        icon={KeyRound}
        title="This setup link isn't complete"
        description="Open the full link you were sent. Each link works once, for 24 hours; ask an administrator for a new one."
      />
    );
  }
  if (enroll.isSuccess) {
    return (
      <EmptyState
        icon={CheckCircle2}
        title="Passkey added"
        description="You can now sign in to the staff tools with it."
        action={
          <Button asChild>
            <Link href="/admin">Go to staff tools</Link>
          </Button>
        }
      />
    );
  }
  const failed = enroll.isError && !isPasskeyCancelled(enroll.error);
  return (
    <Card className="mx-auto max-w-md">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="size-5 text-muted-foreground" aria-hidden="true" />
          Set up your staff passkey
        </CardTitle>
        <CardDescription>
          Staff tools are opened with a passkey: your device&apos;s fingerprint, face or screen-lock check, or a security key.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            enroll.mutate();
          }}
        >
          <FormError
            message={failed ? "We couldn't add that passkey. The link may have expired or been used; ask for a new one." : undefined}
          />
          <Field>
            <FieldLabel htmlFor={`${id}-label`}>Name this passkey (optional)</FieldLabel>
            <Input
              id={`${id}-label`}
              value={label}
              maxLength={80}
              placeholder="Work laptop"
              onChange={(event) => setLabel(event.target.value)}
            />
            <FieldDescription>Helps you recognize it later if you need to remove it.</FieldDescription>
          </Field>
          <Button type="submit" className="w-full" disabled={enroll.isPending}>
            {enroll.isPending ? <Spinner /> : <KeyRound />} Create passkey
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
