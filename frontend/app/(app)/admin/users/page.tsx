import type { Metadata } from "next";
import { Suspense } from "react";

import { MemberSearch } from "@/components/admin/member-views";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Members" };

export default function AdminUsersPage() {
  return (
    <Suspense fallback={<CardListSkeleton count={3} />}>
      <MemberSearch />
    </Suspense>
  );
}
