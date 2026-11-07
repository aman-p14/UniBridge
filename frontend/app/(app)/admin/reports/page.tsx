import type { Metadata } from "next";
import { Suspense } from "react";

import { ReportQueue } from "@/components/admin/report-queue";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Reports" };

export default function AdminReportsPage() {
  return (
    // Filters live in the URL (useSearchParams), which must sit inside Suspense.
    <Suspense fallback={<CardListSkeleton count={3} />}>
      <ReportQueue />
    </Suspense>
  );
}
