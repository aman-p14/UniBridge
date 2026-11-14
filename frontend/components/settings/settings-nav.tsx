"use client";

import { Bell, GraduationCap, Lock, ShieldBan, UserCog } from "lucide-react";

import { SubNav, type SubNavItem } from "@/components/layout/sub-nav";

const ITEMS: SubNavItem[] = [
  { href: "/settings/account", label: "Account", icon: UserCog },
  { href: "/settings/affiliations", label: "Universities & verification", icon: GraduationCap },
  { href: "/settings/privacy", label: "Privacy", icon: Lock },
  { href: "/settings/notifications", label: "Notifications", icon: Bell },
  { href: "/settings/blocked", label: "Blocked members", icon: ShieldBan },
];

/** Settings sections: wrapped rows on phones and tablets, a vertical list from 1024px. */
export function SettingsNav() {
  return <SubNav label="Settings" items={ITEMS} vertical />;
}
