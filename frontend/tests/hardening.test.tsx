import { render, screen } from "@testing-library/react";
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

import GlobalError from "@/app/error";
import { Button } from "@/components/ui/button";
import PublicNotFound from "@/app/(public)/not-found";
import NotFound from "@/app/not-found";

// Production hardening, stage 1. Batch 1: focus visibility and landmarks.

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

const ROOT = path.resolve(__dirname, "..");

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) return sourceFiles(full);
    return /\.(tsx?|css)$/.test(name) ? [full] : [];
  });
}

describe("focus indicators", () => {
  it("never draw focus at reduced opacity (it fails 3:1 in both themes), anywhere in the app", () => {
    // `ring-ring/50` measured 2.05–2.08:1 (light) and 2.76–2.9:1 (dark). Focus uses the full-strength `focus` colour instead.
    const offenders = [...sourceFiles(path.join(ROOT, "components")), ...sourceFiles(path.join(ROOT, "app"))].filter((file) =>
      /\b(ring|outline)-ring\/\d+/.test(readFileSync(file, "utf8")),
    );
    expect(offenders.map((file) => path.relative(ROOT, file))).toEqual([]);
  });

  it("have a solid 2px fallback and scroll clear of the sticky header and the phone tab bar", () => {
    const css = readFileSync(path.join(ROOT, "app", "globals.css"), "utf8");
    expect(css).toMatch(/--color-focus:\s*var\(--ring\)/);
    expect(css).toMatch(/:focus-visible\s*{\s*outline:\s*2px solid var\(--color-focus\)/);
    expect(css).toMatch(/scroll-padding-top:\s*5rem/);
    expect(css).toMatch(/scroll-padding-bottom:\s*calc\(4\.5rem/);
  });
});

describe("buttons", () => {
  it("separate their focus ring from the fill with a background-coloured gap", () => {
    render(<Button>Sign in</Button>);
    const button = screen.getByRole("button", { name: "Sign in" });
    for (const name of ["focus-visible:ring-2", "focus-visible:ring-focus", "focus-visible:ring-offset-2", "focus-visible:ring-offset-background"]) {
      expect(button).toHaveClass(name);
    }
  });
});

describe("solid controls", () => {
  it("switch, checkbox and radio keep a gap between their fill and the focus ring", () => {
    for (const file of ["switch", "checkbox", "radio-group"]) {
      const source = readFileSync(path.join(ROOT, "components", "ui", `${file}.tsx`), "utf8");
      expect(source, file).toContain("focus-visible:ring-offset-2 focus-visible:ring-offset-background");
    }
  });
});

describe("landmarks on pages outside the layouts", () => {
  it("the not-found page has exactly one main landmark, the skip link's target", () => {
    render(<NotFound />);
    expect(screen.getAllByRole("main")).toHaveLength(1);
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
    expect(screen.getByRole("heading", { level: 1, name: "We couldn’t find that page" })).toBeInTheDocument();
  });

  it("the not-found page inside the public layout adds no second main landmark", () => {
    render(<PublicNotFound />);
    expect(screen.queryByRole("main")).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "We couldn’t find that page" })).toBeInTheDocument();
  });

  it("the error page has exactly one main landmark", () => {
    render(<GlobalError error={new Error("boom")} reset={() => {}} />);
    expect(screen.getAllByRole("main")).toHaveLength(1);
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
