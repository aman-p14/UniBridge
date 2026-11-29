"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Info, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { AdminError } from "@/components/admin/admin-ui";
import { DismissedCandidateNotice, EvidenceForm, ProposeLinkDialog, ReasonDialog } from "@/components/admin/domains/domain-forms";
import {
  actionErrorMessage,
  CopyRequestId,
  DomainStatusBadge,
  LinkStatusBadge,
  type StaffRole,
  useStaffRole,
} from "@/components/admin/domains/domain-ui";
import { ImpactDialog, type ImpactMode } from "@/components/admin/domains/impact-dialog";
import { useStepUp } from "@/components/admin/domains/step-up";
import { useDomainAction } from "@/components/admin/domains/use-domain-action";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { FormError } from "@/components/shared/form-error";
import { RelativeTime } from "@/components/shared/relative-time";
import { CardListSkeleton } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { DomainLinkOut, EmailDomainDetail, EvidenceOut } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import {
  DOMAIN_EVENT_LABELS,
  DOMAIN_SOURCE_LABELS,
  DOMAIN_STATUS_LABELS,
  EVIDENCE_KIND_LABELS,
  label,
  LINK_SCOPE_LABELS,
  LINK_STATUS_LABELS,
  VERIFICATION_RECORD_STATE_LABELS,
  VERIFICATION_STATE_REASON_LABELS,
} from "@/lib/labels";
import { cn } from "@/lib/utils";

type Run = <T>(op: () => Promise<T>) => Promise<T>;

const QUALIFYING_NEEDED = "Needs institution-authored evidence (student IT documentation or institutional confirmation).";
const ADMIN_ONLY = "Only administrators make this decision.";

function hasQualifyingFor(domain: EmailDomainDetail, link?: DomainLinkOut): boolean {
  return domain.evidence_items.some(
    (item) =>
      item.qualifies &&
      !item.superseded &&
      (!link ||
        (link.scope === "shared" ? item.group_id != null && item.group_id === link.group_id : item.university_id === link.university_id)),
  );
}

/** Why an action can't be taken now, or null when it can (the server re-checks everything). */
export function approveBlocker(domain: EmailDomainDetail, role: StaffRole | null): string | null {
  if (role !== "admin") return ADMIN_ONLY;
  if (domain.status !== "pending_review") return "Only a domain under review can be approved.";
  if (!hasQualifyingFor(domain)) return QUALIFYING_NEEDED;
  return null;
}

export function linkApproveBlocker(domain: EmailDomainDetail, link: DomainLinkOut, role: StaffRole | null): string | null {
  if (role !== "admin") return ADMIN_ONLY;
  if (link.status !== "proposed") return null;
  if (!["pending_review", "approved"].includes(domain.status)) return "The domain must be under review or approved first.";
  if (!hasQualifyingFor(domain, link)) {
    return link.scope === "shared"
      ? "Needs institution-authored evidence about this district or system."
      : `Needs institution-authored evidence about ${link.university_name}.`;
  }
  return null;
}

function Banner({ tone = "info", children }: { tone?: "info" | "warning"; children: ReactNode }) {
  const Icon = tone === "warning" ? ShieldAlert : Info;
  return (
    <p
      role="note"
      className={cn(
        "flex items-start gap-2 rounded-lg border px-3 py-2 text-sm",
        tone === "warning" ? "border-warning/40 bg-warning/10" : "border-info/30 bg-info/8",
      )}
    >
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span>{children}</span>
    </p>
  );
}

/** One action button, or (when it can't be taken) the same button disabled with the reason. */
function ActionButton({
  children,
  blocker,
  onClick,
  variant = "outline",
}: {
  children: ReactNode;
  blocker: string | null;
  onClick: () => void;
  variant?: "outline" | "default" | "destructive";
}) {
  const reasonId = `reason-${String(children).toLowerCase().replace(/[^a-z]+/g, "-")}`;
  return (
    <div className="space-y-1">
      <Button type="button" variant={variant} disabled={blocker !== null} onClick={onClick} aria-describedby={blocker ? reasonId : undefined} className="max-sm:h-11">
        {children}
      </Button>
      {blocker ? (
        <p id={reasonId} className="max-w-56 text-xs text-muted-foreground">
          {blocker}
        </p>
      ) : null}
    </div>
  );
}

function Actions({ domain, role, run }: { domain: EmailDomainDetail; role: StaffRole | null; run: Run }) {
  const router = useRouter();
  const [dialog, setDialog] = useState<null | "approve" | "reject" | "reopen" | "subdomains" | "link" | "reconsider" | ImpactMode>(null);
  const path = { params: { path: { domain_id: domain.id } } };
  // D4c-2: a revoked name comes back only as a new record that an administrator opens on purpose.
  const reconsider = useDomainAction({
    domainId: domain.id,
    run,
    action: (reason: string) =>
      unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/reconsider", { ...path, body: { reason } })),
    success: () => `Reconsideration opened for ${domain.domain}. Add fresh evidence before approving.`,
  });
  const review = useDomainAction({
    domainId: domain.id,
    run,
    action: () => unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/review", path)),
    success: () => `Review started for ${domain.domain}.`,
  });
  const approve = useDomainAction({
    domainId: domain.id,
    run,
    action: () => unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/approve", path)),
    success: () => `Approved ${domain.domain}. Members verify through it only where a link is approved too.`,
  });
  const reject = useDomainAction({
    domainId: domain.id,
    run,
    action: (reason: string) => unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/reject", { ...path, body: { reason } })),
    success: () => `Rejected ${domain.domain}.`,
  });
  const reopen = useDomainAction({
    domainId: domain.id,
    run,
    action: () => unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/reopen", path)),
    success: () => `${domain.domain} is under review again.`,
  });
  const subdomains = useDomainAction({
    domainId: domain.id,
    run,
    action: () =>
      unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/subdomains", { ...path, body: { allow: !domain.allow_subdomains } })),
    success: () => (domain.allow_subdomains ? "Only the exact domain is accepted now." : "Subdomains are accepted now."),
  });
  const admin = role === "admin";
  const live = domain.status !== "retired" && domain.status !== "revoked";
  const closeOn = (done: boolean) => done && setDialog(null);
  const error = review.visibleError ?? approve.visibleError ?? reopen.visibleError ?? subdomains.visibleError;

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">Decisions</CardTitle>
        <CardDescription>
          {admin
            ? "Approving, rejecting, retiring and revoking ask you to confirm it's you."
            : "Moderators review candidates and collect evidence. Administrators make the trust decisions."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {error ? <FormError message={actionErrorMessage(error)} /> : null}
        <div className="flex flex-wrap items-start gap-3">
          {domain.status === "discovered" ? (
            <ActionButton blocker={null} onClick={() => review.mutate(undefined)}>
              Start review
            </ActionButton>
          ) : null}
          {live ? (
            <ActionButton blocker={null} onClick={() => setDialog("link")}>
              Propose link
            </ActionButton>
          ) : null}
          {admin && domain.status === "pending_review" ? (
            <ActionButton variant="default" blocker={approveBlocker(domain, role)} onClick={() => setDialog("approve")}>
              Approve
            </ActionButton>
          ) : null}
          {!admin && domain.status === "pending_review" ? (
            <ActionButton blocker={ADMIN_ONLY} onClick={() => undefined}>
              Approve
            </ActionButton>
          ) : null}
          {admin && (domain.status === "discovered" || domain.status === "pending_review") ? (
            <ActionButton blocker={null} onClick={() => setDialog("reject")}>
              Reject
            </ActionButton>
          ) : null}
          {admin && domain.status === "rejected" ? (
            <ActionButton blocker={null} onClick={() => setDialog("reopen")}>
              Reopen for review
            </ActionButton>
          ) : null}
          {admin && domain.status === "pending_review" ? (
            <ActionButton blocker={null} onClick={() => setDialog("subdomains")}>
              {domain.allow_subdomains ? "Accept the exact domain only" : "Accept subdomains"}
            </ActionButton>
          ) : null}
          {admin && domain.status === "approved" ? (
            <>
              <ActionButton blocker={null} onClick={() => setDialog("retire")}>
                Retire
              </ActionButton>
              <ActionButton variant="destructive" blocker={null} onClick={() => setDialog("revoke")}>
                Revoke
              </ActionButton>
            </>
          ) : null}
          {admin && domain.status === "revoked" ? (
            <ActionButton blocker={null} onClick={() => setDialog("reconsider")}>
              Reconsider
            </ActionButton>
          ) : null}
        </div>
        {domain.status === "revoked" ? (
          <p className="text-xs text-muted-foreground">
            Revoked is final for this record. Reconsidering opens a new record under review; it needs fresh qualifying evidence
            and never restores suspended verifications.
          </p>
        ) : null}
        {domain.status === "approved" ? (
          <p className="text-xs text-muted-foreground">Subdomain policy can change only during review. Changing it now needs a new review.</p>
        ) : null}
      </CardContent>

      <ConfirmDialog
        open={dialog === "approve"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={`Approve ${domain.domain}?`}
        description="Approval confirms, with institution-authored evidence, that this domain is used for institutional email. Members can verify through it only where an institution link is approved as well. It never confirms anyone's enrollment."
        confirmLabel="Approve"
        pending={approve.isPending}
        onConfirm={() => approve.mutate(undefined, { onSettled: () => setDialog(null) })}
      />
      <ConfirmDialog
        open={dialog === "reopen"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={`Reopen ${domain.domain} for review?`}
        description="It goes back to pending review. Nothing is trusted until it's approved with evidence."
        confirmLabel="Reopen"
        pending={reopen.isPending}
        onConfirm={() => reopen.mutate(undefined, { onSettled: () => setDialog(null) })}
      />
      <ConfirmDialog
        open={dialog === "subdomains"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={domain.allow_subdomains ? "Accept the exact domain only?" : "Accept subdomains?"}
        description={
          domain.allow_subdomains
            ? `Only addresses at ${domain.domain} itself will be accepted.`
            : `Addresses at any subdomain (for example students.${domain.domain}) will be accepted too. Only allow this if the institution issues them to its own members.`
        }
        confirmLabel="Change policy"
        pending={subdomains.isPending}
        onConfirm={() => subdomains.mutate(undefined, { onSettled: () => setDialog(null) })}
      />
      <ReasonDialog
        open={dialog === "reject"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={`Reject ${domain.domain}?`}
        description="A rejected domain is never accepted for verification. It can be reopened for review later."
        confirmLabel="Reject"
        destructive
        pending={reject.isPending}
        error={reject.visibleError}
        onConfirm={(reason) => reject.mutate(reason, { onSuccess: () => closeOn(true) })}
      />
      <ReasonDialog
        open={dialog === "reconsider"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={`Reconsider ${domain.domain}?`}
        description="A new record opens under review, with no evidence and no approved link. This revoked record and its history stay as they are."
        confirmLabel="Open reconsideration"
        pending={reconsider.isPending}
        error={reconsider.visibleError}
        onConfirm={(reason) =>
          reconsider.mutate(reason, {
            onSuccess: (fresh) => {
              setDialog(null);
              router.push(`/admin/domains/${fresh.id}`);
            },
          })
        }
      />
      <ProposeLinkDialog open={dialog === "link"} onOpenChange={(open) => !open && setDialog(null)} domain={domain} run={run} />
      <ImpactDialog
        open={dialog === "retire" || dialog === "revoke"}
        onOpenChange={(open) => !open && setDialog(null)}
        mode={dialog === "revoke" ? "revoke" : "retire"}
        domain={domain.domain}
        domainId={domain.id}
        university={null}
        run={run}
      />
    </Card>
  );
}

function LinkActions({ domain, link, role, run }: { domain: EmailDomainDetail; link: DomainLinkOut; role: StaffRole | null; run: Run }) {
  const [dialog, setDialog] = useState<null | "approve" | "remove" | "revoke">(null);
  const path = { params: { path: { domain_id: domain.id, university_id: link.university_id } } };
  const approve = useDomainAction({
    domainId: domain.id,
    run,
    action: () => unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/links/{university_id}/approve", path)),
    success: (result) =>
      `Link to ${link.university_name} approved.` +
      (result.restored || result.needs_fresh_verification
        ? ` ${result.restored} earlier verification${result.restored === 1 ? "" : "s"} restored, ${result.needs_fresh_verification} need${result.needs_fresh_verification === 1 ? "s" : ""} a fresh verification.`
        : ""),
  });
  const remove = useDomainAction({
    domainId: domain.id,
    run,
    action: (reason: string) =>
      unwrap(api.POST("/api/v1/admin/email-domains/{domain_id}/links/{university_id}/remove", { ...path, body: { reason } })),
    success: () => `Link to ${link.university_name} removed.`,
  });
  // A revoked domain is final: its verifications are already suspended, so its links offer nothing.
  if (role !== "admin" || domain.status === "revoked" || link.status === "removed" || link.status === "revoked") return null;
  const blocker = linkApproveBlocker(domain, link, role);
  return (
    <div className="flex flex-wrap gap-2">
      {link.status === "proposed" ? (
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="max-sm:h-11"
          disabled={blocker !== null || approve.isPending}
          title={blocker ?? undefined}
          aria-label={blocker ? `Approve link to ${link.university_name} (unavailable: ${blocker})` : `Approve link to ${link.university_name}`}
          onClick={() => setDialog("approve")}
        >
          Approve
        </Button>
      ) : null}
      <Button type="button" size="sm" variant="outline" className="max-sm:h-11" onClick={() => setDialog("remove")} aria-label={`Remove link to ${link.university_name}`}>
        Remove
      </Button>
      {link.status === "approved" ? (
        <Button type="button" size="sm" variant="destructive" className="max-sm:h-11" onClick={() => setDialog("revoke")} aria-label={`Revoke link to ${link.university_name}`}>
          Revoke
        </Button>
      ) : null}
      {approve.visibleError ? <FormError message={actionErrorMessage(approve.visibleError)} /> : null}
      <ConfirmDialog
        open={dialog === "approve"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={`Approve the link to ${link.university_name}?`}
        description={
          link.scope === "shared"
            ? "Members of this district or system can then verify their mailbox here. It never proves which campus they attend."
            : "Members of this institution can then verify an address at this domain. It shows mailbox control only, never enrollment."
        }
        confirmLabel="Approve link"
        pending={approve.isPending}
        onConfirm={() => approve.mutate(undefined, { onSettled: () => setDialog(null) })}
      />
      <ReasonDialog
        open={dialog === "remove"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={`Remove the link to ${link.university_name}?`}
        description="A normal end: existing verifications are kept and expire on schedule. To suspend them because the link was wrong, revoke it instead."
        confirmLabel="Remove link"
        pending={remove.isPending}
        error={remove.visibleError}
        onConfirm={(reason) => remove.mutate(reason, { onSuccess: () => setDialog(null) })}
      />
      <ImpactDialog
        open={dialog === "revoke"}
        onOpenChange={(open) => !open && setDialog(null)}
        mode="revoke"
        domain={domain.domain}
        domainId={domain.id}
        university={{ id: link.university_id, name: link.university_name }}
        run={run}
      />
    </div>
  );
}

export const STAFF_PROPOSED_NOTE =
  "Proposed by staff, not matched by the directory import. Make sure the evidence names this institution before approving.";

function Links({ domain, role, run }: { domain: EmailDomainDetail; role: StaffRole | null; run: Run }) {
  if (domain.link_details.length === 0) {
    return <p className="text-sm text-muted-foreground">No institution links yet. Propose one to say which institution uses this domain.</p>;
  }
  const scopeText = (link: DomainLinkOut) => (link.scope === "shared" ? `Shared · ${link.group_name ?? "district or system"}` : LINK_SCOPE_LABELS.institution);
  return (
    <>
      <div className="hidden md:block">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Institution</TableHead>
              <TableHead scope="col">Scope</TableHead>
              <TableHead scope="col">Status</TableHead>
              <TableHead scope="col">Proposed by</TableHead>
              <TableHead scope="col">
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {domain.link_details.map((link) => (
              <TableRow key={link.university_id}>
                <TableCell className="font-medium whitespace-normal">{link.university_name}</TableCell>
                <TableCell className="whitespace-normal">{scopeText(link)}</TableCell>
                <TableCell>
                  <LinkStatusBadge status={link.status} />
                  {link.status_reason ? <p className="mt-1 text-xs text-muted-foreground">{link.status_reason}</p> : null}
                </TableCell>
                <TableCell className="whitespace-normal">
                  {link.proposed_by_import ? "Import (website match)" : "Staff"}
                  {!link.proposed_by_import && link.status === "proposed" ? (
                    <p className="mt-1 max-w-64 rounded-md border border-warning/40 bg-warning/10 px-2 py-1 text-xs">{STAFF_PROPOSED_NOTE}</p>
                  ) : null}
                </TableCell>
                <TableCell>
                  <LinkActions domain={domain} link={link} role={role} run={run} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <ul className="space-y-3 md:hidden">
        {domain.link_details.map((link) => (
          <li key={link.university_id} className="space-y-2 rounded-lg border p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium">{link.university_name}</span>
              <LinkStatusBadge status={link.status} />
            </div>
            <p className="text-sm text-muted-foreground">
              {scopeText(link)} · {link.proposed_by_import ? "proposed by an import" : "proposed by staff"}
            </p>
            {link.status_reason ? <p className="text-xs text-muted-foreground">{link.status_reason}</p> : null}
            {!link.proposed_by_import && link.status === "proposed" ? <p className="rounded-md border border-warning/40 bg-warning/10 px-2 py-1 text-xs">{STAFF_PROPOSED_NOTE}</p> : null}
            <LinkActions domain={domain} link={link} role={role} run={run} />
          </li>
        ))}
      </ul>
    </>
  );
}

function EvidenceList({ domain, run }: { domain: EmailDomainDetail; run: Run }) {
  const [correcting, setCorrecting] = useState<EvidenceOut | null>(null);
  const live = domain.status !== "retired" && domain.status !== "revoked";
  const subject = (item: EvidenceOut) =>
    item.university_id
      ? (domain.link_details.find((l) => l.university_id === item.university_id)?.university_name ?? "an institution")
      : item.group_id
        ? (domain.link_details.find((l) => l.group_id === item.group_id)?.group_name ?? "a district or system")
        : "the domain in general";
  const correctionOf = new Map(domain.evidence_items.filter((e) => e.supersedes_id).map((e) => [e.supersedes_id!, e.id]));
  return (
    <div className="space-y-4">
      {domain.evidence_items.length === 0 ? (
        <p className="text-sm text-muted-foreground">No evidence yet. Approval needs institution-authored evidence.</p>
      ) : (
        <ol className="space-y-3">
          {domain.evidence_items.map((item) => (
            <li key={item.id} id={`evidence-${item.id}`} className={cn("space-y-1 rounded-lg border p-3", item.superseded && "opacity-60")}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{label(EVIDENCE_KIND_LABELS, item.kind)}</span>
                {item.qualifies ? <Badge variant="success">Qualifies</Badge> : <Badge variant="muted">Supporting only</Badge>}
                {item.superseded ? <Badge variant="muted">Superseded</Badge> : null}
              </div>
              <p className="text-sm break-all">
                {/^https?:\/\//.test(item.reference) ? (
                  <a href={item.reference} target="_blank" rel="noopener noreferrer nofollow" className="text-primary-ink underline underline-offset-2">
                    {item.reference}
                  </a>
                ) : (
                  item.reference
                )}
              </p>
              {item.summary ? <p className="text-sm text-muted-foreground">{item.summary}</p> : null}
              <p className="text-xs text-muted-foreground">
                About {subject(item)} · captured {formatDate(item.captured_at)} · added <RelativeTime value={item.created_at} />
                {item.superseded && correctionOf.get(item.id) ? (
                  <>
                    {" · "}
                    <a href={`#evidence-${correctionOf.get(item.id)}`} className="underline underline-offset-2">
                      see the correction
                    </a>
                  </>
                ) : null}
              </p>
              {!item.superseded && live ? (
                <Button type="button" variant="link" size="sm" className="h-auto p-0" onClick={() => setCorrecting(item)}>
                  Correct this evidence
                </Button>
              ) : null}
            </li>
          ))}
        </ol>
      )}
      {live ? (
        <div className="rounded-lg border p-4">
          <h3 className="mb-3 font-medium">{correcting ? "Correct evidence" : "Add evidence"}</h3>
          <EvidenceForm key={correcting?.id ?? "new"} domain={domain} run={run} supersedes={correcting} onDone={() => setCorrecting(null)} />
          {correcting ? (
            <Button type="button" variant="link" size="sm" className="mt-2 h-auto p-0" onClick={() => setCorrecting(null)}>
              Cancel the correction
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** Domain and link statuses share a timeline; show their labels, never the stored values. */
function statusText(value: string): string {
  return DOMAIN_STATUS_LABELS[value] ?? LINK_STATUS_LABELS[value] ?? value.replace(/_/g, " ");
}

function actorText(role: string | null | undefined): string {
  if (role === "admin") return "By an administrator";
  if (role === "moderator") return "By a moderator";
  return "Automatic (import or system)";
}

function Timeline({ domain }: { domain: EmailDomainDetail }) {
  const universities = new Map(domain.link_details.map((l) => [l.university_id, l.university_name]));
  return (
    <ol className="space-y-3">
      {domain.events.map((event) => (
        <li key={event.id} className="border-l-2 pl-3">
          <p className="text-sm">
            <span className="font-medium">{label(DOMAIN_EVENT_LABELS, event.event)}</span>
            {event.university_id && universities.get(event.university_id) ? ` · ${universities.get(event.university_id)}` : ""}
            {event.from_status && event.to_status ? ` · ${statusText(event.from_status)} → ${statusText(event.to_status)}` : ""}
            {event.affected_count != null ? ` · ${event.affected_count} affected` : ""}
          </p>
          {event.reason ? (
            <p className="text-sm text-muted-foreground">
              {/* System reasons are fixed codes; staff reasons are their own words. */}
              {VERIFICATION_STATE_REASON_LABELS[event.reason] ?? `“${event.reason}”`}
            </p>
          ) : null}
          <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
            <span>{actorText(event.actor_role)}</span>
            <span aria-hidden="true">·</span>
            <RelativeTime value={event.created_at} />
            {event.request_id ? (
              <>
                <span aria-hidden="true">·</span>
                <span className="inline-flex items-center gap-1">
                  Request <CopyRequestId value={event.request_id} />
                </span>
              </>
            ) : null}
          </p>
        </li>
      ))}
    </ol>
  );
}

/** `/admin/domains/[id]`: everything about one domain, and the decisions the viewer may take. */
export function DomainDetailView({ domainId }: { domainId: string }) {
  const role = useStaffRole();
  const stepUp = useStepUp();
  const detail = useQuery({
    queryKey: qk.admin.domain(domainId),
    queryFn: () => unwrap(api.GET("/api/v1/admin/email-domains/{domain_id}", { params: { path: { domain_id: domainId } } })),
  });
  if (detail.isLoading) return <CardListSkeleton count={3} />;
  if (detail.isError || !detail.data) return <AdminError error={detail.error} onRetry={() => void detail.refetch()} what="This email domain" />;
  const domain = detail.data;
  const counts = Object.entries(domain.verifications);

  return (
    <div className="space-y-6">
      {stepUp.dialog}
      <Link href="/admin/domains" className="inline-flex min-h-11 items-center gap-1 text-sm text-primary-ink hover:underline sm:min-h-0">
        <ArrowLeft className="size-4" aria-hidden="true" /> All email domains
      </Link>
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="font-mono text-2xl font-semibold break-all">{domain.domain}</h2>
          <DomainStatusBadge status={domain.status} />
          {domain.shared ? <Badge variant="info">Shared domain</Badge> : null}
        </div>
        <p className="text-sm text-muted-foreground">
          {label(DOMAIN_SOURCE_LABELS, domain.source)} · {domain.allow_subdomains ? "Subdomains allowed" : "Exact domain only"} · added{" "}
          {formatDate(domain.created_at)}
          {domain.status_changed_at ? <> · last decision <RelativeTime value={domain.status_changed_at} /></> : null}
        </p>
        {domain.status_reason ? <p className="text-sm">Reason recorded: “{domain.status_reason}”</p> : null}
      </header>

      <div className="space-y-2">
        {domain.dismissed_by_import || domain.rediscovered ? <DismissedCandidateNotice /> : null}
        {domain.rediscovered ? (
          <Banner tone="warning">
            Rediscovered by a later import after an automatic dismissal. It&apos;s a candidate only: earlier evidence and approvals
            don&apos;t carry over.
          </Banner>
        ) : null}
        {domain.previously_rejected && domain.status !== "rejected" && !domain.rediscovered ? (
          <Banner tone="warning">This domain was rejected earlier. Check the history before deciding again.</Banner>
        ) : null}
        {domain.shared ? (
          <Banner>A shared district or system domain verifies that mailbox, not a specific campus. The campus stays self-reported.</Banner>
        ) : null}
        {domain.source === "demo_seed" ? <Banner>Demo fixture: never accepted in staging or production.</Banner> : null}
        {domain.status === "revoked" && domain.has_open_requests ? (
          <Banner tone="warning">
            Members asked UniBridge to reconsider this revoked domain. Nothing was created; an administrator decides.
          </Banner>
        ) : null}
      </div>

      <Actions domain={domain} role={role} run={stepUp.run} />

      <section aria-labelledby="links-heading" className="space-y-3">
        <h2 id="links-heading" className="text-lg font-semibold">
          Institution links
        </h2>
        <Links domain={domain} role={role} run={stepUp.run} />
      </section>

      <section aria-labelledby="evidence-heading" className="space-y-3">
        <h2 id="evidence-heading" className="text-lg font-semibold">
          Evidence
        </h2>
        <p className="text-sm text-muted-foreground">Append-only: corrections are added as new items, nothing is edited or deleted.</p>
        <EvidenceList domain={domain} run={stepUp.run} />
      </section>

      <section aria-labelledby="verifications-heading" className="space-y-2">
        <h2 id="verifications-heading" className="text-lg font-semibold">
          Verifications through this domain
        </h2>
        {counts.length === 0 ? (
          <p className="text-sm text-muted-foreground">None yet.</p>
        ) : (
          <ul className="flex flex-wrap gap-2">
            {counts.map(([state, count]) => (
              <li key={state}>
                <Badge variant="outline">
                  {label(VERIFICATION_RECORD_STATE_LABELS, state)}: {count}
                </Badge>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-muted-foreground">Counts only. A verification shows control of a mailbox, never enrollment.</p>
      </section>

      <section aria-labelledby="history-heading" className="space-y-3">
        <h2 id="history-heading" className="text-lg font-semibold">
          History
        </h2>
        <Timeline domain={domain} />
      </section>
    </div>
  );
}
