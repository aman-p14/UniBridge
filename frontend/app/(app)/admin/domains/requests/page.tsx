import type { Metadata } from "next";

import { RequestQueue } from "@/components/admin/domains/queues";

export const metadata: Metadata = { title: "Domain requests" };

export default function AdminDomainRequestsPage() {
  return <RequestQueue />;
}
