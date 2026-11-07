import type { Metadata } from "next";

import { VerifyUniversityView } from "@/components/settings/verify-university-view";

export const metadata: Metadata = {
  title: "Verify university email",
  robots: { index: false },
};

export default function VerifyUniversityPage() {
  return <VerifyUniversityView />;
}
