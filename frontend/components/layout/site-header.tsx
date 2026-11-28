"use client";

import { Menu } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";

import { Container } from "@/components/layout/container";
import { Logo } from "@/components/layout/logo";
import { APP_NAV, isActive, PUBLIC_NAV, type NavItem } from "@/components/layout/nav-config";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { UserMenu } from "@/components/layout/user-menu";
import { UnreadMessagesBadge } from "@/components/messages/unread-badge";
import { NotificationBell } from "@/components/notifications/notification-bell";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useMe } from "@/hooks/use-me";
import { cn } from "@/lib/utils";

function NavLink({ item, active }: { item: NavItem; active: boolean }) {
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "relative inline-flex h-9 items-center rounded-lg px-3 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none",
        active && "bg-lavender text-primary-ink hover:bg-lavender hover:text-primary-ink",
      )}
    >
      {item.label}
      {item.badge === "messages" ? <UnreadMessagesBadge className="ml-1.5" /> : null}
    </Link>
  );
}

/** `usePathname` suspends while prerendering dynamic routes, so it lives behind Suspense. */
function ActiveNavLinks({ nav }: { nav: NavItem[] }) {
  const pathname = usePathname();
  return nav.map((item) => (
    <NavLink key={item.href} item={item} active={isActive(pathname, item)} />
  ));
}

export function SiteHeader() {
  const { data: me, isLoading, isError, failureCount } = useMe();
  // Only the first check shows a placeholder. If it fails (API unreachable) the sign-in state is
  // unknown, not "signed out": the header offers what a visitor can do (Sign in, Get started) and no
  // member controls, but nothing is cleared. The session cookie is untouched, retries continue,
  // and the member's controls replace these as soon as a check succeeds.
  const checking = isLoading && failureCount === 0;
  const authState = me ? "signed-in" : checking ? "checking" : isLoading || isError ? "unknown" : "signed-out";
  const [open, setOpen] = useState(false);
  const nav = me ? APP_NAV : PUBLIC_NAV;

  return (
    <header className="sticky top-0 z-40 border-b bg-card">
      {/* Same width as page content (default container), so the logo lines up with page edges. */}
      <Container className="flex h-16 items-center gap-2 sm:gap-3">
        <Logo href={me ? "/dashboard" : "/"} />
        <nav aria-label="Main" className="ml-4 hidden items-center gap-0.5 lg:flex">
          <Suspense
            fallback={nav.map((item) => (
              <NavLink key={item.href} item={item} active={false} />
            ))}
          >
            <ActiveNavLinks nav={nav} />
          </Suspense>
        </nav>
        <div className="ml-auto flex items-center gap-1 sm:gap-1.5" data-auth-state={authState}>
          {checking ? (
            <Skeleton className="h-8 w-28 rounded-lg" />
          ) : me ? (
            <>
              <NotificationBell />
              <UserMenu me={me} />
            </>
          ) : (
            <>
              {/* Below 640px the theme choice lives in the menu, so the header's 44px controls fit at 320px. */}
              <div className="max-sm:hidden">
                <ThemeToggle />
              </div>
              <Button variant="ghost" asChild className="hidden sm:inline-flex">
                <Link href="/login">Sign in</Link>
              </Button>
              {/* 44px tall on phones, like the other header controls there. */}
              <Button asChild className="max-sm:h-11">
                <Link href="/register">Get started</Link>
              </Button>
            </>
          )}
          {!me ? (
            <Sheet open={open} onOpenChange={setOpen}>
              <SheetTrigger asChild>
                <Button variant="ghost" size="icon" className="max-sm:size-11 lg:hidden" aria-label="Open menu">
                  <Menu className="size-5" />
                </Button>
              </SheetTrigger>
              <SheetContent side="right" className="w-72">
                <SheetHeader>
                  <SheetTitle>Menu</SheetTitle>
                </SheetHeader>
                <nav aria-label="Mobile" className="flex flex-col gap-1 px-4">
                  {PUBLIC_NAV.map((item) => (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setOpen(false)}
                      className="rounded-lg px-3 py-2.5 text-sm font-medium hover:bg-muted"
                    >
                      {item.label}
                    </Link>
                  ))}
                  <Link
                    href="/login"
                    onClick={() => setOpen(false)}
                    className="rounded-lg px-3 py-2.5 text-sm font-medium hover:bg-muted"
                  >
                    Sign in
                  </Link>
                </nav>
                <div className="flex items-center justify-between px-7 pt-2 sm:hidden">
                  <span className="text-sm font-medium">Theme</span>
                  <ThemeToggle />
                </div>
              </SheetContent>
            </Sheet>
          ) : null}
        </div>
      </Container>
      {authState === "unknown" ? (
        // We can't tell whether this visitor is signed in, so the notice doesn't claim either. It says
        // only what we know: nothing here cleared a session (not that a session is still valid, which
        // it may not be once it expires). It goes away when a check succeeds.
        <div role="status" className="border-t border-warning/30 bg-warning/10">
          <Container className="py-2 text-sm text-pretty text-foreground">
            We can&apos;t reach UniBridge right now, so some things won&apos;t load. If you were signed in, your
            session hasn&apos;t been cleared. We&apos;ll keep trying.
          </Container>
        </div>
      ) : null}
    </header>
  );
}
