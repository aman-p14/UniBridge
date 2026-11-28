import Link from "next/link";

import { Container } from "@/components/layout/container";
import { siteConfig } from "@/lib/site";

const LINKS = [
  { href: "/privacy", label: "Privacy" },
  { href: "/terms", label: "Terms" },
  { href: "/guidelines", label: "Community guidelines" },
  { href: "/how-it-works#verification", label: "How verification works" },
];

const LINK = "inline-flex min-h-6 items-center underline-offset-4 hover:text-primary-ink hover:underline";

/**
 * Signed-in pages: policies, guidelines and support always one click away (the public footer's
 * essentials, compact). On phones its bottom padding keeps it clear of the fixed tab bar; inside an
 * open conversation it's hidden, like the tab bar (`data-thread-open`, read by the app layout).
 */
export function AppFooter() {
  return (
    <footer className="border-t bg-card group-has-[[data-thread-open]]/app:max-lg:hidden">
      <Container className="flex flex-col gap-2 pt-4 pb-24 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between lg:pb-4">
        <nav aria-label="Policies and help">
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {LINKS.map((link) => (
              <li key={link.href}>
                <Link href={link.href} className={LINK}>
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <p>
          Questions?{" "}
          <a href={`mailto:${siteConfig.supportEmail}`} className={LINK}>
            {siteConfig.supportEmail}
          </a>
        </p>
      </Container>
    </footer>
  );
}
