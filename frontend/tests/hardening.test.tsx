import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { act } from "react";
import { hydrateRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import GlobalError from "@/app/error";
import { Journey } from "@/components/marketing/journey";
import { VerificationBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { TooltipProvider } from "@/components/ui/tooltip";
import { formatMonthYear } from "@/lib/format";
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

// Batch 2: server-rendered dates must not depend on the machine's time zone. With the server in UTC
// and a visitor in Texas, "Mar 2026" vs "Feb 2026" failed hydration (reproduced before the fix).
describe("dates that are server-rendered", () => {
  const ORIGINAL_TZ = process.env.TZ;
  afterEach(() => {
    process.env.TZ = ORIGINAL_TZ;
  });
  // 02:00 UTC on 1 March is 20:00 on 28 February in Chicago.
  const nearMonthEnd = {
    university_name: "The University of Texas at Dallas",
    university_short_name: "UT Dallas",
    relationship: "enrolled",
    verified: true,
    verification_current: true,
    verified_domain: "utdallas.edu",
    verified_at: "2026-03-01T02:00:00Z",
  };
  const Badge = () => (
    <TooltipProvider>
      <VerificationBadge affiliation={nearMonthEnd} />
    </TooltipProvider>
  );

  it("verification month reads the same in every time zone", () => {
    const months = ["UTC", "America/Chicago", "Pacific/Kiritimati", "Pacific/Honolulu"].map((tz) => {
      process.env.TZ = tz;
      return formatMonthYear(nearMonthEnd.verified_at);
    });
    expect(new Set(months)).toEqual(new Set(["Mar 2026"]));
  });

  it("a badge rendered by a UTC server hydrates cleanly for a visitor in Chicago", async () => {
    process.env.TZ = "UTC";
    const html = renderToString(<Badge />);
    process.env.TZ = "America/Chicago";
    const container = document.createElement("div");
    container.innerHTML = html;
    document.body.appendChild(container);
    const errors: string[] = [];
    await act(async () => {
      hydrateRoot(container, <Badge />, { onRecoverableError: (error) => errors.push(String((error as Error).message ?? error)) });
    });
    expect(errors).toEqual([]);
    expect(container).toHaveTextContent("Verified utdallas.edu email · Mar 2026");
    container.remove();
  });

  it("the How it works example shows the same times whatever the server's time zone", () => {
    const texts = ["UTC", "America/Chicago", "Asia/Tokyo"].map((tz) => {
      process.env.TZ = tz;
      const { container, unmount } = render(
        <QueryClientProvider client={new QueryClient()}>
          <Journey />
        </QueryClientProvider>,
      );
      const text = container.textContent ?? "";
      unmount();
      return text;
    });
    expect(texts[0]).toContain("2:12 PM");
    expect(texts[0]).toContain("2:20 PM");
    expect(texts[1]).toBe(texts[0]);
    expect(texts[2]).toBe(texts[0]);
  });
});
