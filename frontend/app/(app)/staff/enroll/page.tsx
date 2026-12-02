import type { Metadata } from "next";

import { Container } from "@/components/layout/container";
import { StaffEnrollView } from "@/components/staff/staff-enroll-view";

export const metadata: Metadata = {
  title: "Set up your staff passkey",
  robots: { index: false, follow: false },
};

export default function StaffEnrollPage() {
  return (
    <Container className="py-8 sm:py-10">
      <StaffEnrollView />
    </Container>
  );
}
