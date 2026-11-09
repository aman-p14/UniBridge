"use client";

import { SlidersHorizontal } from "lucide-react";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

/** Filters sit inline from this width; below it they move into a sheet so results come first. */
const INLINE_FROM = "(min-width: 1024px)";

/**
 * Open state for a filter sheet. The page renders its filter fields in one place at a time: inline
 * (hidden below 1024px) while the sheet is closed, or in the open sheet. Ids and label associations
 * therefore stay unique. The sheet closes itself if the window grows past the breakpoint.
 */
export function useFilterSheet() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const query = window.matchMedia(INLINE_FROM);
    const closeIfWide = () => {
      if (query.matches) setOpen(false);
    };
    closeIfWide();
    query.addEventListener("change", closeIfWide);
    return () => query.removeEventListener("change", closeIfWide);
  }, [open]);
  return { open, setOpen };
}

/**
 * Below 1024px the fields live in the sheet, so this says in words what the results are narrowed to.
 * (From 1024px the inline fields show it themselves.)
 */
export function ActiveFiltersSummary({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <p className="mt-3 text-sm text-pretty lg:hidden">
      <span className="text-muted-foreground">Filtered by: </span>
      {items.join(", ")}
    </p>
  );
}

/** "Filters" button for phones and tablets, with the number of filters in use. */
export function FilterSheetTrigger({
  activeCount,
  onOpen,
  className,
}: {
  activeCount: number;
  onOpen: () => void;
  className?: string;
}) {
  return (
    <Button type="button" variant="outline" size="lg" aria-haspopup="dialog" className={cn("lg:hidden", className)} onClick={onOpen}>
      <SlidersHorizontal aria-hidden="true" />
      Filters
      {activeCount > 0 ? (
        <>
          <span className="rounded-full bg-primary px-1.5 text-xs leading-5 font-semibold text-primary-foreground tabular-nums" aria-hidden="true">
            {activeCount}
          </span>
          <span className="sr-only">, {activeCount} in use</span>
        </>
      ) : null}
    </Button>
  );
}

/**
 * Bottom sheet holding the filter fields below 1024px. Fields apply as they change (like the inline
 * ones); "Show results" commits typed text and closes, "Clear filters" resets everything.
 */
export function FilterSheet({
  open,
  onOpenChange,
  activeCount,
  onClear,
  onApply,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  activeCount: number;
  onClear: () => void;
  onApply?: () => void;
  children: ReactNode;
}) {
  function submit(event: FormEvent) {
    event.preventDefault();
    onApply?.();
    onOpenChange(false);
  }
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="bottom"
        className="max-h-[88dvh] gap-0 rounded-t-2xl p-0"
        // Focus the panel, not its first field: a text field would open the phone keyboard over it.
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          (event.currentTarget as HTMLElement | null)?.focus();
        }}
      >
        <SheetHeader className="border-b px-4 pt-4 pb-3">
          <SheetTitle>Filters</SheetTitle>
          <SheetDescription>Changes apply as you make them.</SheetDescription>
        </SheetHeader>
        <form onSubmit={submit} noValidate className="flex min-h-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4">{children}</div>
          <SheetFooter className="flex-row gap-2 border-t px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            <Button
              type="button"
              variant="outline"
              size="lg"
              className="flex-1"
              disabled={activeCount === 0}
              onClick={() => {
                onClear();
                onOpenChange(false);
              }}
            >
              Clear filters
            </Button>
            <Button type="submit" size="lg" className="flex-1">
              Show results
            </Button>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  );
}
