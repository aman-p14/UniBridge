"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";

import { AdminError } from "@/components/admin/admin-ui";
import { directoryErrorMessage, RunStatusBadge, uploadTo } from "@/components/admin/directory/directory-ui";
import { FormError } from "@/components/shared/form-error";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ImportRunDetail } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 20;

function PreviewForm() {
  const id = useId();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [release, setRelease] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const preview = useMutation({
    mutationFn: () => uploadTo("/api/v1/admin/directory/imports/dry-run", file!, { release: release.trim() }) as Promise<ImportRunDetail>,
    onSuccess: (run) => {
      void queryClient.invalidateQueries({ queryKey: ["admin", "directory"] });
      router.push(`/admin/directory/imports/${run.id}`);
    },
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Preview an IPEDS release</CardTitle>
        <CardDescription>
          Upload the official directory file (HD2024.zip from NCES). The preview reports what an import would change. It
          changes nothing in the directory.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (file && release.trim()) preview.mutate();
          }}
        >
          {preview.error ? <FormError message={directoryErrorMessage(preview.error)} /> : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field>
              <FieldLabel htmlFor={`${id}-release`}>Release</FieldLabel>
              <Input
                id={`${id}-release`}
                value={release}
                onChange={(event) => setRelease(event.target.value)}
                placeholder="HD2024 (final)"
                maxLength={40}
                autoComplete="off"
              />
              <FieldDescription>Final releases only.</FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor={`${id}-file`}>File</FieldLabel>
              <Input
                id={`${id}-file`}
                type="file"
                accept=".zip,.csv"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
              <FieldDescription>HD2024.zip or hd2024.csv, unchanged.</FieldDescription>
            </Field>
          </div>
          <Button type="submit" disabled={!file || !release.trim() || preview.isPending} className="max-sm:h-11">
            {preview.isPending ? <Spinner /> : <FileUp aria-hidden="true" />} Preview
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

export function ImportsView() {
  const [offset, setOffset] = useState(0);
  const query = { limit: PAGE_SIZE, offset };
  const list = useQuery({
    queryKey: qk.admin.directoryImports(query),
    queryFn: () => unwrap(api.GET("/api/v1/admin/directory/imports", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="space-y-6">
      <PreviewForm />
      <section className="space-y-3" aria-labelledby="imports-heading">
        <h2 id="imports-heading" className="text-base font-semibold">
          Imports
        </h2>
        {list.isLoading ? (
          <CardListSkeleton count={3} />
        ) : list.isError || !list.data ? (
          <AdminError error={list.error} onRetry={() => void list.refetch()} what="The import list" />
        ) : list.data.items.length === 0 ? (
          <EmptyState icon={FileUp} title="No imports yet" description="Previews and applied imports appear here." />
        ) : (
          <>
            <div className={cn("overflow-x-auto rounded-xl border", list.isPlaceholderData && "opacity-60")}>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Release</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>File</TableHead>
                    <TableHead>Started</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {list.data.items.map((run) => (
                    <TableRow key={run.id}>
                      <TableCell>
                        <Link href={`/admin/directory/imports/${run.id}`} className="font-medium hover:text-primary-ink hover:underline">
                          {run.release}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <RunStatusBadge status={run.status} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {run.file_name} · {run.row_count} rows
                      </TableCell>
                      <TableCell className="text-muted-foreground">{formatDate(run.started_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <Pagination total={list.data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} />
          </>
        )}
      </section>
    </div>
  );
}
