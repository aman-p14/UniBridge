import type { ReactNode } from "react";
import { Suspense } from "react";

import { AuthPanel, AuthPanelIntro } from "@/components/auth/auth-panel";
import { Logo } from "@/components/layout/logo";
import { ThemeToggle } from "@/components/layout/theme-toggle";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.05fr]">
      {/* Desktop only. The lavender stays (it's the one tint here); its content depends on the page. */}
      <aside aria-label="About UniBridge" className="hidden flex-col gap-8 border-r bg-lavender px-10 py-8 lg:flex xl:px-12">
        <Logo />
        <div className="my-auto w-full max-w-md self-center">
          <Suspense fallback={<AuthPanelIntro />}>
            <AuthPanel />
          </Suspense>
        </div>
        <p className="text-xs text-foreground/75">Free for students during the pilot · Members must be 18 or older</p>
      </aside>
      <div className="flex flex-col">
        <header className="flex items-center justify-between p-4 sm:p-6">
          <Logo className="lg:invisible" />
          <ThemeToggle />
        </header>
        {/* Phones: the form starts near the top instead of floating mid-screen, with 40px fields. */}
        <main id="main" className="flex flex-1 justify-center px-4 pt-4 pb-12 sm:px-6 sm:pt-8 lg:items-center lg:pt-0">
          <div className="w-full max-w-md [&_[data-slot=input]]:h-10">
            {children}
            {/* The panel's reassurance, for screens where the panel is hidden. */}
            <p className="mt-10 border-t pt-4 text-xs text-pretty text-muted-foreground lg:hidden">
              Verified university emails · Private by default · Messages only after you connect · Members must be 18 or
              older
            </p>
          </div>
        </main>
      </div>
    </div>
  );
}
