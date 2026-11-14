"use client";

import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { cn } from "@/lib/utils";

export type SubNavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  /** Also current on deeper paths (e.g. /admin/reports/<id> under Reports). Default: exact match. */
  prefix?: boolean;
};

function Links({ items, pathname }: { items: SubNavItem[]; pathname: string | null }) {
  return items.map(({ href, label, icon: Icon, prefix }) => {
    const active = pathname !== null && (prefix ? pathname === href || pathname.startsWith(`${href}/`) : pathname === href);
    return (
      <li key={href}>
        <Link
          href={href}
          aria-current={active ? "page" : undefined}
          className={cn(
            "flex min-h-10 items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
            active && "bg-brand-soft text-primary-ink hover:bg-brand-soft hover:text-primary-ink",
          )}
        >
          <Icon className="size-4 shrink-0" aria-hidden="true" />
          {label}
        </Link>
      </li>
    );
  });
}

function ActiveLinks({ items }: { items: SubNavItem[] }) {
  return <Links items={items} pathname={usePathname()} />;
}

/**
 * Section navigation (Settings, Moderation). Items wrap onto more rows instead of scrolling
 * sideways, so on a phone every item, and the current one, stays visible; the current page is
 * marked with `aria-current`. `vertical` stacks the items from 1024px (the settings sidebar).
 */
export function SubNav({ label, items, vertical = false }: { label: string; items: SubNavItem[]; vertical?: boolean }) {
  return (
    <nav aria-label={label}>
      <ul className={cn("flex flex-wrap gap-1", vertical && "lg:flex-col")}>
        <Suspense fallback={<Links items={items} pathname={null} />}>
          <ActiveLinks items={items} />
        </Suspense>
      </ul>
    </nav>
  );
}
