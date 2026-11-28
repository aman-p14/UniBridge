import type { ReactNode } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { AppFooter } from "@/components/layout/app-footer";
import { MobileTabBar } from "@/components/layout/mobile-tab-bar";
import { SiteHeader } from "@/components/layout/site-header";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    // An open conversation on a phone (`data-thread-open`) takes the full height: no tab bar, no bottom padding.
    <div className="group/app flex min-h-dvh flex-col bg-muted/30">
      <SiteHeader />
      {/* On phones the footer, not main, carries the space the fixed tab bar needs. */}
      <main id="main" className="flex-1 pb-8 group-has-[[data-thread-open]]/app:max-lg:pb-0 lg:pb-12">
        <AuthGuard>{children}</AuthGuard>
      </main>
      <AppFooter />
      <MobileTabBar />
    </div>
  );
}
