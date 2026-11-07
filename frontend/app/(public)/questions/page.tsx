import type { Metadata } from "next";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { QuestionsDirectory } from "@/components/questions/questions-directory";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = {
  title: "Questions & answers",
  description: "Questions about universities, answered by students from their own experience.",
};

export default function QuestionsPage() {
  return (
    // Filters live in the URL (useSearchParams), which must sit inside Suspense.
    <Suspense
      fallback={
        <Container className="py-10">
          <CardListSkeleton count={4} />
        </Container>
      }
    >
      <QuestionsDirectory />
    </Suspense>
  );
}
