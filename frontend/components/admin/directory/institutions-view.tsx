"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useId, useState } from "react";
import { toast } from "sonner";

import { AdminError } from "@/components/admin/admin-ui";
import { directoryErrorMessage, PUBLICATION_LABELS, PublicationBadge } from "@/components/admin/directory/directory-ui";
import { ReasonDialog } from "@/components/admin/domains/domain-forms";
import { isStepUpCancelled, useStepUp } from "@/components/admin/domains/step-up";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { FormError } from "@/components/shared/form-error";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { DirectoryInstitutionOut, PublicationStatus } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;
const ANY = "any";

type Action = "publish" | "withdraw" | "hold" | "release-hold";
const ACTION_TEXT: Record<Action, { title: string; confirm: string; description: string; done: string }> = {
  publish: {
    title: "Publish",
    confirm: "Publish",
    description: "It becomes visible in the directory. Its email domains stay as they are: publishing approves none.",
    done: "Published.",
  },
  withdraw: {
    title: "Unpublish",
    confirm: "Unpublish",
    description: "It disappears from the directory. Memberships, saves and history stay attached.",
    done: "Unpublished.",
  },
  hold: {
    title: "Place on hold",
    confirm: "Place on hold",
    description: "Nothing publishes a held institution, on its own or with its import, until the hold is released.",
    done: "On hold.",
  },
  "release-hold": {
    title: "Release the hold",
    confirm: "Release",
    description: "The institution stays unpublished: publishing it is a separate decision.",
    done: "Hold released.",
  },
};

function FilterSelect({
  text,
  value,
  onChange,
  options,
}: {
  text: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
}) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{text}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger id={id} className="h-9 w-full max-sm:h-11 sm:w-44">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map(([optionValue, optionLabel]) => (
            <SelectItem key={optionValue} value={optionValue}>
              {optionLabel}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

function InstitutionRow({ item, onAction }: { item: DirectoryInstitutionOut; onAction: (action: Action) => void }) {
  const place = [item.city, item.state].filter(Boolean).join(", ");
  const canPublish = item.publication_status !== "published" && item.publication_blockers.length === 0;
  return (
    <li className="space-y-2 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium">{item.name}</span>
        <div className="flex flex-wrap gap-1.5">
          <PublicationBadge status={item.publication_status} />
          {item.hold ? <Badge variant="warning">On hold</Badge> : null}
          {item.operating_status !== "open" ? <Badge variant="muted">{item.operating_status === "closed" ? "Closed" : "Merged"}</Badge> : null}
        </div>
      </div>
      <p className="text-sm text-muted-foreground">
        {[place, item.ipeds_unitid ? `UNITID ${item.ipeds_unitid}` : null, item.source_release].filter(Boolean).join(" · ")}
        {item.group ? ` · ${item.group.name}` : ""}
      </p>
      <p className="text-sm text-muted-foreground">
        {item.website_url ?? "No website listed"}
        {item.source_validated_at ? ` · Review recorded ${formatDate(item.source_validated_at, { timeZone: "UTC" })}` : " · Review not recorded"}
      </p>
      {item.hold ? (
        <p className="text-sm">
          <span className="font-medium">Hold:</span> {item.hold.reason}{" "}
          <span className="text-muted-foreground">({formatDate(item.hold.at, { timeZone: "UTC" })})</span>
        </p>
      ) : null}
      {item.publication_status !== "published" && item.publication_blockers.length ? (
        <p className="text-sm text-muted-foreground">Not publishable yet: {item.publication_blockers.join("; ")}.</p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {canPublish ? (
          <Button type="button" size="sm" className="max-sm:h-11" onClick={() => onAction("publish")} aria-label={`Publish ${item.name}`}>
            Publish
          </Button>
        ) : null}
        {item.publication_status === "published" ? (
          <Button type="button" size="sm" variant="outline" className="max-sm:h-11" onClick={() => onAction("withdraw")} aria-label={`Unpublish ${item.name}`}>
            Unpublish
          </Button>
        ) : item.hold ? (
          <Button type="button" size="sm" variant="outline" className="max-sm:h-11" onClick={() => onAction("release-hold")} aria-label={`Release the hold on ${item.name}`}>
            Release hold
          </Button>
        ) : (
          <Button type="button" size="sm" variant="outline" className="max-sm:h-11" onClick={() => onAction("hold")} aria-label={`Place ${item.name} on hold`}>
            Place on hold
          </Button>
        )}
      </div>
    </li>
  );
}

export function InstitutionsView() {
  const runId = useSearchParams().get("run");
  const queryClient = useQueryClient();
  const stepUp = useStepUp();
  const [status, setStatus] = useState<string>(ANY);
  const [held, setHeld] = useState<string>(ANY);
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [pending, setPending] = useState<{ item: DirectoryInstitutionOut; action: Action } | null>(null);
  const query = {
    limit: PAGE_SIZE,
    offset,
    run_id: runId ?? undefined,
    publication_status: status === ANY ? undefined : (status as PublicationStatus),
    held: held === ANY ? undefined : held === "yes",
    q: q.trim() || undefined,
  };
  const list = useQuery({
    queryKey: qk.admin.directoryInstitutions(query),
    queryFn: () => unwrap(api.GET("/api/v1/admin/directory/institutions", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const act = useMutation({
    mutationFn: ({ item, action, reason }: { item: DirectoryInstitutionOut; action: Action; reason?: string }) =>
      stepUp.run(() =>
        unwrap(
          action === "publish"
            ? api.POST("/api/v1/admin/directory/institutions/{university_id}/publish", { params: { path: { university_id: item.id } } })
            : api.POST(`/api/v1/admin/directory/institutions/{university_id}/${action}`, {
                params: { path: { university_id: item.id } },
                body: { reason: reason ?? "" },
              }),
        ),
      ),
    onSuccess: (_, { action }) => {
      toast.success(ACTION_TEXT[action].done);
      setPending(null);
      void queryClient.invalidateQueries({ queryKey: ["admin", "directory"] });
    },
  });
  const visibleError = act.error && !isStepUpCancelled(act.error) ? act.error : null;
  const filter = (set: (value: string) => void) => (value: string) => {
    set(value);
    setOffset(0);
  };
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {runId ? "Institutions from one import. " : ""}Search by name, alias or UNITID. Every change needs a fresh passkey check
        and is recorded.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 space-y-1.5 sm:max-w-xs">
          <Label htmlFor="directory-q">Search</Label>
          <Input
            id="directory-q"
            value={q}
            onChange={(event) => filter(setQ)(event.target.value)}
            placeholder="Name, alias or UNITID"
            maxLength={100}
            className="h-9 max-sm:h-11"
          />
        </div>
        <FilterSelect
          text="Publication"
          value={status}
          onChange={filter(setStatus)}
          options={[[ANY, "Any"], ...Object.entries(PUBLICATION_LABELS)]}
        />
        <FilterSelect
          text="Hold"
          value={held}
          onChange={filter(setHeld)}
          options={[
            [ANY, "Any"],
            ["yes", "On hold"],
            ["no", "Not on hold"],
          ]}
        />
      </div>
      {visibleError && !pending ? <FormError message={directoryErrorMessage(visibleError)} /> : null}
      {list.isLoading ? (
        <CardListSkeleton count={4} />
      ) : list.isError || !list.data ? (
        <AdminError error={list.error} onRetry={() => void list.refetch()} what="The institution list" />
      ) : list.data.items.length === 0 ? (
        <EmptyState icon={Building2} title="No institutions match" description="Imported institutions appear here as drafts." />
      ) : (
        <>
          <ul className={cn("grid gap-3 lg:grid-cols-2", list.isPlaceholderData && "opacity-60")} aria-busy={list.isFetching}>
            {list.data.items.map((item) => (
              <InstitutionRow key={item.id} item={item} onAction={(action) => setPending({ item, action })} />
            ))}
          </ul>
          <Pagination total={list.data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} />
        </>
      )}
      {pending?.action === "publish" ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && !act.isPending && setPending(null)}
          title={`Publish ${pending.item.name}?`}
          description={
            <>
              {ACTION_TEXT.publish.description}
              {visibleError ? <FormError message={directoryErrorMessage(visibleError)} /> : null}
            </>
          }
          confirmLabel="Publish"
          pending={act.isPending}
          onConfirm={() => act.mutate({ item: pending.item, action: "publish" })}
        />
      ) : pending ? (
        <ReasonDialog
          open
          onOpenChange={(open) => !open && setPending(null)}
          title={`${ACTION_TEXT[pending.action].title}: ${pending.item.name}`}
          description={ACTION_TEXT[pending.action].description}
          confirmLabel={ACTION_TEXT[pending.action].confirm}
          destructive={pending.action === "withdraw"}
          pending={act.isPending}
          error={visibleError}
          onConfirm={(reason) => act.mutate({ item: pending.item, action: pending.action, reason })}
        />
      ) : null}
      {stepUp.dialog}
    </div>
  );
}
