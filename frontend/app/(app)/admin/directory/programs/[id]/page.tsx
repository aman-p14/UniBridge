import type { Metadata } from "next";
import { Suspense } from "react";

import { ProgramImportDetail } from "@/components/admin/directory/program-imports";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Program import" };

export default function AdminProgramImportPage({ params }: PageProps<"/admin/directory/programs/[id]">) {
  return (
    <Suspense fallback={<CardListSkeleton count={3} />}>
      {params.then(({ id }) => (
        <ProgramImportDetail key={id} runId={id} />
      ))}
    </Suspense>
  );
}
