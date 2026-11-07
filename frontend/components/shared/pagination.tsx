"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";

/** Offset pagination controls for `Page<T>` responses ({items, total, limit, offset}). */
export function Pagination({
  total,
  limit,
  offset,
  onChange,
  maxOffset,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
  maxOffset?: number;
}) {
  if (total <= limit) return null;
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.max(1, Math.ceil(total / limit));
  const lastReachable = maxOffset !== undefined ? Math.floor(maxOffset / limit) + 1 : pages;
  const nextDisabled = page >= Math.min(pages, lastReachable);
  return (
    <nav className="flex items-center justify-between gap-3 pt-4" aria-label="Pagination">
      <p className="text-sm text-muted-foreground">
        Page {page} of {pages}
      </p>
      <div className="flex gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={page <= 1}
          onClick={() => onChange(Math.max(0, offset - limit))}
        >
          <ChevronLeft className="size-4" /> Previous
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={nextDisabled}
          onClick={() => onChange(offset + limit)}
        >
          Next <ChevronRight className="size-4" />
        </Button>
      </div>
    </nav>
  );
}
