import type { ReactNode } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { Container } from "@/components/layout/container";
import { Logo } from "@/components/layout/logo";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { OnboardingExit } from "@/components/onboarding/onboarding-exit";

export default function OnboardingLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-muted/30">
      <header className="border-b bg-background">
        <Container size="narrow" className="flex h-16 items-center justify-between">
          <Logo href="/onboarding" />
          <div className="flex items-center gap-1">
            <OnboardingExit />
            <ThemeToggle />
          </div>
        </Container>
      </header>
      <main id="main" className="flex-1 py-8 sm:py-12">
        <AuthGuard requireOnboarding={false}>{children}</AuthGuard>
      </main>
    </div>
  );
}
