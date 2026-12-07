import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { SearchCombobox } from "@/components/shared/search-combobox";

// Radix Popover and cmdk use pointer capture, scrollIntoView and ResizeObserver, which jsdom
// doesn't implement.
beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

type Item = { id: string; name: string };
const UNIVERSITIES: Item[] = [
  { id: "u1", name: "Rice University" },
  { id: "u2", name: "The University of Texas at Dallas" },
];
const MAJORS: Item[] = [
  { id: "m1", name: "Accounting" },
  { id: "m2", name: "Computer Science" },
];

function search(items: Item[], spy: (q: string) => void) {
  return async (q: string) => {
    spy(q);
    return items.filter((item) => item.name.toLowerCase().includes(q.toLowerCase()));
  };
}

function Picker({ name, items, spy }: { name: string; items: Item[]; spy: (q: string) => void }) {
  const [value, setValue] = useState<Item | null>(null);
  return (
    <div>
      <label htmlFor={name}>{name}</label>
      <SearchCombobox<Item>
        id={name}
        value={value}
        onChange={setValue}
        queryKey={(q) => [name, q]}
        fetchItems={search(items, spy)}
        getId={(item) => item.id}
        getLabel={(item) => item.name}
        placeholder={`Choose ${name}`}
        searchPlaceholder={`Search ${name}`}
      />
    </div>
  );
}

function setup() {
  const universitySearches = vi.fn();
  const majorSearches = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <Picker name="university" items={UNIVERSITIES} spy={universitySearches} />
      <Picker name="major" items={MAJORS} spy={majorSearches} />
      <button type="button">Elsewhere</button>
    </QueryClientProvider>,
  );
  const university = screen.getByRole("combobox", { name: "university" });
  const major = screen.getByRole("combobox", { name: "major" });
  return { user: userEvent.setup(), university, major, universitySearches, majorSearches };
}

/** Let pending timers (Radix's focus return after a popover closes) run. */
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 20)));

describe("SearchCombobox while a search is loading", () => {
  it("keeps showing the current results, so an option clicked as the next search starts is still chosen", async () => {
    let release: () => void = () => {};
    const spy = vi.fn();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    function Slow() {
      const [value, setValue] = useState<Item | null>(null);
      return (
        <div>
          <label htmlFor="major">major</label>
          <SearchCombobox<Item>
            id="major"
            value={value}
            onChange={setValue}
            queryKey={(q) => ["slow", q]}
            fetchItems={async (q) => {
              spy(q);
              if (q) await new Promise<void>((resolve) => (release = resolve)); // the search is slow
              return MAJORS.filter((m) => m.name.toLowerCase().includes(q.toLowerCase()));
            }}
            getId={(item) => item.id}
            getLabel={(item) => item.name}
            searchPlaceholder="Search major"
          />
        </div>
      );
    }
    render(
      <QueryClientProvider client={client}>
        <Slow />
      </QueryClientProvider>,
    );
    const major = screen.getByRole("combobox", { name: "major" });
    fireEvent.click(major);
    expect(await screen.findByRole("option", { name: "Computer Science" })).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("Search major"), { target: { value: "comp" } });
    await waitFor(() => expect(spy).toHaveBeenCalledWith("comp")); // the next search has started
    // The option the person is about to click is still there (no spinner swapped in), and works.
    fireEvent.click(screen.getByRole("option", { name: "Computer Science" }));
    expect(major).toHaveTextContent("Computer Science");
    release();
  });
});

describe("SearchCombobox focus after closing", () => {
  it("a picker opened while another is still closing stays open, searches and selects", async () => {
    const { university, major, majorSearches } = setup();
    fireEvent.click(university);
    fireEvent.click(await screen.findByRole("option", { name: "The University of Texas at Dallas" }));
    // At once, before the closed picker's deferred focus return has run.
    fireEvent.click(major);
    await settle();
    expect(major).toHaveAttribute("aria-expanded", "true");
    const input = screen.getByPlaceholderText("Search major");
    expect(input).toHaveFocus();
    fireEvent.change(input, { target: { value: "computer" } });
    await waitFor(() => expect(majorSearches).toHaveBeenCalledWith("computer"));
    fireEvent.click(await screen.findByRole("option", { name: "Computer Science" }));
    expect(major).toHaveTextContent("Computer Science");
    expect(university).toHaveTextContent("The University of Texas at Dallas");
  });

  it("moving straight from one open picker to another leaves the second open", async () => {
    const { user, university, major } = setup();
    await user.click(university);
    expect(await screen.findByPlaceholderText("Search university")).toHaveFocus();
    await user.click(major);
    await settle();
    expect(university).toHaveAttribute("aria-expanded", "false");
    expect(major).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByPlaceholderText("Search major")).toHaveFocus();
  });

  it("Escape closes the picker and returns focus to its button", async () => {
    const { user, university } = setup();
    await user.click(university);
    expect(await screen.findByPlaceholderText("Search university")).toHaveFocus();
    await user.keyboard("{Escape}");
    await settle();
    expect(university).toHaveAttribute("aria-expanded", "false");
    expect(university).toHaveFocus();
  });

  it("can be used with the keyboard alone, and focus returns to the button after choosing", async () => {
    const { user, major, majorSearches } = setup();
    major.focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByPlaceholderText("Search major")).toHaveFocus();
    await user.keyboard("computer");
    await waitFor(() => expect(majorSearches).toHaveBeenCalledWith("computer"));
    await waitFor(() => expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Computer Science"]));
    await user.keyboard("{ArrowDown}");
    await user.keyboard("{Enter}");
    await settle();
    expect(major).toHaveTextContent("Computer Science");
    expect(major).toHaveAttribute("aria-expanded", "false");
    expect(major).toHaveFocus();
  });

  it("clicking outside closes the picker without pulling focus back", async () => {
    const { user, university } = setup();
    await user.click(university);
    expect(await screen.findByPlaceholderText("Search university")).toBeInTheDocument();
    const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
    await user.click(elsewhere);
    await settle();
    expect(university).toHaveAttribute("aria-expanded", "false");
    expect(elsewhere).toHaveFocus();
  });
});
