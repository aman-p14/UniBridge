"use client";

import { MobileTabBar } from "@/components/layout/mobile-tab-bar";
import { useMe } from "@/hooks/use-me";

/** Shows the mobile tab bar on public pages (Explore, Q&A) when the visitor is signed in. */
export function SignedInTabBar() {
  const { data: me } = useMe();
  if (!me) return null;
  return (
    <>
      <div className="h-16 lg:hidden" aria-hidden="true" />
      <MobileTabBar />
    </>
  );
}
