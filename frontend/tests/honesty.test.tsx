import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { VerificationBadge } from "@/components/shared/badges";
import { StudentCard } from "@/components/students/student-card";
import { TooltipProvider } from "@/components/ui/tooltip";
import type { StudentCard as StudentCardData } from "@/lib/api/types";

// Cards include connection controls (TanStack Query mutations), so they need a query client.
const wrap = (node: ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );

const affiliation = {
  university_id: "u1",
  university_name: "The University of Texas at Dallas",
  university_short_name: "UT Dallas",
  university_slug: "ut-dallas",
  relationship: "enrolled" as const,
  major_name: "Computer Science",
  graduation_year: null,
  is_transfer: false,
  verified: true,
  verification_current: true,
  verified_domain: "utdallas.edu",
  verified_at: "2026-03-14T12:00:00Z",
};

function card(overrides: Partial<StudentCardData> = {}): StudentCardData {
  return {
    user: { id: "user-1", display_name: "Maya", headline: "CS junior", is_demo: false, masked: false, affiliation },
    affiliation,
    match_score: 60,
    match_explanation: "Recommended because you both study Computer Science.",
    can_request: true,
    can_ask_question: true,
    connection_status: "none",
    ...overrides,
  };
}

describe("verification wording (frontend conventions §5)", () => {
  it("states exactly what was verified and when", () => {
    wrap(<VerificationBadge affiliation={affiliation} />);
    expect(screen.getByText("Verified utdallas.edu email · Mar 2026")).toBeInTheDocument();
    expect(screen.queryByText(/verified student/i)).not.toBeInTheDocument();
  });

  it("labels unverified relationships as self-reported", () => {
    wrap(<VerificationBadge affiliation={{ ...affiliation, verified: false, verified_domain: null }} />);
    expect(screen.getByText("Self-reported · Current student")).toBeInTheDocument();
  });
});

describe("StudentCard", () => {
  it("calls the score a relevance score, never compatibility", () => {
    wrap(<StudentCard card={card()} />);
    expect(screen.getByText("Relevance 60")).toBeInTheDocument();
    expect(screen.queryByText(/compatib|%/i)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /View profile/ })).toHaveAttribute("href", "/students/user-1");
  });

  it("renders masked members anonymously with no profile link", () => {
    wrap(<StudentCard card={card({ user: { id: "user-2", display_name: "Hidden", is_demo: false, masked: true } })} />);
    expect(screen.getByText("UniBridge member")).toBeInTheDocument();
    expect(screen.queryByText("Hidden")).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("labels demo accounts", () => {
    wrap(<StudentCard card={card({ user: { ...card().user, is_demo: true } })} />);
    expect(screen.getByText("Demo account")).toBeInTheDocument();
  });
});
