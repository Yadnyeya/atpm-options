import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import MarketInputs from "../MarketInputs";
import { useOptionsStore } from "../../../stores/optionsStore";
import { metaFixture } from "../../../test/fixtures";

const paths = () =>
  new Set([...document.querySelectorAll("[data-setting]")].map((e) => e.getAttribute("data-setting")));

describe("MarketInputs", () => {
  beforeEach(() => useOptionsStore.getState().initFromMeta(metaFixture));

  it("closed by default, opens on click, holds the top-bar paths", () => {
    render(<MarketInputs />);
    const button = screen.getByRole("button", { name: /market inputs/i });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("market-inputs")).not.toBeInTheDocument();
    expect(paths().size).toBe(0);

    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("market-inputs")).toBeInTheDocument();
    // vol source defaults to VXN, so window, lambda and manual vol are not shown.
    expect([...paths()].sort()).toEqual(
      ["bar_size", "market.q", "market.rate_mode", "pricing.tree_steps", "vol.shift_pts", "vol.source"],
    );

    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("market-inputs")).not.toBeInTheDocument();
  });

  it("valuation date sits first in the panel and writes book.as_of", () => {
    render(<MarketInputs />);
    fireEvent.click(screen.getByRole("button", { name: /market inputs/i }));
    const panel = screen.getByTestId("market-inputs");
    const input = screen.getByLabelText("as of") as HTMLInputElement;
    expect(panel.querySelector("input, select, button")).toBe(input);
    expect(screen.getAllByText("Valuation date").length).toBeGreaterThan(0);
    expect(
      screen.getByText("Blank = latest day. A past date prices every page as of that day; the chain then shows model prices only."),
    ).toBeInTheDocument();
    expect(input.type).toBe("date");
    expect(input.min).toBe(metaFixture.first_date);
    expect(input.max).toBe(metaFixture.last_date);

    fireEvent.change(input, { target: { value: "2024-03-15" } });
    expect(useOptionsStore.getState().book.as_of).toBe("2024-03-15");
    fireEvent.change(input, { target: { value: "" } });
    expect(useOptionsStore.getState().book.as_of).toBeNull();
  });
});
