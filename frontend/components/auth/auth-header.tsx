import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

/** Heading block shared by the (auth) pages. */
export function AuthHeader({
  title,
  description,
  icon: Icon,
}: {
  title: string;
  description?: ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <div className="mb-8 space-y-2">
      {Icon ? (
        <span className="mb-4 flex size-11 items-center justify-center rounded-xl bg-brand-soft text-primary-ink">
          <Icon className="size-5" aria-hidden="true" />
        </span>
      ) : null}
      <h1 className="text-2xl font-semibold tracking-tight text-balance sm:text-3xl">{title}</h1>
      {description ? <p className="text-muted-foreground text-pretty">{description}</p> : null}
    </div>
  );
}
