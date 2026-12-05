"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Inbox, Network, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { toast } from "sonner";

import { AdminError } from "@/components/admin/admin-ui";
import { ReasonDialog } from "@/components/admin/domains/domain-forms";
import {
  actionErrorMessage,
  DomainStatusBadge,
  RecordStateBadge,
  requestCountText,
  useStaffRole,
} from "@/components/admin/domains/domain-ui";
import {
  isStepUpCancelled,
  useStepUp,
} from "@/components/admin/domains/step-up";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { FormError } from "@/components/shared/form-error";
import { Pagination } from "@/components/shared/pagination";
import { RelativeTime } from "@/components/shared/relative-time";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type {
  DomainRequestDecision,
  DomainRequestGroupOut,
  InstitutionGroupKind,
  InstitutionGroupOut,
  VerificationReviewOut,
} from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import {
  GROUP_KIND_LABELS,
  label,
  RELATIONSHIP_LABELS,
  REQUEST_DECISION_LABELS,
  VERIFICATION_STATE_REASON_LABELS,
} from "@/lib/labels";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;

// --- Requests (aggregated, no requester identities: D4-12) -----------------------------------

function DeclineDialog({
  group,
  open,
  onOpenChange,
}: {
  group: DomainRequestGroupOut;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const [decision, setDecision] =
    useState<DomainRequestDecision>("not_institutional");
  const decline = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/domain-requests/decide", {
          body: {
            domain: group.domain,
            university_id: group.university_id,
            accepted: false,
            decision,
          },
        }),
      ),
    onSuccess: (result) => {
      toast.success(
        `Declined ${result.decided} request${result.decided === 1 ? "" : "s"} for ${group.domain}.`,
      );
      onOpenChange(false);
      void queryClient.invalidateQueries({ queryKey: ["admin", "domains"] });
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !decline.isPending && onOpenChange(next)}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Decline requests for {group.domain}?</DialogTitle>
          <DialogDescription>
            Every open request for {group.domain} at {group.university_name} is
            declined at once. Members are told the outcome, never who else
            asked.
          </DialogDescription>
        </DialogHeader>
        {decline.error ? (
          <FormError message={actionErrorMessage(decline.error)} />
        ) : null}
        <Field>
          <FieldLabel htmlFor={`${id}-reason`}>Reason</FieldLabel>
          <Select
            value={decision}
            onValueChange={(value) =>
              setDecision(value as DomainRequestDecision)
            }
          >
            <SelectTrigger id={`${id}-reason`} className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(REQUEST_DECISION_LABELS).map(([value, text]) => (
                <SelectItem key={value} value={value}>
                  {text}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={decline.isPending}
          >
            Cancel
          </Button>
          <Button
            type="button"
            onClick={() => decline.mutate()}
            disabled={decline.isPending}
          >
            {decline.isPending ? <Spinner /> : null} Decline
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function RequestRow({ group }: { group: DomainRequestGroupOut }) {
  const router = useRouter();
  const [declining, setDeclining] = useState(false);
  const start = useMutation({
    mutationFn: async () => {
      const detail = await unwrap(
        api.POST("/api/v1/admin/email-domains", {
          body: { domain: group.domain, university_id: group.university_id },
        }),
      );
      return detail.id;
    },
    onSuccess: (id) => router.push(`/admin/domains/${id}`),
  });
  return (
    <li className="space-y-2 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono font-medium break-all">{group.domain}</span>
        {group.candidate_status ? (
          <DomainStatusBadge status={group.candidate_status} />
        ) : (
          <Badge variant="muted">No candidate yet</Badge>
        )}
      </div>
      {group.reconsideration ? (
        <p className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          Reconsideration request: this domain was revoked. Nothing was created; an administrator decides whether to reconsider
          it.
        </p>
      ) : null}
      <p className="text-sm">
        {group.university_name} ·{" "}
        <span className="font-medium">
          {requestCountText(group.requests, group.few_requests)}
        </span>
      </p>
      <p className="text-xs text-muted-foreground">
        First requested <RelativeTime value={group.first_requested_at} /> · last{" "}
        <RelativeTime value={group.last_requested_at} />
      </p>
      {start.error ? (
        <FormError message={actionErrorMessage(start.error)} />
      ) : null}
      <div className="flex flex-wrap gap-2">
        {group.email_domain_id ? (
          <Button asChild size="sm" variant="outline" className="max-sm:h-11">
            <Link href={`/admin/domains/${group.email_domain_id}`}>
              {group.reconsideration ? "Open revoked domain" : "Open candidate"}
            </Link>
          </Button>
        ) : (
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="max-sm:h-11"
            disabled={start.isPending}
            onClick={() => start.mutate()}
          >
            {start.isPending ? <Spinner /> : null} Start a candidate
          </Button>
        )}
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="max-sm:h-11"
          onClick={() => setDeclining(true)}
        >
          Decline
        </Button>
      </div>
      <DeclineDialog
        group={group}
        open={declining}
        onOpenChange={setDeclining}
      />
    </li>
  );
}

export function RequestQueue() {
  const [offset, setOffset] = useState(0);
  const query = { status: "open" as const, limit: PAGE_SIZE, offset };
  const list = useQuery({
    queryKey: qk.admin.domainRequests(query),
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/domain-requests", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Members asked UniBridge to recognize these domains. Requests are grouped
        by domain and institution, and nobody&apos;s identity is shown. A
        request never makes a domain trusted.
      </p>
      {list.isLoading ? (
        <CardListSkeleton count={3} />
      ) : list.isError || !list.data ? (
        <AdminError
          error={list.error}
          onRetry={() => void list.refetch()}
          what="The request queue"
        />
      ) : list.data.items.length === 0 ? (
        <EmptyState
          icon={Inbox}
          title="No open requests"
          description="When members ask for a school email domain, the requests appear here."
        />
      ) : (
        <>
          <ul
            className={cn(
              "grid gap-3 lg:grid-cols-2",
              list.isPlaceholderData && "opacity-60",
            )}
            aria-busy={list.isFetching}
          >
            {list.data.items.map((group) => (
              <RequestRow
                key={`${group.domain}-${group.university_id}`}
                group={group}
              />
            ))}
          </ul>
          <Pagination
            total={list.data.total}
            limit={PAGE_SIZE}
            offset={offset}
            onChange={setOffset}
          />
        </>
      )}
    </div>
  );
}

// --- Verification reviews (administrators only) ------------------------------------------------

function ReviewRow({
  row,
  run,
}: {
  row: VerificationReviewOut;
  run: <T>(op: () => Promise<T>) => Promise<T>;
}) {
  const queryClient = useQueryClient();
  const [dialog, setDialog] = useState<null | "restore" | "clear">(null);
  const refresh = () =>
    void queryClient.invalidateQueries({ queryKey: ["admin", "domains"] });
  const restore = useMutation({
    mutationFn: () =>
      run(() =>
        unwrap(
          api.POST("/api/v1/admin/verification-reviews/{record_id}/restore", {
            params: { path: { record_id: row.record_id } },
          }),
        ),
      ),
    onSuccess: () => {
      toast.success(
        `Restored the verification for ${row.display_name ?? "this member"}.`,
      );
      refresh();
    },
    onSettled: () => setDialog(null),
  });
  const clear = useMutation({
    mutationFn: (reason: string) =>
      run(() =>
        unwrap(
          api.POST("/api/v1/admin/verification-reviews/{record_id}/clear", {
            params: { path: { record_id: row.record_id } },
            body: { reason },
          }),
        ),
      ),
    onSuccess: () => {
      toast.success("Verification cleared. The member can verify again.");
      setDialog(null);
      refresh();
    },
  });
  const restoreError =
    restore.error && !isStepUpCancelled(restore.error) ? restore.error : null;
  return (
    <li className="space-y-2 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link
          href={`/admin/users/${row.user_id}`}
          className="font-medium text-primary-ink hover:underline"
        >
          {row.display_name ?? "A member"}
        </Link>
        <RecordStateBadge state={row.state} />
      </div>
      <p className="text-sm">
        {row.university_name} · says{" "}
        {label(RELATIONSHIP_LABELS, row.relationship).toLowerCase()} ·{" "}
        <span className="font-mono">{row.domain}</span>
      </p>
      <p className="text-xs text-muted-foreground">
        {row.state_reason
          ? `${label(VERIFICATION_STATE_REASON_LABELS, row.state_reason)} · `
          : ""}
        verified {formatDate(row.verified_at)}
        {row.expires_at ? ` · expires ${formatDate(row.expires_at)}` : ""}
      </p>
      {restoreError ? (
        <p
          role="alert"
          className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm"
        >
          {isApiError(restoreError) &&
          restoreError.code === "fresh_verification_required"
            ? restoreError.message
            : actionErrorMessage(restoreError)}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {row.state === "suspended" ? (
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="max-sm:h-11"
            onClick={() => setDialog("restore")}
            aria-label={`Restore the verification for ${row.display_name ?? "this member"}`}
          >
            Restore
          </Button>
        ) : null}
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="max-sm:h-11"
          onClick={() => setDialog("clear")}
          aria-label={`Clear the verification for ${row.display_name ?? "this member"}`}
        >
          Clear
        </Button>
      </div>
      <ConfirmDialog
        open={dialog === "restore"}
        onOpenChange={(open) => !open && setDialog(null)}
        title="Restore this verification?"
        description="It's restored only if its domain and institution link are approved again and every safety condition holds. Otherwise you'll see why, and the member needs to verify again."
        confirmLabel="Restore"
        pending={restore.isPending}
        onConfirm={() => restore.mutate()}
      />
      <ReasonDialog
        open={dialog === "clear"}
        onOpenChange={(open) => !open && setDialog(null)}
        title="Clear this verification?"
        description="It ends this verification. The history record stays, and the member can verify again."
        confirmLabel="Clear verification"
        destructive
        pending={clear.isPending}
        error={
          clear.error && !isStepUpCancelled(clear.error) ? clear.error : null
        }
        onConfirm={(reason) => clear.mutate(reason)}
      />
    </li>
  );
}

export function ReviewQueue() {
  const role = useStaffRole();
  const stepUp = useStepUp();
  const [state, setState] = useState<"suspended" | "pending_domain_review">(
    "suspended",
  );
  const [offset, setOffset] = useState(0);
  // D4d-6: a finder for suspended verifications whose domain and link are approved again. Each
  // restore is still one individual decision (step-up, checks, audit).
  const [restorable, setRestorable] = useState(false);
  const query = {
    state,
    limit: PAGE_SIZE,
    offset,
    restorable: state === "suspended" && restorable ? true : undefined,
  };
  const list = useQuery({
    queryKey: qk.admin.verificationReviews(query),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/admin/verification-reviews", { params: { query } }),
      ),
    placeholderData: keepPreviousData,
    enabled: role === "admin",
  });
  const body = (
    <>
      {list.isLoading ? (
        <CardListSkeleton count={3} />
      ) : list.isError || !list.data ? (
        <AdminError
          error={list.error}
          onRetry={() => void list.refetch()}
          what="The review queue"
        />
      ) : list.data.items.length === 0 ? (
        <EmptyState
          icon={ShieldCheck}
          title="Nothing to review"
          description="Verifications appear here when a domain or link is revoked, or while a domain awaits review."
        />
      ) : (
        <>
          <ul
            className={cn(
              "grid gap-3 lg:grid-cols-2",
              list.isPlaceholderData && "opacity-60",
            )}
            aria-busy={list.isFetching}
          >
            {list.data.items.map((row) => (
              <ReviewRow key={row.record_id} row={row} run={stepUp.run} />
            ))}
          </ul>
          <Pagination
            total={list.data.total}
            limit={PAGE_SIZE}
            offset={offset}
            onChange={setOffset}
          />
        </>
      )}
    </>
  );
  if (role !== "admin") {
    return (
      <EmptyState
        icon={ShieldCheck}
        title="Only administrators review verifications"
        description="Moderators can triage domain requests and collect evidence."
      />
    );
  }
  return (
    <div className="space-y-4">
      {stepUp.dialog}
      <p className="text-sm text-muted-foreground">
        UniBridge never stores the email address that was verified, only its
        domain.
      </p>
      {state === "suspended" ? (
        <label className="flex min-h-11 items-center gap-2 text-sm sm:min-h-0">
          <input
            type="checkbox"
            className="size-4 accent-[var(--primary)]"
            checked={restorable}
            onChange={(event) => {
              setRestorable(event.target.checked);
              setOffset(0);
            }}
          />
          Only those whose domain and link are approved again
        </label>
      ) : null}
      <Tabs
        value={state}
        onValueChange={(value) => {
          setState(value as typeof state);
          setOffset(0);
        }}
      >
        <TabsList>
          <TabsTrigger value="suspended">Suspended</TabsTrigger>
          <TabsTrigger value="pending_domain_review">
            Pending review
          </TabsTrigger>
        </TabsList>
        {(["suspended", "pending_domain_review"] as const).map((value) => (
          <TabsContent key={value} value={value} className="mt-4 space-y-4">
            {value === state ? body : null}
          </TabsContent>
        ))}
      </Tabs>
    </div>
  );
}

// --- Institution groups ------------------------------------------------------------------------

function ClassifyDialog({
  group,
  open,
  onOpenChange,
}: {
  group: InstitutionGroupOut;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<InstitutionGroupKind>(group.kind);
  const [reason, setReason] = useState("");
  const stepUp = useStepUp();
  const classify = useMutation({
    // A classification decides how a shared domain may be scoped: it needs a fresh passkey check.
    mutationFn: () =>
      stepUp.run(() =>
        unwrap(
          api.PATCH("/api/v1/admin/institution-groups/{group_id}", {
            params: { path: { group_id: group.id } },
            body: { kind, reason: reason.trim() },
          }),
        ),
      ),
    onSuccess: () => {
      toast.success(
        `${group.name} is now recorded as: ${GROUP_KIND_LABELS[kind]?.toLowerCase()}.`,
      );
      onOpenChange(false);
      void queryClient.invalidateQueries({
        queryKey: ["admin", "domains", "groups"],
      });
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !classify.isPending && onOpenChange(next)}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Classify {group.name}</DialogTitle>
          <DialogDescription>
            This describes the organization. It doesn&apos;t approve any email
            domain or link.
          </DialogDescription>
        </DialogHeader>
        {classify.error && !isStepUpCancelled(classify.error) ? (
          <FormError message={actionErrorMessage(classify.error)} />
        ) : null}
        <Field>
          <FieldLabel htmlFor={`${id}-kind`}>Kind</FieldLabel>
          <Select
            value={kind}
            onValueChange={(value) => setKind(value as InstitutionGroupKind)}
          >
            <SelectTrigger id={`${id}-kind`} className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(GROUP_KIND_LABELS).map(([value, text]) => (
                <SelectItem key={value} value={value}>
                  {text}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field>
          <FieldLabel htmlFor={`${id}-reason`}>Reason</FieldLabel>
          <Textarea
            id={`${id}-reason`}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            rows={2}
            maxLength={1000}
          />
          <FieldDescription>
            For example, the source you checked.
          </FieldDescription>
        </Field>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={classify.isPending}
          >
            Cancel
          </Button>
          <Button
            type="button"
            onClick={() => classify.mutate()}
            disabled={classify.isPending || reason.trim().length < 3}
          >
            {classify.isPending ? <Spinner /> : null} Save
          </Button>
        </DialogFooter>
        {stepUp.dialog}
      </DialogContent>
    </Dialog>
  );
}

export function GroupsView() {
  const role = useStaffRole();
  const [suggested, setSuggested] = useState(false);
  const [offset, setOffset] = useState(0);
  const [classifying, setClassifying] = useState<InstitutionGroupOut | null>(
    null,
  );
  const query = {
    suggested: suggested ? ("district" as const) : undefined,
    limit: PAGE_SIZE,
    offset,
  };
  const list = useQuery({
    queryKey: qk.admin.institutionGroups(query),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/admin/institution-groups", { params: { query } }),
      ),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Multi-institution organizations as IPEDS reports them. A &quot;name
        suggests a district&quot; label comes from the name only; nothing is
        classified automatically.
      </p>
      <label className="flex min-h-11 items-center gap-2 text-sm sm:min-h-0">
        <input
          type="checkbox"
          className="size-4 accent-[var(--primary)]"
          checked={suggested}
          onChange={(event) => {
            setSuggested(event.target.checked);
            setOffset(0);
          }}
        />
        Only names that suggest a district
      </label>
      {list.isLoading ? (
        <CardListSkeleton count={3} />
      ) : list.isError || !list.data ? (
        <AdminError
          error={list.error}
          onRetry={() => void list.refetch()}
          what="The group list"
        />
      ) : list.data.items.length === 0 ? (
        <EmptyState
          icon={Network}
          title="No groups"
          description="Groups come from IPEDS organization identifiers when the directory is imported."
        />
      ) : (
        <>
          <ul
            className={cn(
              "grid gap-3 lg:grid-cols-2",
              list.isPlaceholderData && "opacity-60",
            )}
            aria-busy={list.isFetching}
          >
            {list.data.items.map((group) => (
              <li
                key={group.id}
                className="space-y-2 rounded-xl border bg-card p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium">{group.name}</span>
                  <Badge variant="outline">
                    {label(GROUP_KIND_LABELS, group.kind)}
                  </Badge>
                </div>
                <p className="text-sm text-muted-foreground">
                  {group.members} member institution
                  {group.members === 1 ? "" : "s"}
                  {group.ipeds_system_code
                    ? ` · IPEDS ${group.ipeds_system_code}`
                    : ""}
                </p>
                {group.suggested_kind ? (
                  <Badge variant="warning">Name suggests a district</Badge>
                ) : null}
                {role === "admin" ? (
                  <div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      className="max-sm:h-11"
                      onClick={() => setClassifying(group)}
                      aria-label={`Classify ${group.name}`}
                    >
                      Classify
                    </Button>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
          <Pagination
            total={list.data.total}
            limit={PAGE_SIZE}
            offset={offset}
            onChange={setOffset}
          />
        </>
      )}
      {classifying ? (
        <ClassifyDialog
          group={classifying}
          open
          onOpenChange={(open) => !open && setClassifying(null)}
        />
      ) : null}
    </div>
  );
}
