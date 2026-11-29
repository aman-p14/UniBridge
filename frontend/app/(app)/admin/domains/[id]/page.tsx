import type { Metadata } from "next";

import { DomainDetailView } from "@/components/admin/domains/domain-detail";

export const metadata: Metadata = { title: "Email domain" };

export default async function AdminDomainPage({ params }: PageProps<"/admin/domains/[id]">) {
  const { id } = await params;
  return <DomainDetailView domainId={id} />;
}
