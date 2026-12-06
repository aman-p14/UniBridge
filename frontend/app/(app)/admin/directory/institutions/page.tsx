import type { Metadata } from "next";
import { Suspense } from "react";

import { InstitutionsView } from "@/components/admin/directory/institutions-view";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Directory institutions" };

export default function AdminDirectoryInstitutionsPage() {
  return (
    // The import filter lives in the URL (useSearchParams), which must sit inside Suspense.
    <Suspense fallback={<CardListSkeleton count={4} />}>
      <InstitutionsView />
    </Suspense>
  );
}
