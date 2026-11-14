"use client";

import Link from "next/link";

import { useMeAfterHydration } from "@/hooks/use-me";

export type FooterLink = { href: string; label: string };

/** Account links swap with sign-in state; everything else in a footer column is static. */
const SIGNED_OUT: FooterLink[] = [
  { href: "/register", label: "Create an account" },
  { href: "/login", label: "Sign in" },
];
const SIGNED_IN: FooterLink[] = [
  { href: "/dashboard", label: "Your dashboard" },
  { href: "/profile", label: "Your profile" },
];

const LINK = "inline-flex min-h-6 items-center text-sm text-muted-foreground transition-colors hover:text-primary-ink";

/**
 * A footer column's links. `account` columns lead with the sign-in-aware links: signed-out
 * visitors see Create an account and Sign in; members see their dashboard and profile instead.
 * The server HTML and the first client render are the signed-out set (`useMeAfterHydration`), so
 * the footer never causes a hydration mismatch.
 */
export function FooterLinks({ links, account = false }: { links: FooterLink[]; account?: boolean }) {
  const { data: me } = useMeAfterHydration();
  const all = account ? [...(me ? SIGNED_IN : SIGNED_OUT), ...links] : links;
  return (
    <ul className="space-y-1">
      {all.map((link) => (
        <li key={link.href}>
          <Link href={link.href} className={LINK}>
            {link.label}
          </Link>
        </li>
      ))}
    </ul>
  );
}
