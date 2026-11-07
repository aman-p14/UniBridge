"use client";

import { Bell, GraduationCap, Lock, ShieldBan, UserCog } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { cn } from "@/lib/utils";

const ITEMS = [
  { href: "/settings/account", label: "Account", icon: UserCog },
  { href: "/settings/affiliations", label: "Universities & verification", icon: GraduationCap },
  { href: "/settings/privacy", label: "Privacy", icon: Lock },
  { href: "/settings/notifications", label: "Notifications", icon: Bell },
  { href: "/settings/blocked", label: "Blocked members", icon: ShieldBan },
];

function Links({ pathname }: { pathname: string | null }) {
  return ITEMS.map(({ href, label, icon: Icon }) => {
    const active = pathname === href;
    return (
      <li key={href} className="shrink-0">
        <Link
          href={href}
          aria-current={active ? "page" : undefined}
          className={cn(
            "flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
            active && "bg-brand-soft text-primary-ink hover:bg-brand-soft hover:text-primary-ink",
          )}
        >
          <Icon className="size-4" aria-hidden="true" />
          {label}
        </Link>
      </li>
    );
  });
}

function ActiveLinks() {
  return <Links pathname={usePathname()} />;
}

export function SettingsNav() {
  return (
    <nav aria-label="Settings">
      <ul className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1 lg:flex-col lg:overflow-visible">
        <Suspense fallback={<Links pathname={null} />}>
          <ActiveLinks />
        </Suspense>
      </ul>
    </nav>
  );
}
