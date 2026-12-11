import type { Metadata } from "next";

import { Logo } from "@/components/layout/logo";
import { NotFoundContent } from "@/components/layout/not-found-content";

export const metadata: Metadata = { title: "Page not found" };

// Unmatched URLs render here, outside every layout, so this page provides the landmark the skip
// link targets (#main). `notFound()` inside the public pages uses `(public)/not-found.tsx` instead,
// which sits inside that layout's own <main>.
export default function NotFound() {
  return (
    <main id="main" className="flex min-h-dvh flex-col items-center justify-center gap-6 px-4 text-center">
      <Logo />
      <NotFoundContent />
    </main>
  );
}
