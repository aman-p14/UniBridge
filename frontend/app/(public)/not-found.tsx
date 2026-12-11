import type { Metadata } from "next";

import { NotFoundContent } from "@/components/layout/not-found-content";

export const metadata: Metadata = { title: "Page not found" };

// `notFound()` in a public page (an unknown university): rendered inside the public layout, which
// already provides the header, footer and the page's single <main>.
export default function PublicNotFound() {
  return (
    <div className="flex min-h-[60dvh] flex-col items-center justify-center gap-6 px-4 py-12 text-center">
      <NotFoundContent />
    </div>
  );
}
