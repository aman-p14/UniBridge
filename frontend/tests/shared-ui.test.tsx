import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ChoiceCards } from "@/components/shared/choice-cards";
import { UserAvatar } from "@/components/shared/user-avatar";

describe("UserAvatar", () => {
  it("scales the initials with the avatar instead of keeping the fallback's 14px", () => {
    render(
      <>
        <UserAvatar name="Maya Rao" size="xl" />
        <UserAvatar name="Sam Lee" size="sm" />
      </>,
    );
    expect(screen.getByText("MR")).toHaveClass("text-2xl");
    expect(screen.getByText("MR")).not.toHaveClass("text-sm");
    expect(screen.getByText("SL")).toHaveClass("text-xs");
  });
});

describe("ChoiceCards", () => {
  const choices = [
    { value: "explore", label: "Explore universities" },
    { value: "help", label: "Help others" },
  ];

  it("draws a checkbox square when several can be picked, and a circle when only one can", () => {
    const indicator = (name: string) => screen.getByRole("button", { name }).querySelector("[aria-hidden='true']");
    const { rerender } = render(<ChoiceCards label="Goals" choices={choices} value={["explore"]} onChange={() => {}} />);
    expect(indicator("Explore universities")).toHaveClass("rounded-[4px]", "border-primary", "bg-primary"); // picked
    expect(indicator("Explore universities")).not.toHaveClass("rounded-full");
    expect(indicator("Help others")).toHaveClass("rounded-[4px]", "border-input"); // unpicked: the form-control border

    rerender(<ChoiceCards label="Goals" choices={choices} value={["explore"]} onChange={() => {}} multiple={false} />);
    expect(indicator("Explore universities")).toHaveClass("rounded-full");
    expect(indicator("Help others")).toHaveClass("rounded-full", "border-input");
  });
});
