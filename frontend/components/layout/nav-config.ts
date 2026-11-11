import {
  Compass,
  GraduationCap,
  LayoutDashboard,
  MessageCircleQuestion,
  MessageSquare,
  UserCheck,
  Users,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** Extra path prefixes that should mark this item active. */
  match?: string[];
  /** Live count shown next to the label. */
  badge?: "messages";
}

/* Only destinations that exist are linked. */

/** Spec §3: public navigation. */
export const PUBLIC_NAV: NavItem[] = [
  { href: "/", label: "Home", icon: Compass },
  { href: "/universities", label: "Explore Universities", icon: GraduationCap },
  { href: "/questions", label: "Questions", icon: MessageCircleQuestion },
  { href: "/how-it-works", label: "How It Works", icon: Compass },
];

/** Spec §3: authenticated navigation (Profile & Settings live in the user menu). */
export const APP_NAV: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/universities", label: "Explore", icon: GraduationCap },
  { href: "/students", label: "Students", icon: Users },
  { href: "/questions", label: "Questions", icon: MessageCircleQuestion },
  { href: "/connections", label: "Connections", icon: UserCheck },
  { href: "/messages", label: "Messages", icon: MessageSquare, badge: "messages" },
];

/** Bottom tab bar on mobile (most-used destinations). */
export const MOBILE_TABS: NavItem[] = [
  { href: "/dashboard", label: "Home", icon: LayoutDashboard },
  { href: "/universities", label: "Explore", icon: GraduationCap },
  { href: "/students", label: "Students", icon: Users },
  { href: "/questions", label: "Q&A", icon: MessageCircleQuestion },
  // Requests live under Messages on phones (a Messages | Connections switch on both pages).
  { href: "/messages", label: "Messages", icon: MessageSquare, badge: "messages", match: ["/connections"] },
];

export function isActive(pathname: string, item: NavItem): boolean {
  const prefixes = [item.href, ...(item.match ?? [])];
  return prefixes.some((prefix) =>
    prefix === "/" ? pathname === "/" : pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}
