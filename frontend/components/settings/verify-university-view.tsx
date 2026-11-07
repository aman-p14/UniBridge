"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, LinkIcon } from "lucide-react";
import Link from "next/link";

import { Container } from "@/components/layout/container";
import { FormError } from "@/components/shared/form-error";
import { LineSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { useHashToken, useResetOnNewToken } from "@/hooks/use-hash-token";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage, isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";

/** `/verify-university#token=…`: confirms an institutional email (signed in; the token is bound to the account). */
export function VerifyUniversityView() {
  const token = useHashToken();
  const queryClient = useQueryClient();
  const confirm = useMutation({
    mutationFn: (value: string) => unwrap(api.POST("/api/v1/verifications/confirm", { body: { token: value } })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.memberships });
      void queryClient.invalidateQueries({ queryKey: qk.me });
      void queryClient.invalidateQueries({ queryKey: qk.profile.me });
      void queryClient.invalidateQueries({ queryKey: qk.notifications.all });
    },
  });
  useResetOnNewToken(token, confirm.reset);
  const settings = (
    <Button variant="outline" asChild>
      <Link href="/settings/affiliations">Universities & verification</Link>
    </Button>
  );

  let content;
  if (token === undefined) content = <LineSkeleton lines={3} />;
  else if (token === null || (isApiError(confirm.error) && (confirm.error.code === "invalid_token" || confirm.error.status === 404 || confirm.error.status === 422))) {
    content = (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <LinkIcon className="size-4" aria-hidden="true" /> This verification link can’t be used
          </CardTitle>
          <CardDescription>
            Links expire after 30 minutes, work once, and only for the account that requested them. Request a new code
            from your affiliations.
          </CardDescription>
        </CardHeader>
        <CardFooter>{settings}</CardFooter>
      </Card>
    );
  } else if (confirm.isSuccess) {
    content = (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-success">
            <BadgeCheck className="size-5" aria-hidden="true" /> Verified {confirm.data.verified_domain} email
          </CardTitle>
          <CardDescription>
            Your {confirm.data.university.name} affiliation now shows a verification badge. We kept only the domain, not
            the address.
          </CardDescription>
        </CardHeader>
        <CardFooter className="gap-2">
          <Button asChild>
            <Link href="/dashboard">Go to dashboard</Link>
          </Button>
          {settings}
        </CardFooter>
      </Card>
    );
  } else {
    content = (
      <Card>
        <CardHeader>
          <CardTitle>Confirm your university email</CardTitle>
          <CardDescription>This adds a verification badge to your affiliation.</CardDescription>
        </CardHeader>
        <CardContent>
          <FormError message={confirm.isError ? errorMessage(confirm.error) : undefined} />
        </CardContent>
        <CardFooter>
          <Button disabled={confirm.isPending} onClick={() => confirm.mutate(token)}>
            {confirm.isPending ? <Spinner /> : <BadgeCheck />} Confirm
          </Button>
        </CardFooter>
      </Card>
    );
  }
  return (
    <Container size="narrow" className="py-10">
      {/* The visible title lives in the card; keep one page-level heading for navigation. */}
      <h1 className="sr-only">Verify your university email</h1>
      {content}
    </Container>
  );
}
