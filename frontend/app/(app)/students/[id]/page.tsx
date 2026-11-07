import type { Metadata } from "next";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { CardListSkeleton } from "@/components/shared/states";
import { StudentProfileView } from "@/components/students/student-profile-view";

export const metadata: Metadata = {
  title: "Student profile",
  robots: { index: false },
};

export default function StudentProfilePage({ params }: PageProps<"/students/[id]">) {
  return (
    <Suspense
      fallback={
        <Container className="py-8">
          <CardListSkeleton count={2} />
        </Container>
      }
    >
      {params.then(({ id }) => (
        <StudentProfileView userId={id} />
      ))}
    </Suspense>
  );
}
