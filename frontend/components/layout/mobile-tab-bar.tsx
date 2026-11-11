"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { isActive, MOBILE_TABS, type NavItem } from "@/components/layout/nav-config";
import { UnreadMessagesBadge } from "@/components/messages/unread-badge";
import { cn } from "@/lib/utils";

function TabLink({ item, active }: { item: NavItem; active: boolean }) {
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "relative flex h-14 flex-col items-center justify-center gap-0.5 text-xs font-medium text-muted-foreground transition-colors",
        active && "text-primary-ink before:absolute before:inset-x-5 before:top-0 before:h-0.5 before:rounded-full before:bg-primary",
      )}
    >
      <Icon className="size-5" aria-hidden="true" />
      {item.label}
      {item.badge === "messages" ? <UnreadMessagesBadge className="absolute top-1.5 left-1/2 ml-1.5" /> : null}
    </Link>
  );
}

/** `usePathname` suspends while prerendering dynamic routes, so it lives behind Suspense. */
function ActiveTabs() {
  const pathname = usePathname();
  return MOBILE_TABS.map((item) => (
    <li key={item.href}>
      <TabLink item={item} active={isActive(pathname, item)} />
    </li>
  ));
}

function StaticTabs() {
  return MOBILE_TABS.map((item) => (
    <li key={item.href}>
      <TabLink item={item} active={false} />
    </li>
  ));
}

/** Bottom navigation for signed-in members on small screens (spec §3 mobile navigation). Hidden inside an open conversation, which has its own back button. */
export function MobileTabBar() {
  return (
    <nav
      aria-label="Primary"
      className="fixed inset-x-0 bottom-0 z-40 border-t bg-card group-has-[[data-thread-open]]/app:hidden lg:hidden"
      style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)" }}
    >
      <ul className="mx-auto grid max-w-lg grid-cols-5">
        <Suspense fallback={<StaticTabs />}>
          <ActiveTabs />
        </Suspense>
      </ul>
    </nav>
  );
}
