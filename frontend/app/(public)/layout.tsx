import type { ReactNode } from "react";

import { OnboardingReminder } from "@/components/layout/onboarding-reminder";
import { SignedInTabBar } from "@/components/layout/signed-in-tab-bar";
import { SiteFooter } from "@/components/layout/site-footer";
import { SiteHeader } from "@/components/layout/site-header";

export default function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />
      <OnboardingReminder />
      <main id="main" className="flex-1">
        {children}
      </main>
      <SiteFooter />
      <SignedInTabBar />
    </div>
  );
}
