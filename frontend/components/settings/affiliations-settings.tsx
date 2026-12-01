"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, EyeOff, GraduationCap, Info, MailCheck, Pencil, Plus, Send, Star, Trash2, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { MajorPicker, UniversityPicker, type UniversityOption } from "@/components/catalog/pickers";
import { membershipBadge } from "@/components/profile/own-profile-view";
import { VerificationBadge } from "@/components/shared/badges";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { FormError } from "@/components/shared/form-error";
import { EmptyState, ErrorState, LineSkeleton } from "@/components/shared/states";
import { SwitchRow } from "@/components/shared/switch-row";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useUniversityBySlug } from "@/hooks/use-catalog";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage, isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { MajorRef, MembershipOut, MembershipRelationship, VerificationStarted } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { toastError } from "@/lib/forms";
import { label, RELATIONSHIP_DESCRIPTIONS, RELATIONSHIP_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";
import {
  canStartVerification,
  deliveryNotice,
  deliveryStillMoving,
  domainFromAddress,
  explainVerification,
} from "@/lib/verification";

const EXPERIENCED = new Set<string>(["enrolled", "alumni"]);
const MAX_MEMBERSHIPS = 25; // MAX_MEMBERSHIPS_PER_USER in backend/app/services/memberships.py

function useInvalidateMemberships() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: qk.memberships });
    void queryClient.invalidateQueries({ queryKey: qk.me });
    void queryClient.invalidateQueries({ queryKey: qk.profile.me });
    void queryClient.invalidateQueries({ queryKey: qk.universities.all });
  };
}

function yearProblem(value: string): string | null {
  if (!value.trim()) return null;
  const year = Number(value);
  return Number.isInteger(year) && year >= 1950 && year <= 2100 ? null : "Enter a year between 1950 and 2100.";
}

interface MembershipFormValues {
  university: UniversityOption | null;
  relationship: MembershipRelationship;
  major: MajorRef | null;
  graduation_year: string;
  is_transfer: boolean;
  is_public: boolean;
}

/** Add (no `membership`) or edit an affiliation. The university can't change once added. */
function MembershipDialog({
  membership,
  open,
  onOpenChange,
  existingUniversityIds,
}: {
  membership?: MembershipOut;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  existingUniversityIds: string[];
}) {
  const invalidate = useInvalidateMemberships();
  const [values, setValues] = useState<MembershipFormValues>(() => ({
    university: membership?.university ?? null,
    relationship: membership?.relationship ?? "prospective",
    major: membership?.major ?? null,
    graduation_year: membership?.graduation_year ? String(membership.graduation_year) : "",
    is_transfer: membership?.is_transfer ?? false,
    is_public: membership?.is_public ?? false,
  }));
  const [submitted, setSubmitted] = useState(false);
  const patch = (changes: Partial<MembershipFormValues>) => setValues((current) => ({ ...current, ...changes }));
  const save = useMutation({
    mutationFn: () => {
      const common = {
        relationship: values.relationship,
        major_id: values.major?.id ?? null,
        graduation_year: values.graduation_year.trim() ? Number(values.graduation_year) : null,
        is_transfer: values.is_transfer,
      };
      if (membership) {
        return unwrap(
          api.PATCH("/api/v1/memberships/{membership_id}", {
            params: { path: { membership_id: membership.id } },
            body: { ...common, is_public: values.is_public },
          }),
        );
      }
      // New affiliations take the API's default visibility (public only for a primary enrolled/alumni one).
      return unwrap(api.POST("/api/v1/memberships", { body: { ...common, university_id: values.university!.id } }));
    },
    onSuccess: () => {
      invalidate();
      toast.success(membership ? "Affiliation updated." : "Affiliation added.");
      onOpenChange(false);
    },
  });
  const yearError = submitted ? yearProblem(values.graduation_year) : null;
  const universityError = submitted && !values.university ? "Choose a university." : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (yearProblem(values.graduation_year) || !values.university) return;
    save.mutate();
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <form onSubmit={submit} noValidate className="space-y-5">
          <DialogHeader>
            <DialogTitle>{membership ? `Edit ${membership.university.name}` : "Add a university"}</DialogTitle>
            <DialogDescription>
              {membership
                ? "Changing your relationship keeps your verification."
                : "Add where you study, studied, applied or are thinking of applying."}
            </DialogDescription>
          </DialogHeader>
          <FieldGroup className="gap-4">
            {!membership ? (
              <Field data-invalid={Boolean(universityError) || undefined}>
                <FieldLabel htmlFor="membership-university">University</FieldLabel>
                <UniversityPicker
                  id="membership-university"
                  value={values.university}
                  onChange={(university) => patch({ university })}
                  exclude={existingUniversityIds}
                  invalid={Boolean(universityError)}
                />
                <FieldError>{universityError}</FieldError>
              </Field>
            ) : null}
            <Field>
              <FieldLabel htmlFor="membership-relationship">Relationship</FieldLabel>
              <Select value={values.relationship} onValueChange={(value) => patch({ relationship: value as MembershipRelationship })}>
                <SelectTrigger id="membership-relationship" className="h-9 w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.entries(RELATIONSHIP_LABELS).map(([value, text]) => (
                    <SelectItem key={value} value={value}>
                      {text}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FieldDescription>{RELATIONSHIP_DESCRIPTIONS[values.relationship]}</FieldDescription>
            </Field>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field>
                <FieldLabel htmlFor="membership-major">Major (optional)</FieldLabel>
                <MajorPicker id="membership-major" value={values.major} onChange={(major) => patch({ major })} placeholder="Choose a major" />
              </Field>
              <Field data-invalid={Boolean(yearError) || undefined}>
                <FieldLabel htmlFor="membership-year">Graduation year (optional)</FieldLabel>
                <Input
                  id="membership-year"
                  inputMode="numeric"
                  maxLength={4}
                  value={values.graduation_year}
                  aria-invalid={Boolean(yearError) || undefined}
                  onChange={(event) => patch({ graduation_year: event.target.value.replace(/\D/g, "") })}
                />
                <FieldError>{yearError}</FieldError>
              </Field>
            </div>
            <Field orientation="horizontal">
              <Checkbox id="membership-transfer" checked={values.is_transfer} onCheckedChange={(checked) => patch({ is_transfer: checked === true })} />
              <FieldLabel htmlFor="membership-transfer" className="font-normal">
                I transferred here
              </FieldLabel>
            </Field>
            {membership ? (
              <SwitchRow
                id="membership-public"
                label="Show on my profile"
                description="Hidden affiliations are never shown and never used to match you."
                checked={values.is_public}
                onCheckedChange={(is_public) => patch({ is_public })}
              />
            ) : null}
          </FieldGroup>
          <FormError message={save.isError ? errorMessage(save.error) : undefined} />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? <Spinner /> : null}
              {membership ? "Save" : "Add university"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Asking UniBridge to review a domain it doesn't accept yet (D4c-1). Sends the domain only. */
function ReviewRequestPanel({
  membership,
  domain,
  onTryAnother,
}: {
  membership: MembershipOut;
  domain: string;
  onTryAnother: () => void;
}) {
  const school = membership.university.short_name || membership.university.name;
  const ask = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/domain-requests", { body: { university_id: membership.university.id, domain } })),
  });
  return (
    <div className="min-w-0 space-y-4">
      <div role="status" className="min-w-0 space-y-2 rounded-lg border border-info/30 bg-info/8 px-3 py-3 text-sm">
        {ask.isSuccess ? (
          <p>
            Thanks. We&apos;ll let you know if <span className="font-mono [overflow-wrap:anywhere]">{domain}</span> is accepted
            for {school}.
          </p>
        ) : (
          <>
            <p className="font-medium">
              We can&apos;t verify <span className="font-mono [overflow-wrap:anywhere]">{domain}</span> addresses for {school}{" "}
              yet.
            </p>
            <p className="text-muted-foreground">
              You can ask us to review this domain. We send the domain only; we don&apos;t keep your address. A request
              doesn&apos;t verify you.
            </p>
          </>
        )}
      </div>
      <FormError message={ask.isError ? errorMessage(ask.error) : undefined} />
      <DialogFooter className="sm:flex-wrap sm:justify-between">
        <Button type="button" variant="ghost" onClick={onTryAnother}>
          Try another address
        </Button>
        {!ask.isSuccess ? (
          <Button type="button" className="sm:ml-auto" onClick={() => ask.mutate()} disabled={ask.isPending}>
            {ask.isPending ? <Spinner /> : <Send />} Ask UniBridge to review this domain
          </Button>
        ) : null}
      </DialogFooter>
    </div>
  );
}

const PAUSED_COPY = "Verifying school emails is paused for now. Your existing verification isn't affected. Please try again later.";

function isPaused(error: unknown): boolean {
  return isApiError(error) && error.code === "verification_paused";
}

/** Two steps: send a code to a school address, then enter it (or open the emailed link). */
function VerifyDialog({
  membership,
  open,
  onOpenChange,
}: {
  membership: MembershipOut;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const invalidate = useInvalidateMemberships();
  const university = useUniversityBySlug(open ? membership.university.slug : null);
  const domains = university.data?.accepted_email_domains ?? [];
  const availability = useQuery({
    queryKey: qk.verificationAvailability,
    queryFn: () => unwrap(api.GET("/api/v1/verification/availability")),
    enabled: open,
    staleTime: 0,
  });
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [started, setStarted] = useState<VerificationStarted | null>(null);
  const [reviewDomain, setReviewDomain] = useState<string | null>(null);
  const send = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/memberships/{membership_id}/verify-email", {
          params: { path: { membership_id: membership.id } },
          body: { email: email.trim() },
        }),
      ),
    onSuccess: (result) => {
      setStarted(result);
      setCode("");
    },
    onError: (error) => {
      // D4c-1: offer a review only for a domain the server says can be reviewed; the domain is
      // taken from the typed address here, and only the domain is ever sent.
      const details = isApiError(error) ? (error.details as { can_request_review?: boolean } | null) : null;
      if (isApiError(error) && error.code === "domain_not_accepted" && details?.can_request_review) {
        setReviewDomain(domainFromAddress(email));
      }
    },
  });
  const confirm = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/verifications/confirm", { body: { verification_id: started!.verification_id, code: code.trim() } })),
    onSuccess: (verified) => {
      invalidate();
      toast.success(`Verified ${verified.verified_domain ?? "school"} email.`);
      onOpenChange(false);
    },
  });
  // D4e-5: where the code email is. Polls only while it's on its way and the dialog is open.
  const delivery = useQuery({
    queryKey: qk.verificationDelivery(started?.verification_id ?? ""),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/verifications/{verification_id}/delivery", {
          params: { path: { verification_id: started!.verification_id } },
        }),
      ),
    enabled: open && started !== null,
    refetchInterval: (query) => (deliveryStillMoving(query.state.data?.status) ? 4000 : false),
    retry: false,
  });
  const deliveryStatus = delivery.data?.status;
  const notice = deliveryNotice(deliveryStatus);
  const paused = availability.data?.paused === true || isPaused(send.error) || isPaused(confirm.error);
  const school = membership.university.short_name || membership.university.name;

  function tryAnother() {
    setReviewDomain(null);
    setEmail("");
    send.reset();
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Verify your {school} email</DialogTitle>
          <DialogDescription>
            We only record that you confirmed an address at the school&apos;s email domain. That shows you receive email
            there; it doesn&apos;t confirm enrollment or graduation. The address itself is never stored or shown.
          </DialogDescription>
        </DialogHeader>
        {paused ? (
          <p role="status" className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-3 text-sm">
            {PAUSED_COPY}
          </p>
        ) : reviewDomain ? (
          <ReviewRequestPanel membership={membership} domain={reviewDomain} onTryAnother={tryAnother} />
        ) : !started ? (
          <form
            noValidate
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (email.trim()) send.mutate();
            }}
          >
            <Field>
              <FieldLabel htmlFor="verify-email">School email</FieldLabel>
              <Input
                id="verify-email"
                type="email"
                autoComplete="off"
                value={email}
                maxLength={320}
                onChange={(event) => setEmail(event.target.value)}
                placeholder={domains[0] ? `you@${domains[0]}` : "you@college.edu"}
              />
              {domains.length > 0 ? <FieldDescription>Accepted: {domains.join(", ")}</FieldDescription> : null}
            </Field>
            <FormError message={send.isError ? errorMessage(send.error) : undefined} />
            <DialogFooter>
              <Button type="submit" disabled={send.isPending || !email.trim() || availability.isLoading}>
                {send.isPending ? <Spinner /> : <MailCheck />} Send code
              </Button>
            </DialogFooter>
          </form>
        ) : (
          <form
            noValidate
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (code.trim()) confirm.mutate();
            }}
          >
            <p className="text-sm">
              {deliveryStatus === undefined || deliveryStatus === "sending" ? "We're sending" : "We sent"} a 6-digit code to{" "}
              <span className="font-medium">{started.masked_email}</span>. It expires at{" "}
              {formatDate(started.expires_at, { timeStyle: "short" })}. You can also open the link in that email while signed in.
            </p>
            {notice ? (
              <div
                role="status"
                className={cn(
                  "flex flex-col items-start gap-2 rounded-lg border px-3 py-2 text-sm",
                  notice.tone === "warning" ? "border-warning/40 bg-warning/10" : "border-info/30 bg-info/8",
                )}
              >
                <span>{notice.text}</span>
                {notice.action === "retry" ? (
                  <Button type="button" size="sm" variant="outline" disabled={send.isPending} onClick={() => send.mutate()}>
                    {send.isPending ? <Spinner /> : <Send />} Send a new code
                  </Button>
                ) : null}
              </div>
            ) : null}
            <Field>
              <FieldLabel htmlFor="verify-code">Verification code</FieldLabel>
              <Input
                id="verify-code"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={code}
                onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))}
                className="font-mono tracking-widest"
              />
            </Field>
            <FormError message={confirm.isError ? errorMessage(confirm.error) : undefined} />
            <DialogFooter className="sm:justify-between">
              <Button type="button" variant="ghost" onClick={() => setStarted(null)}>
                Use a different email
              </Button>
              <Button type="submit" disabled={confirm.isPending || code.length !== 6}>
                {confirm.isPending ? <Spinner /> : <BadgeCheck />} Verify
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

/** The member's own explanation of a claim (D4c): paused, being reviewed, verify again, shared. */
function VerificationNote({ membership }: { membership: MembershipOut }) {
  const note = explainVerification(membership);
  if (!note) return null;
  const Icon = note.tone === "warning" ? TriangleAlert : Info;
  return (
    <p
      className={cn(
        "flex items-start gap-2 rounded-lg border px-3 py-2 text-sm",
        note.tone === "warning" ? "border-warning/40 bg-warning/10" : "border-info/30 bg-info/8",
      )}
    >
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span>{note.text}</span>
    </p>
  );
}

function MembershipCard({ membership, existingUniversityIds }: { membership: MembershipOut; existingUniversityIds: string[] }) {
  const { data: me } = useMe();
  const invalidate = useInvalidateMemberships();
  const [editing, setEditing] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [removing, setRemoving] = useState(false);
  const makePrimary = useMutation({
    mutationFn: () =>
      unwrap(
        api.PATCH("/api/v1/memberships/{membership_id}", {
          params: { path: { membership_id: membership.id } },
          body: { is_primary: true },
        }),
      ),
    onSuccess: () => {
      invalidate();
      toast.success(`${membership.university.name} is now your primary university.`);
    },
    onError: (error) => toastError(error),
  });
  const remove = useMutation({
    mutationFn: () =>
      unwrap(api.DELETE("/api/v1/memberships/{membership_id}", { params: { path: { membership_id: membership.id } } })),
    onSuccess: () => {
      setRemoving(false);
      invalidate();
      toast.success("Affiliation removed.");
    },
    onError: (error) => {
      setRemoving(false);
      toastError(error);
    },
  });
  const verified = membership.verification_status === "verified";
  const canVerify = canStartVerification(membership.verification_detail);
  const experienced = EXPERIENCED.has(membership.relationship);
  return (
    <Card>
      <CardHeader>
        <CardTitle as="h3" className="flex flex-wrap items-center gap-2">
          <Link href={`/universities/${membership.university.slug}`} className="hover:text-primary-ink hover:underline">
            {membership.university.name}
          </Link>
          {membership.is_primary ? (
            <Badge variant="brand">
              <Star aria-hidden="true" /> Primary
            </Badge>
          ) : null}
          {!membership.is_public ? (
            <Badge variant="muted">
              <EyeOff aria-hidden="true" /> Hidden from profile
            </Badge>
          ) : null}
        </CardTitle>
        <CardDescription>
          {[
            label(RELATIONSHIP_LABELS, membership.relationship),
            membership.major?.name,
            membership.graduation_year ? `Class of ${membership.graduation_year}` : null,
            membership.is_transfer ? "Transfer" : null,
          ]
            .filter(Boolean)
            .join(" · ")}
        </CardDescription>
        <CardAction>
          <Button variant="ghost" size="icon-sm" aria-label={`Edit ${membership.university.name}`} onClick={() => setEditing(true)}>
            <Pencil />
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <VerificationBadge affiliation={membershipBadge(membership)} />
          {membership.verification_expires_at && verified ? (
            <span className="text-muted-foreground">Renew by {formatDate(membership.verification_expires_at)}</span>
          ) : null}
        </div>
        <VerificationNote membership={membership} />
        <div className="flex flex-wrap gap-2">
          {canVerify ? (
            <Button
              size="sm"
              variant={experienced ? "default" : "outline"}
              disabled={!me?.email_verified}
              title={me?.email_verified ? undefined : "Confirm your account email first"}
              onClick={() => setVerifying(true)}
            >
              <MailCheck />{" "}
              {membership.verification_detail === "expired" || membership.verification_detail === "extended"
                ? "Renew verification"
                : membership.verification_detail === "needs_reverification"
                  ? "Verify again"
                  : "Verify school email"}
            </Button>
          ) : null}
          {!membership.is_primary ? (
            <Button size="sm" variant="outline" disabled={makePrimary.isPending} onClick={() => makePrimary.mutate()}>
              {makePrimary.isPending ? <Spinner /> : <Star />} Make primary
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setRemoving(true)}>
            <Trash2 /> Remove
          </Button>
        </div>
        {canVerify && !me?.email_verified ? (
          <p className="text-xs text-muted-foreground">Confirm your account email before verifying a school address.</p>
        ) : null}
      </CardContent>
      {editing ? (
        <MembershipDialog membership={membership} open={editing} onOpenChange={setEditing} existingUniversityIds={existingUniversityIds} />
      ) : null}
      {verifying ? <VerifyDialog membership={membership} open={verifying} onOpenChange={setVerifying} /> : null}
      <ConfirmDialog
        open={removing}
        onOpenChange={setRemoving}
        title={`Remove ${membership.university.name}?`}
        description={
          verified
            ? "Your verification for this university will be lost. You can add it again later, but you'd need to verify again."
            : "It will no longer appear on your profile or be used to match you."
        }
        confirmLabel="Remove"
        destructive
        pending={remove.isPending}
        onConfirm={() => remove.mutate()}
      />
    </Card>
  );
}

export function AffiliationsSettings() {
  const [adding, setAdding] = useState(false);
  const memberships = useQuery({
    queryKey: qk.memberships,
    queryFn: () => unwrap(api.GET("/api/v1/memberships")),
  });
  const ids = (memberships.data ?? []).map((m) => m.university.id);
  return (
    <>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-semibold">Universities & verification</h2>
          <p className="text-sm text-muted-foreground">
            Badges say exactly what was verified: a school email address, and when. They expire after a year.
          </p>
        </div>
        <Button onClick={() => setAdding(true)} disabled={(memberships.data?.length ?? 0) >= MAX_MEMBERSHIPS}>
          <Plus /> Add university
        </Button>
      </div>
      {memberships.isLoading ? (
        <LineSkeleton lines={4} />
      ) : memberships.isError ? (
        <ErrorState error={memberships.error} onRetry={() => void memberships.refetch()} />
      ) : !memberships.data || memberships.data.length === 0 ? (
        <EmptyState
          icon={GraduationCap}
          title="No universities yet"
          description="Add the university you attend or are considering to get better suggestions."
          action={
            <Button onClick={() => setAdding(true)}>
              <Plus /> Add university
            </Button>
          }
        />
      ) : (
        <div className="space-y-4">
          {memberships.data.map((membership) => (
            <MembershipCard key={membership.id} membership={membership} existingUniversityIds={ids} />
          ))}
        </div>
      )}
      {adding ? <MembershipDialog open={adding} onOpenChange={setAdding} existingUniversityIds={ids} /> : null}
    </>
  );
}
