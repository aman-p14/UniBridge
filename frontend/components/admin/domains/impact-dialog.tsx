"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { toast } from "sonner";

import { actionErrorMessage } from "@/components/admin/domains/domain-ui";
import { useDomainAction } from "@/components/admin/domains/use-domain-action";
import { FormError } from "@/components/shared/form-error";
import { LineSkeleton } from "@/components/shared/states";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";

export type ImpactMode = "retire" | "revoke";

/**
 * Retire or revoke a domain (or revoke one institution link) after a **current** impact preview.
 *
 * Revoking needs a reason and the exact domain name typed back (D4b-2); the preview's token goes
 * with the decision, so the server refuses it if anything it describes changed (`impact_preview_stale`):
 * the dialog then fetches the new preview and asks again. Focus starts on Cancel.
 */
export function ImpactDialog({
  open,
  onOpenChange,
  mode,
  domain,
  domainId,
  university,
  run,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: ImpactMode;
  domain: string;
  domainId: string;
  university: { id: string; name: string } | null;
  run: <T>(op: () => Promise<T>) => Promise<T>;
}) {
  const id = useId();
  const router = useRouter();
  const [reason, setReason] = useState("");
  const [typed, setTyped] = useState("");
  const [staleNotice, setStaleNotice] = useState(false);
  const universityId = university?.id ?? null;

  const preview = useQuery({
    queryKey: qk.admin.domainImpact(domainId, universityId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/admin/email-domains/{domain_id}/impact", {
          params: { path: { domain_id: domainId }, query: { university_id: universityId ?? undefined } },
        }),
      ),
    enabled: open,
    staleTime: 0,
    gcTime: 0,
  });

  // Reset when the dialog closes (adjusting state on a prop change, not in an effect).
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (!open) {
      setReason("");
      setTyped("");
      setStaleNotice(false);
    }
  }

  const decide = useDomainAction({
    domainId,
    run,
    action: async (token: string) => {
      if (mode === "retire") {
        await unwrap(
          api.POST("/api/v1/admin/email-domains/{domain_id}/retire", {
            params: { path: { domain_id: domainId } },
            body: { reason: reason.trim(), preview_token: token },
          }),
        );
        return 0;
      }
      const body = { reason: reason.trim(), confirm_domain: typed.trim(), preview_token: token };
      const result = universityId
        ? await unwrap(
            api.POST("/api/v1/admin/email-domains/{domain_id}/links/{university_id}/revoke", {
              params: { path: { domain_id: domainId, university_id: universityId } },
              body,
            }),
          )
        : await unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/revoke", { params: { path: { domain_id: domainId } }, body }));
      return result.suspended;
    },
  });

  const reasonValid = reason.trim().length >= 3;
  const typedValid = mode === "retire" || typed.trim().toLowerCase().replace(/\.$/, "") === domain;
  const ready = preview.data != null && reasonValid && typedValid && !decide.isPending;
  const total = preview.data?.live_verifications ?? 0;
  const target = university ? `the link to ${university.name}` : domain;

  async function confirm() {
    if (!preview.data) return;
    setStaleNotice(false);
    try {
      const suspended = await decide.mutateAsync(preview.data.preview_token);
      onOpenChange(false);
      if (mode === "retire") {
        toast.success(`Retired ${domain}. Existing verifications stay until they expire.`);
      } else {
        toast.success(`Revoked ${target}. ${suspended} verification${suspended === 1 ? "" : "s"} suspended.`, {
          action: { label: "Open review queue", onClick: () => router.push("/admin/domains/reviews") },
        });
      }
    } catch (error) {
      if (isApiError(error) && error.code === "impact_preview_stale") {
        setStaleNotice(true);
        void preview.refetch();
      }
    }
  }

  const stale = decide.visibleError && isApiError(decide.visibleError) && decide.visibleError.code === "impact_preview_stale";
  return (
    <AlertDialog open={open} onOpenChange={(next) => !decide.isPending && onOpenChange(next)}>
      <AlertDialogContent className="sm:max-w-lg">
        <AlertDialogHeader>
          <AlertDialogTitle>{mode === "retire" ? `Retire ${domain}?` : `Revoke ${target}?`}</AlertDialogTitle>
          <AlertDialogDescription>
            {mode === "retire"
              ? "Retiring keeps every existing verification; they expire on schedule. Members can't verify or renew with this domain any more."
              : "Revoking suspends every verification made through it now. Their badges disappear everywhere at once, and each one goes to the review queue."}
          </AlertDialogDescription>
        </AlertDialogHeader>

        <section aria-labelledby={`${id}-impact`} className="space-y-2 rounded-lg border bg-muted/40 p-3 text-sm">
          <h3 id={`${id}-impact`} className="font-medium">
            {mode === "retire" ? "Current verifications (kept)" : "Verifications that would be suspended"}
          </h3>
          {preview.isLoading ? (
            <LineSkeleton lines={2} />
          ) : preview.isError || !preview.data ? (
            <div className="space-y-2">
              <FormError message={actionErrorMessage(preview.error)} />
              <Button type="button" variant="outline" size="sm" onClick={() => void preview.refetch()}>
                Load the preview again
              </Button>
            </div>
          ) : (
            <>
              <p aria-live="polite">
                <span className="text-lg font-semibold tabular-nums">{total}</span> verification{total === 1 ? "" : "s"}
                {total === 0 ? " right now." : ":"}
              </p>
              {total > 0 ? (
                <ul className="space-y-0.5">
                  {Object.entries(preview.data.by_institution).map(([name, count]) => (
                    <li key={name} className="flex justify-between gap-3">
                      <span>{name}</span>
                      <span className="tabular-nums">{count}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </>
          )}
        </section>

        {staleNotice || stale ? (
          <p role="alert" className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
            Something changed since you opened this preview. Review the new numbers above, then confirm again.
          </p>
        ) : decide.visibleError ? (
          <FormError message={actionErrorMessage(decide.visibleError)} />
        ) : null}

        <Field>
          <FieldLabel htmlFor={`${id}-reason`}>Reason</FieldLabel>
          <Textarea
            id={`${id}-reason`}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            maxLength={1000}
            rows={3}
            required
          />
          <FieldDescription>Recorded in this domain&apos;s history. Don&apos;t include anyone&apos;s email address.</FieldDescription>
        </Field>
        {mode === "revoke" ? (
          <Field>
            <FieldLabel htmlFor={`${id}-confirm`}>
              Type <span className="font-mono">{domain}</span> to confirm
            </FieldLabel>
            <Input
              id={`${id}-confirm`}
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              className="font-mono"
              aria-invalid={typed.length > 0 && !typedValid}
            />
          </Field>
        ) : null}

        <AlertDialogFooter>
          <AlertDialogCancel disabled={decide.isPending}>Cancel</AlertDialogCancel>
          <Button type="button" variant="destructive" disabled={!ready} onClick={() => void confirm()}>
            {decide.isPending ? <Spinner /> : null}
            {mode === "retire" ? "Retire domain" : university ? "Revoke link" : "Revoke domain"}
          </Button>
        </AlertDialogFooter>
        {mode === "revoke" ? (
          <p className="text-xs text-muted-foreground">
            Suspended verifications can be reviewed in the{" "}
            <Link href="/admin/domains/reviews" className="underline underline-offset-2">
              review queue
            </Link>
            .
          </p>
        ) : null}
      </AlertDialogContent>
    </AlertDialog>
  );
}
