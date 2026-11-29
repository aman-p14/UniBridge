import type { Metadata } from "next";
import { Suspense } from "react";

import { DomainList } from "@/components/admin/domains/domain-list";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Email domains" };

export default function AdminDomainsPage() {
  return (
    // Filters live in the URL (useSearchParams), which must sit inside Suspense.
    <Suspense fallback={<CardListSkeleton count={4} />}>
      <DomainList />
    </Suspense>
  );
}
