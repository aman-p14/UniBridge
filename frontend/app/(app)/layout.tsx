import type { ReactNode } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { MobileTabBar } from "@/components/layout/mobile-tab-bar";
import { SiteHeader } from "@/components/layout/site-header";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-muted/30">
      <SiteHeader />
      <main id="main" className="flex-1 pb-24 lg:pb-12">
        <AuthGuard>{children}</AuthGuard>
      </main>
      <MobileTabBar />
    </div>
  );
}
