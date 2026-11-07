import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { initials } from "@/lib/format";
import { cn } from "@/lib/utils";

// Token-based palette (no raw colors): background/foreground pairs that work in both themes.
const PALETTE = [
  "bg-lavender text-primary-ink",
  "bg-sky text-primary-ink",
  "bg-coral-soft text-coral-ink",
  "bg-success/15 text-success",
  "bg-warning/25 text-warning-foreground dark:text-warning",
];

function hash(value: string): number {
  let result = 0;
  for (let i = 0; i < value.length; i += 1) result = (result * 31 + value.charCodeAt(i)) >>> 0;
  return result;
}

const SIZES = {
  xs: "size-6 text-[0.6rem]",
  sm: "size-8 text-xs",
  md: "size-10 text-sm",
  lg: "size-14 text-lg",
  xl: "size-20 text-2xl",
} as const;

/** Initials avatar (no uploads in the MVP). Color is stable per member. */
export function UserAvatar({
  name,
  seed,
  size = "md",
  className,
}: {
  name: string;
  seed?: string | null;
  size?: keyof typeof SIZES;
  className?: string;
}) {
  const color = PALETTE[hash(seed ?? name) % PALETTE.length];
  return (
    <Avatar className={cn(SIZES[size], "shrink-0", className)}>
      <AvatarFallback className={cn("font-heading font-semibold", color)}>
        {initials(name)}
      </AvatarFallback>
    </Avatar>
  );
}
