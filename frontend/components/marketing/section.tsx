import type { ReactNode } from "react";

import { Container } from "@/components/layout/container";
import { cn } from "@/lib/utils";

const TONES = {
  plain: "",
  white: "border-y bg-card",
  sky: "bg-sky/60",
  lavender: "bg-lavender/70",
} as const;

export function Section({
  id,
  eyebrow,
  title,
  description,
  children,
  className,
  tone = "plain",
  align = "center",
  action,
}: {
  id?: string;
  eyebrow?: string;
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
            {eyebrow ? <p className="text-sm font-semibold text-primary-ink">{eyebrow}</p> : null}
            <h2 className="text-3xl font-bold tracking-tight text-balance sm:text-4xl">{title}</h2>
            {description ? (
              <p className="text-base text-pretty text-muted-foreground sm:text-lg">{description}</p>
            ) : null}
          </div>
          {action ? <div className="shrink-0">{action}</div> : null}
        </div>
        <div className="mt-10 sm:mt-12">{children}</div>
      </Container>
    </section>
  );
}

/** Small label for marketing mock-ups so nobody mistakes them for real data. */
export function IllustrativeLabel({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border border-dashed border-input/60 bg-card px-2.5 py-0.5 text-xs font-medium text-muted-foreground",
        className,
      )}
    >
      Illustrative preview · sample data
    </span>
  );
}
