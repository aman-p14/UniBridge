import type { Metadata } from "next";
import { Suspense } from "react";

import { ImportDetail } from "@/components/admin/directory/import-detail";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Directory import" };

export default function AdminDirectoryImportPage({ params }: PageProps<"/admin/directory/imports/[id]">) {
  return (
    <Suspense fallback={<CardListSkeleton count={3} />}>
      {params.then(({ id }) => (
        <ImportDetail key={id} runId={id} />
      ))}
    </Suspense>
  );
}
