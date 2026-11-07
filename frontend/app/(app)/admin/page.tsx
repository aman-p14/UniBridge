import type { Metadata } from "next";

import { ModerationOverviewView } from "@/components/admin/overview-view";

export const metadata: Metadata = { title: "Overview" };

export default function AdminOverviewPage() {
  return <ModerationOverviewView />;
}
