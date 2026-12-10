import type { Metadata } from "next";

import { PendingCoursesView } from "@/components/admin/pending-courses";

export const metadata: Metadata = { title: "Submitted courses" };

export default function AdminCoursesPage() {
  return <PendingCoursesView />;
}
