"use client";

import type { MouseEvent } from "react";

/**
 * "Skip to content". Next keeps recently visited pages mounted but hidden, so after client-side
 * navigation several `<main id="main">` elements can exist; jump to the visible one. Without
 * JavaScript (first load, one page in the document) the plain `#main` link works.
 */
export function SkipLink() {
  function onClick(event: MouseEvent<HTMLAnchorElement>) {
    const main = Array.from(document.querySelectorAll<HTMLElement>("main")).find(
      (element) => element.getClientRects().length > 0,
    );
    if (!main) return;
    event.preventDefault();
    if (!main.hasAttribute("tabindex")) main.setAttribute("tabindex", "-1");
    main.focus();
    main.scrollIntoView();
  }
  return (
    <a
      href="#main"
      onClick={onClick}
      className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[100] focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-primary-foreground"
    >
      Skip to content
    </a>
  );
}
