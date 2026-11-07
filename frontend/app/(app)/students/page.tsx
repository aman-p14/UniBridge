import type { Metadata } from "next";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { CardListSkeleton } from "@/components/shared/states";
import { StudentsView } from "@/components/students/students-view";

export const metadata: Metadata = {
  title: "Students",
};

export default function StudentsPage() {
  return (
    // Filters live in the URL (useSearchParams), which must sit inside Suspense.
    <Suspense
      fallback={
        <Container className="py-10">
          <CardListSkeleton count={3} />
        </Container>
      }
    >
      <StudentsView />
    </Suspense>
  );
}
