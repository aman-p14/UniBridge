"use client";

import { LogOut } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useLogout } from "@/hooks/use-me";

/**
 * Ways out of onboarding. "Finish later" goes to the public directory, which works for members who
 * haven't finished; app pages still send them back here (AuthGuard), where this tab's saved answers
 * are restored. "Sign out" ends the session and forgets the saved answers (see `useLogout`).
 */
export function OnboardingExit() {
  const logout = useLogout();
  return (
    <div className="flex items-center gap-1">
      {/* 44px tall on phones, where these sit at the top of the screen. */}
      <Button variant="ghost" size="sm" asChild className="max-sm:min-h-11">
        <Link href="/universities">Finish later</Link>
      </Button>
      <Button variant="ghost" size="sm" disabled={logout.isPending} onClick={() => logout.mutate()} className="max-sm:min-h-11 max-sm:min-w-11">
        {logout.isPending ? <Spinner /> : <LogOut />}
        {/* Icon-only on narrow phones, where the header has no room for both labels. */}
        <span className="max-sm:sr-only">Sign out</span>
      </Button>
    </div>
  );
}
