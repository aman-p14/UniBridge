"use client";

import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";

import { actionErrorMessage } from "@/components/admin/domains/domain-ui";
import { StaffInstitutionPicker } from "@/components/admin/domains/institution-picker";
import { useDomainAction } from "@/components/admin/domains/use-domain-action";
import { FormError } from "@/components/shared/form-error";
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
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { DomainAssociationScope, DomainEvidenceKind, EmailDomainDetail, EvidenceOut, StaffInstitutionOut } from "@/lib/api/types";
import { EVIDENCE_KIND_HELP, EVIDENCE_KIND_LABELS, LINK_SCOPE_LABELS } from "@/lib/labels";

type Run = <T>(op: () => Promise<T>) => Promise<T>;

/** A decision that needs a written reason (reject a domain, remove a link). */
export function ReasonDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  destructive = false,
  pending,
  error,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  confirmLabel: string;
  destructive?: boolean;
  pending: boolean;
  error: unknown;
  onConfirm: (reason: string) => void;
}) {
  const id = useId();
  const [reason, setReason] = useState("");
  // Reset when the dialog closes (adjusting state on a prop change, not in an effect).
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (!open) setReason("");
  }
  return (
    <AlertDialog open={open} onOpenChange={(next) => !pending && onOpenChange(next)}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        {error ? <FormError message={actionErrorMessage(error)} /> : null}
        <Field>
          <FieldLabel htmlFor={`${id}-reason`}>Reason</FieldLabel>
          <Textarea id={`${id}-reason`} value={reason} onChange={(event) => setReason(event.target.value)} maxLength={1000} rows={3} />
          <FieldDescription>At least 3 characters. Recorded in the history.</FieldDescription>
        </Field>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={pending}>Cancel</AlertDialogCancel>
          <Button type="button" variant={destructive ? "destructive" : "default"} disabled={pending || reason.trim().length < 3} onClick={() => onConfirm(reason.trim())}>
            {pending ? <Spinner /> : null} {confirmLabel}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/** Propose a link from this domain to an institution (grants nothing until an admin approves). */
export function ProposeLinkDialog({
  open,
  onOpenChange,
  domain,
  run,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  domain: EmailDomainDetail;
  run: Run;
}) {
  const id = useId();
  const [institution, setInstitution] = useState<StaffInstitutionOut | null>(null);
  const [scope, setScope] = useState<DomainAssociationScope>("institution");
  const [groupId, setGroupId] = useState("");
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (!open) {
      setInstitution(null);
      setScope("institution");
      setGroupId("");
    }
  }
  const groups = useQuery({
    queryKey: qk.admin.institutionGroups({ picker: true }),
    queryFn: () => unwrap(api.GET("/api/v1/admin/institution-groups", { params: { query: { limit: 100 } } })),
    enabled: open && scope === "shared",
  });
  const propose = useDomainAction({
    domainId: domain.id,
    run,
    action: () =>
      unwrap(
        api.POST("/api/v1/admin/email-domains/{domain_id}/links", {
          params: { path: { domain_id: domain.id } },
          body: { university_id: institution!.id, scope, group_id: scope === "shared" ? groupId : undefined },
        }),
      ),
    success: () => `Link to ${institution?.name ?? "the institution"} proposed. It grants nothing until approved.`,
  });
  const ready = institution !== null && (scope === "institution" || groupId !== "") && !propose.isPending;
  const dismissedCandidate = domain.dismissed_by_import || domain.rediscovered;
  return (
    <Dialog open={open} onOpenChange={(next) => !propose.isPending && onOpenChange(next)}>
      <DialogContent className="sm:max-w-lg">
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (ready) propose.mutate(undefined, { onSuccess: () => onOpenChange(false) });
          }}
        >
          <DialogHeader>
            <DialogTitle>Propose a link for {domain.domain}</DialogTitle>
            <DialogDescription>
              A proposed link grants nothing. An administrator approves it only with evidence about that institution (or its
              district or system).
            </DialogDescription>
          </DialogHeader>
          {dismissedCandidate ? <DismissedCandidateNotice /> : null}
          {propose.visibleError ? <FormError message={actionErrorMessage(propose.visibleError)} /> : null}
          <Field>
            <FieldLabel htmlFor={`${id}-institution`}>Institution</FieldLabel>
            <StaffInstitutionPicker id={`${id}-institution`} value={institution} onChange={setInstitution} />
            <FieldDescription>Unpublished drafts are included and marked.</FieldDescription>
          </Field>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Scope</legend>
            <RadioGroup value={scope} onValueChange={(value) => setScope(value as DomainAssociationScope)}>
              {(["institution", "shared"] as const).map((value) => (
                <label key={value} className="flex min-h-11 cursor-pointer items-center gap-3 text-sm sm:min-h-0">
                  <RadioGroupItem value={value} id={`${id}-${value}`} />
                  {LINK_SCOPE_LABELS[value]}
                </label>
              ))}
            </RadioGroup>
            {scope === "shared" ? (
              <p className="text-sm text-muted-foreground">
                A shared district or system domain verifies that mailbox, not a specific campus.
              </p>
            ) : null}
          </fieldset>
          {scope === "shared" ? (
            <Field>
              <FieldLabel htmlFor={`${id}-group`}>District or system</FieldLabel>
              <Select value={groupId} onValueChange={setGroupId}>
                <SelectTrigger id={`${id}-group`} className="w-full">
                  <SelectValue placeholder={groups.isLoading ? "Loading…" : "Choose the organization"} />
                </SelectTrigger>
                <SelectContent>
                  {(groups.data?.items ?? []).map((group) => (
                    <SelectItem key={group.id} value={group.id}>
                      {group.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          ) : null}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={propose.isPending}>
              Cancel
            </Button>
            <Button type="submit" disabled={!ready}>
              {propose.isPending ? <Spinner /> : null} Propose link
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** The D4a requirement: proposing a link doesn't stop a later import from rediscovering it. */
export function DismissedCandidateNotice() {
  return (
    <p role="note" className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
      This candidate was dismissed automatically by an import rollback and may be rediscovered by a later import. Proposing a
      link doesn&apos;t prevent that; add evidence or reject it to keep it reviewed.
    </p>
  );
}

const SUBJECT_DOMAIN = "domain";

/** Append-only evidence. A correction is a new item that names the one it replaces. */
/** YYYY-MM-DD in the viewer's own calendar (``toISOString`` would give tomorrow in the evening, west of UTC). */
export function localDateInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function EvidenceForm({
  domain,
  run,
  supersedes,
  onDone,
}: {
  domain: EmailDomainDetail;
  run: Run;
  supersedes?: EvidenceOut | null;
  onDone?: () => void;
}) {
  const id = useId();
  const today = localDateInput(new Date());
  const [kind, setKind] = useState<DomainEvidenceKind>("student_it_documentation");
  const [reference, setReference] = useState("");
  const [captured, setCaptured] = useState(today);
  const [summary, setSummary] = useState("");
  const [subject, setSubject] = useState<string>(SUBJECT_DOMAIN);
  const subjects: [string, string][] = [
    [SUBJECT_DOMAIN, "The domain in general"],
    ...domain.link_details.map((link): [string, string] => [`u:${link.university_id}`, link.university_name]),
    ...Array.from(new Map(domain.link_details.filter((l) => l.group_id).map((l) => [l.group_id!, l.group_name ?? "District or system"]))).map(
      ([groupId, name]): [string, string] => [`g:${groupId}`, name],
    ),
  ];
  const add = useDomainAction({
    domainId: domain.id,
    run,
    action: () =>
      unwrap(
        api.POST("/api/v1/admin/email-domains/{domain_id}/evidence", {
          params: { path: { domain_id: domain.id } },
          body: {
            kind,
            reference: reference.trim(),
            captured_at: new Date(`${captured}T12:00:00Z`).toISOString(),
            summary: summary.trim() || undefined,
            university_id: subject.startsWith("u:") ? subject.slice(2) : undefined,
            group_id: subject.startsWith("g:") ? subject.slice(2) : undefined,
            supersedes_id: supersedes?.id,
          },
        }),
      ),
    success: () => (supersedes ? "Correction added. The earlier evidence is marked superseded." : "Evidence added."),
  });
  const ready = reference.trim().length >= 3 && captured !== "" && !add.isPending;
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready) return;
        add.mutate(undefined, {
          onSuccess: () => {
            setReference("");
            setSummary("");
            onDone?.();
          },
        });
      }}
    >
      {supersedes ? (
        <p className="text-sm text-muted-foreground">
          Correcting: {EVIDENCE_KIND_LABELS[supersedes.kind]} · {supersedes.reference}
        </p>
      ) : null}
      {add.visibleError ? <FormError message={actionErrorMessage(add.visibleError)} /> : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field>
          <FieldLabel htmlFor={`${id}-kind`}>Kind</FieldLabel>
          <Select value={kind} onValueChange={(value) => setKind(value as DomainEvidenceKind)}>
            <SelectTrigger id={`${id}-kind`} className="w-full max-sm:h-11">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(EVIDENCE_KIND_LABELS).map(([value, text]) => (
                <SelectItem key={value} value={value}>
                  {text}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <FieldDescription>{EVIDENCE_KIND_HELP[kind]}</FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor={`${id}-subject`}>About</FieldLabel>
          <Select value={subject} onValueChange={setSubject}>
            <SelectTrigger id={`${id}-subject`} className="w-full max-sm:h-11">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {subjects.map(([value, text]) => (
                <SelectItem key={value} value={value}>
                  {text}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <FieldDescription>Approving a link needs evidence about that institution (or its district or system).</FieldDescription>
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-[1fr_12rem]">
        <Field>
          <FieldLabel htmlFor={`${id}-reference`}>Reference</FieldLabel>
          <Input
            id={`${id}-reference`}
            value={reference}
            onChange={(event) => setReference(event.target.value)}
            placeholder="https://it.example.edu/student-email"
            maxLength={500}
            className="max-sm:h-11"
          />
          <FieldDescription>A URL, or a reference to a stored document.</FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor={`${id}-captured`}>Captured on</FieldLabel>
          <Input id={`${id}-captured`} type="date" value={captured} max={today} onChange={(event) => setCaptured(event.target.value)} className="max-sm:h-11" />
        </Field>
      </div>
      <Field>
        <FieldLabel htmlFor={`${id}-summary`}>Summary (optional)</FieldLabel>
        <Textarea id={`${id}-summary`} value={summary} onChange={(event) => setSummary(event.target.value)} maxLength={2000} rows={3} />
        <FieldDescription>Don&apos;t include anyone&apos;s email address or personal details.</FieldDescription>
      </Field>
      <Button type="submit" disabled={!ready}>
        {add.isPending ? <Spinner /> : null} {supersedes ? "Add correction" : "Add evidence"}
      </Button>
    </form>
  );
}
