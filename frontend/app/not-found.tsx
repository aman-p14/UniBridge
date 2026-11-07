import { Compass } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/layout/logo";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-6 px-4 text-center">
      <Logo />
      <div className="space-y-2">
        <span className="mx-auto flex size-12 items-center justify-center rounded-lg bg-brand-soft text-primary-ink">
          <Compass className="size-6" aria-hidden="true" />
        </span>
        <h1 className="text-2xl font-semibold">We couldn’t find that page</h1>
        <p className="max-w-sm text-muted-foreground">
          It may have moved, been removed, or isn’t available to you.
        </p>
      </div>
      <div className="flex gap-2">
        <Button asChild>
          <Link href="/">Go home</Link>
        </Button>
        <Button variant="outline" asChild>
          <Link href="/universities">Explore universities</Link>
        </Button>
      </div>
    </div>
  );
}
