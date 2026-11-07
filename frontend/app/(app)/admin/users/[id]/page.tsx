import type { Metadata } from "next";
import { Suspense } from "react";

import { MemberModerationView } from "@/components/admin/member-views";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Member" };

export default function AdminUserPage({ params }: PageProps<"/admin/users/[id]">) {
  return (
    <Suspense fallback={<CardListSkeleton count={2} />}>
      {params.then(({ id }) => (
        <MemberModerationView userId={id} />
      ))}
    </Suspense>
  );
}
