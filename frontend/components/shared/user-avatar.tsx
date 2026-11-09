import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { initials } from "@/lib/format";
import { cn } from "@/lib/utils";

// Token-based palette (no raw colors): background/foreground pairs that work in both themes. No green
// or amber: those mean "verified" and "demo/unverified" elsewhere, and a person's color must not say either.
const PALETTE = ["bg-lavender text-primary-ink", "bg-sky text-primary-ink", "bg-coral-soft text-coral-ink"];

function hash(value: string): number {
  let result = 0;
  for (let i = 0; i < value.length; i += 1) result = (result * 31 + value.charCodeAt(i)) >>> 0;
  return result;
}

const SIZES = {
  xs: "size-6",
  sm: "size-8",
  md: "size-10",
  lg: "size-14",
  xl: "size-20",
} as const;

// Initials scale with the avatar. They're set on the fallback itself: its own default size
// (14px) would otherwise win over one inherited from the avatar, leaving large avatars nearly empty.
const INITIALS = {
  xs: "text-[0.6rem]",
  sm: "text-xs",
  md: "text-sm",
  lg: "text-lg",
  xl: "text-2xl",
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
      <AvatarFallback className={cn("font-heading font-semibold", INITIALS[size], color)}>
        {initials(name)}
      </AvatarFallback>
    </Avatar>
  );
}
