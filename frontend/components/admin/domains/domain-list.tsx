"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Globe } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useId, useState } from "react";

import { AdminError } from "@/components/admin/admin-ui";
import { DomainStatusBadge } from "@/components/admin/domains/domain-ui";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { EmailDomainSource, EmailDomainStatus, EmailDomainSummary } from "@/lib/api/types";
import { DOMAIN_SOURCE_LABELS, DOMAIN_STATUS_LABELS, label } from "@/lib/labels";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;
const ANY = "any";

function FilterSelect({
  label: text,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
}) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{text}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger id={id} className="h-9 w-full max-sm:h-11 sm:w-48">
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

function links(domain: EmailDomainSummary) {
  return `${domain.approved_links} of ${domain.links} approved`;
}

function evidence(domain: EmailDomainSummary) {
  return domain.evidence === 0 ? "None" : `${domain.qualifying_evidence} qualifying of ${domain.evidence}`;
}

function requests(domain: EmailDomainSummary) {
  if (!domain.has_open_requests) return "None";
  return domain.open_requests == null ? "Requested" : `${domain.open_requests}`;
}

/** `/admin/domains`: candidate and reviewed email domains, filtered in the URL. */
export function DomainList() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const status = searchParams.get("status") ?? ANY;
  const source = searchParams.get("source") ?? ANY;
  const requested = searchParams.get("has_requests") ?? ANY;
  const q = searchParams.get("q") ?? "";
  const offset = Math.max(0, Number(searchParams.get("offset")) || 0);
  const searchId = useId();
  const [draft, setDraft] = useState(q);

  function update(changes: Record<string, string | null>, keepOffset = false) {
    const params = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries(changes)) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    if (!keepOffset) params.delete("offset");
    const query = params.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  // Search as you type, after a short pause.
  useEffect(() => {
    if (draft === q) return;
    const timer = window.setTimeout(() => update({ q: draft.trim() || null }), 300);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft]);

  const query = {
    status: status === ANY ? undefined : (status as EmailDomainStatus),
    source: source === ANY ? undefined : (source as EmailDomainSource),
    has_requests: requested === ANY ? undefined : requested === "yes",
    q: q || undefined,
    limit: PAGE_SIZE,
    offset,
  };
  const list = useQuery({
    queryKey: qk.admin.domains(query),
    queryFn: () => unwrap(api.GET("/api/v1/admin/email-domains", { params: { query } })),
    placeholderData: keepPreviousData,
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
        <div className="space-y-1.5 sm:w-64">
          <Label htmlFor={searchId}>Domain</Label>
          <Input
            id={searchId}
            type="search"
            inputMode="url"
            placeholder="college.edu"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            className="h-9 max-sm:h-11"
          />
        </div>
        <FilterSelect
          label="Status"
          value={status}
          onChange={(value) => update({ status: value === ANY ? null : value })}
          options={[[ANY, "All statuses"], ...Object.entries(DOMAIN_STATUS_LABELS)]}
        />
        <FilterSelect
          label="Source"
          value={source}
          onChange={(value) => update({ source: value === ANY ? null : value })}
          options={[[ANY, "All sources"], ...Object.entries(DOMAIN_SOURCE_LABELS)]}
        />
        <FilterSelect
          label="Member requests"
          value={requested}
          onChange={(value) => update({ has_requests: value === ANY ? null : value })}
          options={[
            [ANY, "With or without"],
            ["yes", "Requested by members"],
            ["no", "Not requested"],
          ]}
        />
      </div>
      {list.isLoading ? (
        <CardListSkeleton count={4} />
      ) : list.isError || !list.data ? (
        <AdminError error={list.error} onRetry={() => void list.refetch()} what="The domain list" />
      ) : list.data.items.length === 0 ? (
        <EmptyState
          icon={Globe}
          title={q || status !== ANY || source !== ANY || requested !== ANY ? "No domains match" : "No email domains yet"}
          description={
            q || status !== ANY || source !== ANY || requested !== ANY
              ? "Try other filters."
              : "Imports add institutions' website domains here as candidates. Nothing is trusted until an administrator approves it with evidence."
          }
        />
      ) : (
        <div className={cn("space-y-4 transition-opacity", list.isPlaceholderData && "opacity-60")} aria-busy={list.isFetching}>
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {list.data.total} domain{list.data.total === 1 ? "" : "s"}
          </p>
          {/* D4b-6: a table from 640px, cards below. */}
          <div className="hidden sm:block">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">Domain</TableHead>
                  <TableHead scope="col">Status</TableHead>
                  <TableHead scope="col">Source</TableHead>
                  <TableHead scope="col">Links</TableHead>
                  <TableHead scope="col">Evidence</TableHead>
                  <TableHead scope="col">Requests</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {list.data.items.map((domain) => (
                  <TableRow key={domain.id}>
                    <TableCell>
                      <Link href={`/admin/domains/${domain.id}`} className="font-mono font-medium text-primary-ink hover:underline">
                        {domain.domain}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <DomainStatusBadge status={domain.status} />
                    </TableCell>
                    <TableCell>{label(DOMAIN_SOURCE_LABELS, domain.source)}</TableCell>
                    <TableCell>
                      {links(domain)}
                      {domain.shared ? (
                        <Badge variant="info" className="ml-2">
                          Shared
                        </Badge>
                      ) : null}
                    </TableCell>
                    <TableCell>{evidence(domain)}</TableCell>
                    <TableCell>{requests(domain)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <ul className="space-y-3 sm:hidden">
            {list.data.items.map((domain) => (
              <li key={domain.id} className="rounded-xl border bg-card p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Link href={`/admin/domains/${domain.id}`} className="font-mono font-medium break-all text-primary-ink hover:underline">
                    {domain.domain}
                  </Link>
                  <DomainStatusBadge status={domain.status} />
                </div>
                <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                  <dt className="text-muted-foreground">Source</dt>
                  <dd>{label(DOMAIN_SOURCE_LABELS, domain.source)}</dd>
                  <dt className="text-muted-foreground">Links</dt>
                  <dd>
                    {links(domain)}
                    {domain.shared ? " · shared" : ""}
                  </dd>
                  <dt className="text-muted-foreground">Evidence</dt>
                  <dd>{evidence(domain)}</dd>
                  <dt className="text-muted-foreground">Requests</dt>
                  <dd>{requests(domain)}</dd>
                </dl>
              </li>
            ))}
          </ul>
          <Pagination
            total={list.data.total}
            limit={PAGE_SIZE}
            offset={offset}
            onChange={(next) => update({ offset: next ? String(next) : null }, true)}
          />
        </div>
      )}
    </div>
  );
}
