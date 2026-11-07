import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { PasswordInput } from "@/components/auth/password-input";
import { Label } from "@/components/ui/label";

describe("PasswordInput", () => {
  function setup() {
    const user = userEvent.setup();
    render(
      <>
        <Label htmlFor="pw">Password</Label>
        <PasswordInput id="pw" />
      </>,
    );
    return user;
  }

  it("shows and hides the password without becoming a second 'Password' label", async () => {
    const user = setup();
    const field = screen.getByLabelText("Password");
    expect(field).toHaveAttribute("type", "password");
    // Only the input is labelled "Password"; the toggle's name comes from its own text.
    expect(screen.getAllByLabelText(/password/i)).toEqual([field]);

    const toggle = screen.getByRole("button", { name: "Show password" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    await user.click(toggle);
    expect(field).toHaveAttribute("type", "text");
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    await user.click(toggle);
    expect(field).toHaveAttribute("type", "password");
  });

  it("warns when Caps Lock is on, and clears the warning on blur", async () => {
    const user = setup();
    await user.click(screen.getByLabelText("Password"));
    await user.keyboard("{CapsLock}a");
    expect(screen.getByRole("status")).toHaveTextContent("Caps Lock is on.");
    await user.tab();
    expect(screen.queryByRole("status")).toBeNull();
  });
});
