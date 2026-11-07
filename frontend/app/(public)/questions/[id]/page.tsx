import type { Metadata } from "next";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { QuestionDetailView } from "@/components/questions/question-detail";
import { LineSkeleton } from "@/components/shared/states";
import { safeServerData, serverApi } from "@/lib/api/server";

export async function generateMetadata({ params }: PageProps<"/questions/[id]">): Promise<Metadata> {
  const { id } = await params;
  // Public data only: no cookies, so hidden or deleted questions never leak into metadata.
  const { data } = await safeServerData(serverApi.GET("/api/v1/questions/{question_id}", { params: { path: { question_id: id } } }));
  return data ? { title: data.title, description: data.body.slice(0, 160) } : { title: "Question" };
}

export default function QuestionPage({ params }: PageProps<"/questions/[id]">) {
  return (
    <Suspense
      fallback={
        <Container size="narrow" className="py-8">
          <LineSkeleton lines={8} />
        </Container>
      }
    >
      {params.then(({ id }) => (
        <QuestionDetailView questionId={id} />
      ))}
    </Suspense>
  );
}
