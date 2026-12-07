import type { Metadata } from "next";

import { ImportsView } from "@/components/admin/directory/imports-view";

export const metadata: Metadata = { title: "Directory imports" };

export default function AdminDirectoryPage() {
  return <ImportsView />;
}
