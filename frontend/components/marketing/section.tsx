import type { ReactNode } from "react";

import { Container } from "@/components/layout/container";
import { cn } from "@/lib/utils";

// Lavender is kept for one meaning on marketing pages: verification and privacy.
const TONES = {
  plain: "",
  lavender: "bg-lavender/70",
} as const;

export function Section({
  id,
  title,
  description,
  children,
  className,
  tone = "plain",
  align = "center",
  action,
}: {
  id?: string;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  className?: string;
  tone?: keyof typeof TONES;
  align?: "center" | "left";
  /** A link or button shown beside a left-aligned heading (e.g. "Browse all"). */
  action?: ReactNode;
}) {
  return (
    <section id={id} className={cn("scroll-mt-16 py-16 sm:py-20", TONES[tone], className)}>
      <Container>
        <div
          className={cn(
            "flex flex-col gap-5",
            align === "center" ? "items-center text-center" : "sm:flex-row sm:items-end sm:justify-between",
          )}
        >
          <div className={cn("max-w-2xl space-y-3", align === "center" && "mx-auto")}>
            <h2 className="text-3xl font-bold tracking-tight text-balance sm:text-4xl">{title}</h2>
            {description ? (
              <p
                className={cn(
                  "text-base text-pretty sm:text-lg",
                  // On a tint, secondary text takes the foreground's hue rather than gray.
                  tone === "lavender" ? "text-foreground/80" : "text-muted-foreground",
                )}
              >
                {description}
              </p>
            ) : null}
          </div>
          {action ? <div className="shrink-0">{action}</div> : null}
        </div>
        <div className="mt-10 sm:mt-12">{children}</div>
      </Container>
    </section>
  );
}

/** Marks illustrations built from sample data, so nobody mistakes them for real people or numbers. */
export function ExampleLabel({ className, children = "Example · sample data" }: { className?: string; children?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border border-dashed border-input/60 bg-card px-2.5 py-0.5 text-xs font-medium text-muted-foreground",
        className,
      )}
    >
      {children}
    </span>
  );
}

/** The sign-in panel's label. It keeps its wording until that panel is reworked (redesign Phase 5). */
export function IllustrativeLabel({ className }: { className?: string }) {
  return <ExampleLabel className={className}>Illustrative preview · sample data</ExampleLabel>;
}
