import type { Metadata } from "next";

import { GroupsView } from "@/components/admin/domains/queues";

export const metadata: Metadata = { title: "Institution groups" };

export default function AdminInstitutionGroupsPage() {
  return <GroupsView />;
}
