import type { ReactNode } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { MobileTabBar } from "@/components/layout/mobile-tab-bar";
import { SiteHeader } from "@/components/layout/site-header";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    // An open conversation on a phone (`data-thread-open`) takes the full height: no tab bar, no bottom padding.
    <div className="group/app flex min-h-dvh flex-col bg-muted/30">
      <SiteHeader />
      <main id="main" className="flex-1 pb-24 group-has-[[data-thread-open]]/app:max-lg:pb-0 lg:pb-12">
        <AuthGuard>{children}</AuthGuard>
      </main>
      <MobileTabBar />
    </div>
  );
}
