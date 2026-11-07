import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Button } from "@/components/ui/button";

describe("test setup", () => {
  it("renders a shadcn button with the automatic JSX runtime", () => {
    render(<Button>Find your university</Button>);
    expect(screen.getByRole("button", { name: "Find your university" })).toBeInTheDocument();
  });
});
