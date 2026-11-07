import Link from "next/link";

import { cn } from "@/lib/utils";
import { siteConfig } from "@/lib/site";

/** Bridge mark: two arcs meeting over a span: two communities, one connection. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      aria-hidden="true"
      className={cn("size-8 shrink-0", className)}
      fill="none"
    >
      <rect width="32" height="32" rx="8" className="fill-primary" />
      <path
        d="M7 21.5c0-5 4-9 9-9s9 4 9 9"
        className="stroke-primary-foreground"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <path d="M6.5 21.5h19" className="stroke-primary-foreground" strokeWidth="2.4" strokeLinecap="round" />
      <path
        d="M11.5 21.5v-3.2M16 21.5v-6M20.5 21.5v-3.2"
        className="stroke-coral"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function Logo({ className, href = "/" }: { className?: string; href?: string }) {
  return (
    <Link
      href={href}
      className={cn(
        "group inline-flex items-center gap-2 rounded-lg focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
        className,
      )}
      aria-label={`${siteConfig.name} home`}
    >
      <LogoMark />
      <span className="font-heading text-lg font-bold tracking-tight">{siteConfig.name}</span>
    </Link>
  );
}
