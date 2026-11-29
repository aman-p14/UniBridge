import type { Metadata } from "next";
import { Suspense } from "react";

import { DomainList } from "@/components/admin/domains/domain-list";
import { VerificationSwitchCard } from "@/components/admin/domains/verification-switch";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Email domains" };

export default function AdminDomainsPage() {
  return (
    // Filters live in the URL (useSearchParams), which must sit inside Suspense.
    <div className="space-y-5">
      {/* Administrators only (renders nothing for moderators). */}
      <VerificationSwitchCard />
      <Suspense fallback={<CardListSkeleton count={4} />}>
        <DomainList />
      </Suspense>
    </div>
  );
}
