import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { UserMenu } from "@/components/layout/user-menu";
import { TooltipProvider } from "@/components/ui/tooltip";
import { UniversitySearch } from "@/components/universities/university-search";
import { api } from "@/lib/api/client";
import type { Me, UniversityCard as UniversityCardData } from "@/lib/api/types";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  push.mockReset();
  vi.restoreAllMocks();
});

const wrap = (node: ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );

function ok<T>(data: T, status = 200) {
  return Promise.resolve({ data, response: new Response(null, { status }) }) as never;
}

const university = (id: string, name: string, city: string): UniversityCardData =>
  ({ id, slug: id, name, city, state: "TX", country: "US" }) as UniversityCardData;

/** Typing into the search box. */
function type(text: string) {
  const box = screen.getByRole("combobox", { name: "Search universities" });
  fireEvent.focus(box);
  fireEvent.change(box, { target: { value: text } });
  return box;
}

describe("university search", () => {
  it("keeps what was typed when Enter is pressed straight away, before suggestions catch up", () => {
    const get = vi.spyOn(api, "GET").mockImplementation(() => ok({ items: [], total: 0 }));
    wrap(<UniversitySearch />);
    const box = type("Houston");
    fireEvent.keyDown(box, { key: "Enter" });
    expect(push).toHaveBeenCalledWith("/universities?q=Houston");
    expect(get).not.toHaveBeenCalled(); // the debounce hadn't fired: the query came from the input itself
  });

  it("announces how many universities match, and the list holds only options", async () => {
    vi.spyOn(api, "GET").mockImplementation(() =>
      ok({ items: [university("ut-dallas", "The University of Texas at Dallas", "Richardson"), university("smu", "Southern Methodist University", "Dallas")], total: 2 }),
    );
    wrap(<UniversitySearch />);
    const box = type("dallas");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("2 universities found."));
    expect(box).toHaveAttribute("aria-expanded", "true");
    const listbox = screen.getByRole("listbox", { name: "Universities" });
    expect(box).toHaveAttribute("aria-controls", listbox.id);
    expect([...listbox.children].every((child) => child.getAttribute("role") === "option")).toBe(true);
    expect(within(listbox).getAllByRole("option")).toHaveLength(2);
    // Options aren't wrappers around links: nothing interactive is nested inside them.
    expect(listbox.querySelectorAll("a, button, input, [tabindex]")).toHaveLength(0);
    fireEvent.click(within(listbox).getByRole("option", { name: /Southern Methodist University/ }));
    expect(push).toHaveBeenCalledWith("/universities/smu");
  });

  it("says plainly when nothing matches", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok({ items: [], total: 0 }));
    wrap(<UniversitySearch />);
    const box = type("zzzz");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("No universities match “zzzz”."));
    expect(box).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("reports an API failure as unavailable, never as no match", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok({ detail: "Service unavailable" }, 503));
    wrap(<UniversitySearch />);
    type("dallas");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Search isn't available right now."), { timeout: 4000 });
    expect(screen.queryByText(/No universities match/)).not.toBeInTheDocument();
  });

  it("reports a network failure as unavailable too", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => Promise.reject(new TypeError("Failed to fetch")) as never);
    wrap(<UniversitySearch />);
    type("dallas");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Search isn't available right now."), { timeout: 4000 });
    expect(screen.queryByText(/No universities match/)).not.toBeInTheDocument();
  });

  it("stays quiet while the query is still being typed", () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok({ items: [], total: 0 }));
    wrap(<UniversitySearch />);
    type("da");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });
});

describe("account menu", () => {
  it("is named by its own text, so the visible initials aren't contradicted by a hidden label", () => {
    const me = { id: "u1", display_name: "Jordan Tester", email: "jordan@example.com", role: "user", status: "active" } as Me;
    wrap(<UserMenu me={me} />);
    const button = screen.getByRole("button", { name: "Account menu" });
    expect(button).not.toHaveAttribute("aria-label");
    // The initials are decorative: hidden from assistive technology, so the name is just "Account menu".
    expect(within(button).getByText("JT").closest('[aria-hidden="true"]')).not.toBeNull();
  });
});
