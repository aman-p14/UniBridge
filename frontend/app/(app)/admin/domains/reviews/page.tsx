import type { Metadata } from "next";

import { ReviewQueue } from "@/components/admin/domains/queues";

export const metadata: Metadata = { title: "Verification reviews" };

export default function AdminVerificationReviewsPage() {
  return <ReviewQueue />;
}
