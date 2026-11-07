import type { Metadata } from "next";
import { Suspense } from "react";

import { ConnectionsView } from "@/components/connections/connections-view";
import { Container } from "@/components/layout/container";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = {
  title: "Connections",
};

export default function ConnectionsPage() {
  return (
    // The active tab lives in the URL (useSearchParams), which must sit inside Suspense.
    <Suspense
      fallback={
        <Container className="py-10">
          <CardListSkeleton count={3} />
        </Container>
      }
    >
      <ConnectionsView />
    </Suspense>
  );
}
