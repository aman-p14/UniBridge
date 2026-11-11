import Link from "next/link";

import { Container } from "@/components/layout/container";
import { Logo } from "@/components/layout/logo";
import { CurrentYear } from "@/components/shared/current-year";
import { siteConfig } from "@/lib/site";

// Only destinations that exist are linked.
const COLUMNS = [
  {
    title: "Explore",
    links: [
      { href: "/universities", label: "Universities" },
      { href: "/questions", label: "Questions & answers" },
      { href: "/how-it-works", label: "How it works" },
    ],
  },
  {
    title: "Community",
    links: [
      { href: "/register", label: "Create an account" },
      { href: "/login", label: "Sign in" },
      { href: "/guidelines", label: "Community guidelines" },
    ],
  },
  {
    title: "Trust & policies",
    links: [
      { href: "/privacy", label: "Privacy" },
      { href: "/terms", label: "Terms" },
      { href: "/how-it-works#verification", label: "How verification works" },
    ],
  },
];

export function SiteFooter() {
  return (
    <footer className="mt-auto border-t bg-card">
      <Container className="grid gap-10 py-12 md:grid-cols-[1.4fr_repeat(3,1fr)]">
        <div className="space-y-3">
          <Logo />
          <p className="max-w-xs text-sm text-muted-foreground">{siteConfig.tagline}</p>
          <p className="inline-flex items-center gap-2 text-sm font-medium">
            <span className="size-2 rounded-full bg-coral" aria-hidden="true" />
            Now in pilot with students in Texas
          </p>
          <p className="max-w-xs text-xs text-muted-foreground">
            UniBridge is an independent student community and is not affiliated with or endorsed by
            any university. Pilot: members must be 18 or older.
          </p>
        </div>
        {COLUMNS.map((column) => (
          <nav key={column.title} aria-label={column.title} className="space-y-3">
            <h2 className="text-sm font-semibold text-foreground">{column.title}</h2>
            <ul className="space-y-1">
              {column.links.map((link) => (
                <li key={link.href}>
                  <Link
                    href={link.href}
                    className="inline-flex min-h-6 items-center text-sm text-muted-foreground transition-colors hover:text-primary-ink"
                  >
                    {link.label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </Container>
      <Container>
        {/* The divider starts where the text does (not at the container's padding edge). */}
        <div className="flex flex-col gap-2 border-t py-6 text-xs text-muted-foreground sm:flex-row sm:justify-between">
          <p>
            © <CurrentYear /> {siteConfig.name}. Built for students.
          </p>
          <p>Questions? {siteConfig.supportEmail}</p>
        </div>
      </Container>
    </footer>
  );
}
