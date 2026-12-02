import { render, screen, act, fireEvent, within } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import BookPanel from "../BookPanel";
import { chainFixture, greeksFixture, greeksAmericanFixture, metaStraddleFixture } from "../../../test/fixtures";
import { fmtNum, fmtUsd } from "../../../utils/format";
import { useOptionsStore } from "../../../stores/optionsStore";

beforeEach(() => {
  useOptionsStore.getState().initFromMeta(metaStraddleFixture);
});

describe("BookPanel", () => {
  it("renders one row per leg", () => {
    render(<BookPanel />);
    expect(screen.getAllByTestId("leg-row")).toHaveLength(2);
  });

  it("adding a leg updates store", async () => {
    render(<BookPanel />);
    await userEvent.click(screen.getByLabelText("add leg"));
    const legs = useOptionsStore.getState().book.legs;
    expect(legs).toHaveLength(3);
    expect(legs[2].kind).toBe("call");
    expect(legs[2].qty).toBe(1);
  });

  it("new leg is european", async () => {
    render(<BookPanel />);
    await userEvent.click(screen.getByLabelText("add leg"));
    const legs = useOptionsStore.getState().book.legs;
    expect(legs[legs.length - 1].style).toBe("european");
  });

  it("add leg uses the atm price strike", async () => {
    render(<BookPanel />);
    await userEvent.click(screen.getByLabelText("add leg"));
    expect(useOptionsStore.getState().book.legs[2]).toEqual(
      { kind: "call", qty: 1, strike_mode: "abs", strike: metaStraddleFixture.atm_strike, tenor_days: 30, style: "european" },
    );
  });

  it("default book shows price strike mode", () => {
    render(<BookPanel />);
    expect(useOptionsStore.getState().book.legs.every((l) => l.strike_mode === "abs")).toBe(true);
  });

  it("book has one price strike column", () => {
    render(<BookPanel />);
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toContain("Strike");
    expect(heads).not.toContain("Strike mode");
    expect(heads).not.toContain("Strike $");
    expect(screen.queryByText("% of spot")).toBeNull();
    const strike = within(screen.getAllByTestId("leg-row")[0]).getAllByRole("spinbutton")[1] as HTMLInputElement;
    expect(strike.value).toBe(String(metaStraddleFixture.atm_strike));
  });

  it("deleting a leg updates store", async () => {
    render(<BookPanel />);
    await userEvent.click(screen.getAllByLabelText("delete leg")[0]);
    expect(useOptionsStore.getState().book.legs).toHaveLength(1);
  });

  it("preset select fills legs", async () => {
    render(<BookPanel />);
    await userEvent.click(screen.getByText("short straddle"));
    await userEvent.click(await screen.findByText("iron condor"));
    const legs = useOptionsStore.getState().book.legs;
    expect(legs).toHaveLength(4);
    expect(legs[0]).toMatchObject({ kind: "put", qty: -1, strike_mode: "abs", strike: 21535 });
  });

  it("qty zero not written", async () => {
    render(<BookPanel />);
    const qty = within(screen.getAllByTestId("leg-row")[0]).getAllByRole("spinbutton")[0];
    await userEvent.clear(qty);
    await userEvent.type(qty, "0");
    expect(useOptionsStore.getState().book.legs[0].qty).toBe(-1);
  });

  it("exercise date only on american legs", () => {
    const { unmount } = render(<BookPanel greeks={greeksAmericanFixture} />);
    expect(screen.getAllByTestId("exercise-on")).toHaveLength(1);
    unmount();

    render(<BookPanel greeks={greeksFixture} />);
    expect(screen.queryByTestId("exercise-on")).not.toBeInTheDocument();
  });

  it("setting an exercise date updates the leg", async () => {
    render(<BookPanel greeks={greeksAmericanFixture} />);
    const input = (
      screen.getByTestId("exercise-on") as HTMLElement
    ).querySelector("input") as HTMLInputElement;

    const setter = Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )?.set;
    setter?.call(input, "2020-07-15");
    input.dispatchEvent(new Event("input", { bubbles: true }));
    expect(useOptionsStore.getState().book.legs[0].exercise_on).toBe("2020-07-15");

    setter?.call(input, "");
    input.dispatchEvent(new Event("input", { bubbles: true }));
    expect(useOptionsStore.getState().book.legs[0].exercise_on).toBeNull();
  });

  it("shows net strip from greeks", () => {
    render(<BookPanel greeks={greeksFixture} />);
    expect(screen.getByText(fmtUsd(greeksFixture.net.theta_usd))).toBeInTheDocument();
  });

  it("shows resolved style for auto legs", () => {
    act(() => useOptionsStore.getState().setLegs(useOptionsStore.getState().book.legs.map((l) => ({ ...l, style: "auto" as const }))));
    render(<BookPanel greeks={greeksFixture} />);
    expect(screen.getAllByText("auto (european)")).toHaveLength(2);
  });

  it("shows model-price notice", () => {
    render(<BookPanel />);
    expect(
      screen.getByText("Value and Greeks use the model (Black-Scholes / binomial) at the chosen vol. The strategy's cost uses each leg's Price: ask to buy, bid to sell, else last trade, else model."),
    ).toBeInTheDocument();
  });

  it("no as-of input", () => {
    render(<BookPanel />);
    expect(screen.queryByLabelText("as of")).not.toBeInTheDocument();
    expect(screen.queryByText("blank = last day")).not.toBeInTheDocument();
  });

  it("shows preset note for matched preset", () => {
    useOptionsStore.getState().applyPreset("protective_put");
    render(<BookPanel />);
    expect(screen.getByTestId("preset-note")).toHaveTextContent("put-call parity");
  });

  it("hides preset note when no note for matched preset", () => {
    render(<BookPanel />);
    expect(screen.queryByTestId("preset-note")).not.toBeInTheDocument();
  });

  it("renders loading then data without hook errors", () => {
    act(() => {
      useOptionsStore.setState({ meta: null });
    });
    const { rerender } = render(<BookPanel />);
    expect(screen.queryByText("Book")).not.toBeInTheDocument();

    act(() => {
      useOptionsStore.getState().initFromMeta(metaStraddleFixture);
    });
    rerender(<BookPanel />);
    expect(screen.getAllByTestId("leg-row").length).toBeGreaterThan(0);
  });

  it("multiplier control writes market.multiplier", () => {
    render(<BookPanel />);
    const input = document.querySelector('[data-setting="market.multiplier"] input') as HTMLInputElement;
    fireEvent.change(input, { target: { value: "50" } });
    expect(useOptionsStore.getState().settings?.market.multiplier).toBe(50);
  });

  it("typing a strike replaces the stored value", async () => {
    render(<BookPanel />);
    const strike = within(screen.getAllByTestId("leg-row")[0]).getAllByRole("spinbutton")[1];
    await userEvent.clear(strike);
    await userEvent.type(strike, "95.5");
    expect(useOptionsStore.getState().book.legs[0].strike).toBe(95.5);
  });

  it("manual strike edit clears entry price", async () => {
    useOptionsStore.getState().setLegs(
      metaStraddleFixture.presets.short_straddle.map((l) => ({ ...l, entry_price: 12.4, entry_source: "bid" as const })),
    );
    render(<BookPanel />);
    const strike = within(screen.getAllByTestId("leg-row")[0]).getAllByRole("spinbutton")[1];
    await userEvent.clear(strike);
    await userEvent.type(strike, "22700");
    const legs = useOptionsStore.getState().book.legs;
    expect(legs[0].strike).toBe(22700);
    expect(legs[0].entry_price ?? null).toBeNull();
    expect(legs[0].entry_source ?? null).toBeNull();
    expect(legs[1].entry_price).toBe(12.4); // the other leg keeps its price
    expect(useOptionsStore.getState().book.preset).toBeNull();
    expect(screen.getByText("Custom")).toBeInTheDocument();
  });

  const pricedStraddle = () =>
    useOptionsStore.getState().setLegs(
      metaStraddleFixture.presets.short_straddle.map((l) => ({ ...l, entry_price: 12.4, entry_source: "bid" as const })),
    );
  const sideBox = (i: number) => screen.getByRole("combobox", { name: `side leg ${i + 1}` });
  const qtyBox = (i: number) => within(screen.getAllByTestId("leg-row")[i]).getAllByRole("spinbutton")[0] as HTMLInputElement;

  it("side column shows Buy for positive qty and Sell for negative", () => {
    useOptionsStore.getState().setLegs([
      { ...metaStraddleFixture.presets.short_straddle[0], qty: 2 },
      { ...metaStraddleFixture.presets.short_straddle[1], qty: -3 },
      { kind: "underlying", qty: 100, strike_mode: "abs", strike: 0, tenor_days: 30, style: "european" },
    ]);
    render(<BookPanel />);
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent).slice(0, 3)).toEqual(["Side", "Qty", "Kind"]);
    expect([0, 1, 2].map((i) => sideBox(i).textContent)).toEqual(["Buy", "Sell", "Buy"]);
  });

  it("choosing Sell flips qty sign and clears entry price", async () => {
    pricedStraddle();
    useOptionsStore.getState().setLegs([
      { ...useOptionsStore.getState().book.legs[0], qty: 2 },
      useOptionsStore.getState().book.legs[1],
    ]);
    render(<BookPanel />);
    await userEvent.click(sideBox(0));
    await userEvent.click(await screen.findByRole("option", { name: "Sell" }));
    const legs = useOptionsStore.getState().book.legs;
    expect(legs[0].qty).toBe(-2);
    expect(legs[0].entry_price ?? null).toBeNull();
    expect(legs[0].entry_source ?? null).toBeNull();
    expect(legs[1].entry_price).toBe(12.4);   // the other leg keeps its price
    expect(qtyBox(0).value).toBe("2");
  });

  it("qty input shows size and keeps the side when typed", async () => {
    pricedStraddle();
    render(<BookPanel />);
    expect(qtyBox(0).value).toBe("1");   // stored -1: a Sell of size 1
    await userEvent.clear(qtyBox(0));
    await userEvent.type(qtyBox(0), "3");
    expect(useOptionsStore.getState().book.legs[0]).toMatchObject({ qty: -3, entry_price: 12.4, entry_source: "bid" });
    expect(sideBox(0).textContent).toBe("Sell");
  });

  it("zero or negative size is invalid", async () => {
    render(<BookPanel />);
    for (const bad of ["0", "-2", ""]) {
      await userEvent.clear(qtyBox(0));
      if (bad) await userEvent.type(qtyBox(0), bad);
      expect(qtyBox(0)).toHaveAttribute("aria-invalid", "true");
      expect(useOptionsStore.getState().book.legs[0].qty).toBe(-1);
    }
  });

  it("pick replaces a typed strike in the input", async () => {
    render(<BookPanel />);
    const strike = () => within(screen.getAllByTestId("leg-row")[0]).getAllByRole("spinbutton")[1] as HTMLInputElement;
    await userEvent.clear(strike());
    await userEvent.type(strike(), "5");
    expect(strike().value).toBe("5");
    act(() => useOptionsStore.getState().setPickTarget(0));
    act(() => useOptionsStore.getState().pickContract(chainFixture.rows[0], 21));
    expect(strike().value).toBe(String(chainFixture.rows[0].strike));
  });

  it("book shows price and source per leg", () => {
    useOptionsStore.getState().applyPreset("bull_call_spread");
    useOptionsStore.getState().setPickTarget(1);
    useOptionsStore.getState().pickContract(chainFixture.rows[0], 21); // 640 call: sell at the bid 26.6
    render(<BookPanel greeks={greeksFixture} />);
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toContain("Price");
    const cells = screen.getAllByTestId("leg-price");
    expect(cells[0]).toHaveTextContent(`${fmtNum(greeksFixture.legs[0].price, 2)}model`); // no entry price: the model price
    expect(cells[1]).toHaveTextContent("26.60bid");
    expect(screen.getByText("bull call spread")).toBeInTheDocument();
  });

  it("pick button sets the target and shows the hint", async () => {
    render(<BookPanel />);
    const pick = screen.getAllByRole("button", { name: /^Pick leg/ });
    expect(pick).toHaveLength(2);
    await userEvent.click(pick[1]);
    expect(useOptionsStore.getState().pickTarget).toBe(1);
    expect(pick[1]).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("pick-hint")).toHaveTextContent("Pick a put for leg 2 (sell) from the chain below.");
    await userEvent.click(pick[1]);
    expect(useOptionsStore.getState().pickTarget).toBeNull();
    expect(screen.queryByTestId("pick-hint")).toBeNull();
  });

  describe("strike unit switch (D93)", () => {
    const greeksWith = (over: object) => ({
      ...greeksFixture,
      legs: greeksFixture.legs.map((l, i) => (i === 0 ? { ...l, ...over } : l)),
    });
    const pickUnit = async (label: string) => {
      const select = within(screen.getAllByTestId("leg-row")[0]).getByTestId("strike-mode");
      await userEvent.click(within(select).getByRole("combobox"));
      await userEvent.click(await screen.findByRole("option", { name: label }));
    };
    const unitText = () =>
      within(within(screen.getAllByTestId("leg-row")[0]).getByTestId("strike-mode")).getByRole("combobox").textContent;
    const strikeInput = () =>
      within(screen.getAllByTestId("leg-row")[0]).getAllByRole("spinbutton")[1] as HTMLInputElement;

    it("strike mode switch to percent uses backend moneyness", async () => {
      render(<BookPanel greeks={greeksWith({ strike: metaStraddleFixture.atm_strike, moneyness_pct: 97.46 })} />);
      expect(unitText()).toBe("$");
      await pickUnit("% of spot");
      expect(useOptionsStore.getState().book.legs[0]).toMatchObject({ strike_mode: "pct", strike: 97.5 });
      expect(strikeInput().value).toBe("97.5");
      expect(unitText()).toBe("% of spot");
      expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toContain("Strike");
    });

    it("strike mode switch to dollars uses backend strike", async () => {
      useOptionsStore.getState().setLegs(
        useOptionsStore.getState().book.legs.map((l, i) => (i === 0 ? { ...l, strike_mode: "pct" as const, strike: 97.5 } : l)),
      );
      render(<BookPanel greeks={greeksWith({ strike: 22650, moneyness_pct: 97.46 })} />);
      expect(unitText()).toBe("% of spot");
      await pickUnit("$");
      expect(useOptionsStore.getState().book.legs[0]).toMatchObject({ strike_mode: "abs", strike: 22650 });
      expect(strikeInput().value).toBe("22650");
    });

    it("strike mode switch ignores stale greeks", async () => {
      // The debounced /greeks query still holds the previous strike while the new one is fetched.
      useOptionsStore.getState().setLegs(
        useOptionsStore.getState().book.legs.map((l, i) => (i === 0 ? { ...l, strike: 22000 } : l)),
      );
      render(<BookPanel greeks={greeksWith({ strike: 22650, moneyness_pct: 97.46 })} />);
      const combo = within(within(screen.getAllByTestId("leg-row")[0]).getByTestId("strike-mode")).getByRole("combobox");
      expect(combo).toHaveAttribute("aria-disabled", "true");
      await userEvent.click(combo);
      expect(screen.queryByRole("option", { name: "% of spot" })).toBeNull();
      expect(useOptionsStore.getState().book.legs[0]).toMatchObject({ strike_mode: "abs", strike: 22000 });
    });

    it("strike mode switch clears entry price", async () => {
      useOptionsStore.getState().setLegs(
        useOptionsStore.getState().book.legs.map((l, i) => (i === 0 ? { ...l, entry_price: 540.5, entry_source: "bid" as const } : l)),
      );
      render(<BookPanel greeks={greeksWith({ strike: metaStraddleFixture.atm_strike, moneyness_pct: 97.46 })} />);
      await pickUnit("% of spot");
      const leg = useOptionsStore.getState().book.legs[0];
      expect(leg.entry_price).toBeNull();
      expect(leg.entry_source).toBeNull();
    });

    it("dollar leg shows percent of spot caption", () => {
      render(<BookPanel greeks={greeksWith({ strike: metaStraddleFixture.atm_strike, moneyness_pct: 97.46 })} />);
      expect(within(screen.getAllByTestId("leg-row")[0]).getByTestId("strike-caption")).toHaveTextContent("= 97.5% of spot");
    });

    it("percent leg shows dollar strike caption", () => {
      useOptionsStore.getState().setLegs(
        useOptionsStore.getState().book.legs.map((l, i) => (i === 0 ? { ...l, strike_mode: "pct" as const, strike: 97.5 } : l)),
      );
      render(<BookPanel greeks={greeksWith({ strike: 22650, moneyness_pct: 97.46 })} />);
      expect(within(screen.getAllByTestId("leg-row")[0]).getByTestId("strike-caption")).toHaveTextContent("= $22,650");
    });

    it("no caption while greeks do not match the leg", () => {
      useOptionsStore.getState().setLegs(
        useOptionsStore.getState().book.legs.map((l, i) => (i === 0 ? { ...l, strike: 22000 } : l)),
      );
      render(<BookPanel greeks={greeksWith({ strike: 22650, moneyness_pct: 97.46 })} />);
      expect(within(screen.getAllByTestId("leg-row")[0]).queryByTestId("strike-caption")).toBeNull();
    });
  });
});
