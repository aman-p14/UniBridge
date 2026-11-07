import type { Metadata } from "next";
import { Suspense } from "react";

import { ReportDetailView } from "@/components/admin/report-detail-view";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Report" };

export default function AdminReportPage({ params }: PageProps<"/admin/reports/[id]">) {
  return (
    <Suspense fallback={<CardListSkeleton count={2} />}>
      {params.then(({ id }) => (
        <ReportDetailView reportId={id} />
      ))}
    </Suspense>
  );
}
