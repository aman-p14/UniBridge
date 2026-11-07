import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { Container } from "@/components/layout/container";
import { AskQuestionForm } from "@/components/questions/ask-question-form";
import { CardListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = {
  title: "Ask a question",
  robots: { index: false },
};

/** Signed-in members only (proxy.ts redirects visitors without a session; AuthGuard the rest). */
export default function AskQuestionPage() {
  return (
    <AuthGuard>
      <Suspense
        fallback={
          <Container size="narrow" className="py-10">
            <CardListSkeleton count={2} />
          </Container>
        }
      >
        <AskQuestionForm />
      </Suspense>
    </AuthGuard>
  );
}
