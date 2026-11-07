import type { Metadata } from "next";

import { AdminNav, StaffOnly } from "@/components/admin/admin-ui";
import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";

export const metadata: Metadata = {
  title: { template: "%s · Moderation · UniBridge", default: "Moderation · UniBridge" },
  robots: { index: false, follow: false },
};

/** Staff area. The pages render (and fetch) only for active moderators and admins; the API
 * enforces the same roles on every `/admin` request regardless of what the browser shows. */
export default function AdminLayout({ children }: LayoutProps<"/admin">) {
  return (
    <Container className="py-8 sm:py-10">
      <PageHeader
        title="Moderation"
        description="Review reports, act on accounts and check the history. Everything here is recorded."
      />
      <StaffOnly>
        <div className="space-y-6">
          <AdminNav />
          {children}
        </div>
      </StaffOnly>
    </Container>
  );
}
