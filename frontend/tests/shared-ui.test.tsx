import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CategoryBadge } from "@/components/questions/category-badge";
import { ChoiceCards } from "@/components/shared/choice-cards";
import { UserAvatar } from "@/components/shared/user-avatar";
import { QUESTION_CATEGORY_LABELS } from "@/lib/labels";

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

  it("never colors a person green or amber (those mean verified and demo data)", () => {
    const names = Array.from({ length: 40 }, (_, i) => `Member ${i} ${String.fromCharCode(65 + (i % 26))}x`);
    const { container } = render(
      <>
        {names.map((name, i) => (
          <UserAvatar key={name} name={name} seed={`seed-${i}`} />
        ))}
      </>,
    );
    const fallbacks = Array.from(container.querySelectorAll('[data-slot="avatar-fallback"]'));
    expect(fallbacks).toHaveLength(40);
    for (const el of fallbacks) expect(el.className).not.toMatch(/success|warning/);
  });
});

describe("CategoryBadge", () => {
  it("gives every topic the same neutral label; the icon and text tell them apart", () => {
    const { container } = render(
      <>
        {Object.keys(QUESTION_CATEGORY_LABELS).map((category) => (
          <CategoryBadge key={category} category={category} />
        ))}
      </>,
    );
    const variants = new Set(Array.from(container.querySelectorAll('[data-slot="badge"]')).map((el) => el.getAttribute("data-variant")));
    expect(variants).toEqual(new Set(["muted"]));
    expect(screen.getByText("Housing")).toBeInTheDocument();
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
