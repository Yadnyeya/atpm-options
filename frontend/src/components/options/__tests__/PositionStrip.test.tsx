import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

vi.mock("../../../hooks/useOptionsQuery", () => ({ useReplay: vi.fn() }));

import PositionStrip from "../PositionStrip";
import { useOptionsStore } from "../../../stores/optionsStore";
import { useReplay } from "../../../hooks/useOptionsQuery";
import { greeksFixture, metaFixture, replayFixture } from "../../../test/fixtures";

const renderStrip = (greeks?: typeof greeksFixture) =>
  render(
    <MemoryRouter>
      <PositionStrip greeks={greeks} />
    </MemoryRouter>,
  );

const ratioBox = (n: number) => screen.getByLabelText(`backtest vol ratio leg ${n}`) as HTMLInputElement;

describe("PositionStrip", () => {
  beforeEach(() => {
    useOptionsStore.getState().initFromMeta(metaFixture);
    useOptionsStore.getState().applyPreset("short_straddle");
    vi.mocked(useReplay).mockReturnValue({ data: replayFixture } as never);
  });

  it("risk strip shows strategy name and legs table", () => {
    renderStrip(greeksFixture);
    const strip = screen.getByTestId("position-strip");
    expect(within(strip).getByTestId("risk-strategy-title")).toHaveTextContent("Strategy: short straddle");
    expect(within(strip).getByText("Edit in Strategy").closest("a")).toHaveAttribute("href", "/strategy");
    const table = within(strip).getByTestId("risk-legs");
    const heads = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toEqual(["Side", "Qty", "Kind", "Strike", "Expiry", "Style", "Price", "Backtest strike", "Backtest vol"]);
    expect(within(table).getAllByTestId("risk-leg-row")).toHaveLength(2);
    expect(table.querySelector("select, button")).toBeNull();   // the only inputs are the backtest vol ratios (D104)
    expect(table.querySelectorAll("input")).toHaveLength(2);
  });

  it("risk strip shows custom when no preset", () => {
    useOptionsStore.setState((s) => ({ book: { ...s.book, preset: null } }));
    renderStrip(greeksFixture);
    expect(screen.getByTestId("risk-strategy-title")).toHaveTextContent("Strategy: Custom");
  });

  it("risk leg row shows side expiry style and price source", () => {
    useOptionsStore.setState((s) => ({
      book: {
        ...s.book,
        legs: s.book.legs.map((l, i) => (i === 0 ? { ...l, entry_price: 540.5, entry_source: "bid" as const } : l)),
      },
    }));
    renderStrip(greeksFixture);
    const [call, put] = screen.getAllByTestId("risk-leg-row");
    const cells = (r: HTMLElement) => within(r).getAllByRole("cell").map((c) => c.textContent?.replace(/\u200b/g, ""));   // MUI's empty notch label
    expect(cells(call)).toEqual(["Sell", "1", "call", "22,669.67", "Jul 30, 2025 · 30d", "european", "540.50bid", "100.0% of spot", "× VXN"]);
    expect(cells(put)).toEqual(["Sell", "1", "put", "22,669.67", "Jul 30, 2025 · 30d", "european", "512.30model", "100.0% of spot", "× VXN"]);
  });

  it("risk strip shows the strategy summary line", () => {
    renderStrip(greeksFixture);
    const line = screen.getByTestId("risk-summary").textContent ?? "";
    expect(line).toMatch(/^Net credit \$101,354 · Breakeven /);
    expect(line).toContain("Max profit $101,354 · Max loss unlimited");
    expect(line).not.toContain("Model odds");
  });

  it("risk strip has no leg chips", () => {
    renderStrip(greeksFixture);
    expect(screen.queryAllByTestId("leg-chip")).toHaveLength(0);
    renderStrip(undefined);
    expect(screen.getAllByTestId("risk-leg-row").length).toBeGreaterThan(0);
  });

  it("empty book shows the message and the Strategy link", () => {
    useOptionsStore.getState().setLegs([]);
    renderStrip(undefined);
    expect(screen.getByText("No position yet")).toBeInTheDocument();
    expect(screen.getByText("Build one in Strategy").closest("a")).toHaveAttribute("href", "/strategy");
  });

  it("risk legs show backtest strike percent", () => {
    vi.mocked(useReplay).mockReturnValue({ data: undefined } as never);   // replay not answered yet: the /greeks value
    const g = { ...greeksFixture, legs: greeksFixture.legs.map((l, i) => (i === 0 ? { ...l, backtest_pct: 97.46 } : l)) };
    renderStrip(g);
    const [call, put] = screen.getAllByTestId("risk-leg-row");
    expect(within(call).getAllByRole("cell")[7]).toHaveTextContent("97.5% of spot");
    expect(within(put).getAllByRole("cell")[7]).toHaveTextContent("100.0% of spot");
  });

  it("risk backtest strike uses replay m", () => {
    // Once the replay has answered, its own m (by leg index) is shown, not today's /greeks quote.
    vi.mocked(useReplay).mockReturnValue({
      data: { ...replayFixture, first_legs: [{ leg_index: 0, K: 10275, expiry: "2020-08-21", m_pct: 97.46 }] },
    } as never);
    renderStrip(greeksFixture);
    const [call, put] = screen.getAllByTestId("risk-leg-row");
    expect(within(call).getAllByRole("cell")[7]).toHaveTextContent("97.5% of spot");
    expect(within(put).getAllByRole("cell")[7]).toHaveTextContent("100.0% of spot");   // no replay entry: the /greeks value
  });

  it("pct leg label shows percent of spot", () => {
    useOptionsStore.getState().setLegs(
      useOptionsStore.getState().book.legs.map((l, i) => (i === 0 ? { ...l, strike_mode: "pct" as const, strike: 97.5 } : l)),
    );
    renderStrip(undefined);   // no /greeks yet: the strike falls back to the book leg
    expect(within(screen.getAllByTestId("risk-leg-row")[0]).getAllByRole("cell")[3]).toHaveTextContent("97.5% of spot");
    renderStrip(greeksFixture);   // with /greeks: today's $ strike
    expect(within(screen.getAllByTestId("risk-leg-row")[2]).getAllByRole("cell")[3]).toHaveTextContent("22,669.67");
  });

  it("risk legs show a dash for an underlying leg backtest strike", () => {
    const g = { ...greeksFixture, legs: [{ ...greeksFixture.legs[0], kind: "underlying" as const, backtest_pct: null, moneyness_pct: null }] };
    useOptionsStore.getState().setLegs([{ kind: "underlying", qty: 10, strike_mode: "abs", strike: 100, tenor_days: 30, style: "european" }]);
    renderStrip(g);
    expect(within(screen.getByTestId("risk-leg-row")).getAllByRole("cell")[7]).toHaveTextContent("—");
  });

  it("risk legs show backtest vol ratio", () => {
    const g = {
      ...greeksFixture,
      legs: greeksFixture.legs.map((l, i) => (i === 1 ? { ...l, iv_today: null, vol_ratio: 1, vol_ratio_source: "none" as const, vol_ratio_reason: "no_quote" as const } : l)),
    };
    renderStrip(g);
    const [call, put] = screen.getAllByTestId("risk-leg-row");
    expect(within(call).getAllByRole("cell")[8]).toHaveTextContent("× VXN");
    expect(within(call).getByLabelText("backtest vol ratio leg 1")).toHaveAttribute("placeholder", "1.18");
    expect(within(put).getAllByRole("cell")[8]).toHaveTextContent("× VXN (no quote)");
    expect(within(put).getByLabelText("backtest vol ratio leg 2")).toHaveAttribute("placeholder", "1.00");
    renderStrip({ ...g, vol_base: "realized" });
    expect(within(screen.getAllByTestId("risk-leg-row")[2]).getAllByRole("cell")[8]).toHaveTextContent("× realized");
    expect(screen.getAllByTestId("risk-backtest-note")[0]).toHaveTextContent("Each leg's vol = its ratio × the base vol that day.");
  });

  it("risk backtest vol uses replay ratio", () => {
    // Once the replay has answered, its own ratio (by leg index) is shown, not today's /greeks value.
    vi.mocked(useReplay).mockReturnValue({
      data: { ...replayFixture, first_legs: [{ leg_index: 0, K: 10275, expiry: "2020-08-21", m_pct: 100, vol_ratio: 1.5 }] },
    } as never);
    renderStrip(greeksFixture);
    const [call, put] = screen.getAllByTestId("risk-leg-row");
    expect(within(call).getByLabelText("backtest vol ratio leg 1")).toHaveAttribute("placeholder", "1.50");
    expect(within(put).getByLabelText("backtest vol ratio leg 2")).toHaveAttribute("placeholder", "1.18");   // no replay entry: the /greeks value
  });

  it("risk backtest vol shows the reason", () => {
    vi.mocked(useReplay).mockReturnValue({ data: undefined } as never);   // the reason comes from /greeks
    const withReasons = (a: "no_quote" | "manual", b: "past_as_of" | "no_base") => ({
      ...greeksFixture,
      legs: greeksFixture.legs.map((l, i) => ({ ...l, iv_today: null, vol_ratio: 1, vol_ratio_source: "none" as const, vol_ratio_reason: i === 0 ? a : b })),
    });
    renderStrip(withReasons("no_quote", "past_as_of"));
    let [call, put] = screen.getAllByTestId("risk-leg-row");
    expect(within(call).getAllByRole("cell")[8]).toHaveTextContent("× VXN (no quote)");
    expect(within(put).getAllByRole("cell")[8]).toHaveTextContent("× VXN (past date)");
    renderStrip(withReasons("manual", "no_base"));
    [call, put] = screen.getAllByTestId("risk-leg-row").slice(2);
    expect(within(call).getAllByRole("cell")[8]).toHaveTextContent("× VXN (manual vol)");
    expect(within(put).getAllByRole("cell")[8]).toHaveTextContent("× VXN (no base vol)");
  });

  it("backtest vol input shows the auto ratio as placeholder", () => {
    renderStrip(greeksFixture);
    expect(ratioBox(1).value).toBe("");
    expect(ratioBox(1)).toHaveAttribute("placeholder", "1.18");
    expect(screen.queryByText(/\(yours\)/)).toBeNull();
    expect(screen.queryByRole("button", { name: /auto backtest vol/ })).toBeNull();
  });

  it("backtest vol input writes the override", () => {
    renderStrip(greeksFixture);
    fireEvent.change(ratioBox(1), { target: { value: "1.5" } });
    const book = useOptionsStore.getState().book;
    expect(book.legs[0].vol_ratio_override).toBe(1.5);
    expect(book.legs[1].vol_ratio_override ?? null).toBeNull();
    expect(book.preset).toBe("short_straddle");   // a ratio is not a change of strategy
  });

  it("auto button clears the override", () => {
    useOptionsStore.getState().setLegs(
      useOptionsStore.getState().book.legs.map((l, i) => (i === 0 ? { ...l, vol_ratio_override: 2.5 } : l)),
      "short_straddle",
    );
    renderStrip(greeksFixture);
    expect(ratioBox(1).value).toBe("2.5");
    expect(within(screen.getAllByTestId("risk-leg-row")[0]).getAllByRole("cell")[8]).toHaveTextContent("× VXN (yours)");
    fireEvent.click(screen.getByRole("button", { name: "auto backtest vol leg 1" }));
    expect(useOptionsStore.getState().book.legs[0].vol_ratio_override).toBeNull();
    expect(ratioBox(1).value).toBe("");
    expect(screen.queryByText(/\(yours\)/)).toBeNull();
  });

  it("out of range ratio is not saved", () => {
    renderStrip(greeksFixture);
    for (const bad of ["7", "0.05", "-1"]) {
      fireEvent.change(ratioBox(1), { target: { value: bad } });
      expect(ratioBox(1)).toHaveAttribute("aria-invalid", "true");
      expect(useOptionsStore.getState().book.legs[0].vol_ratio_override ?? null).toBeNull();
    }
    fireEvent.change(ratioBox(1), { target: { value: "0.1" } });
    expect(useOptionsStore.getState().book.legs[0].vol_ratio_override).toBe(0.1);
    expect(ratioBox(1)).not.toHaveAttribute("aria-invalid", "true");
  });

  it("risk legs show a dash for an underlying leg backtest vol", () => {
    const g = { ...greeksFixture, legs: [{ ...greeksFixture.legs[0], kind: "underlying" as const, backtest_pct: null, moneyness_pct: null }] };
    useOptionsStore.getState().setLegs([{ kind: "underlying", qty: 10, strike_mode: "abs", strike: 100, tenor_days: 30, style: "european" }]);
    renderStrip(g);
    expect(within(screen.getByTestId("risk-leg-row")).getAllByRole("cell")[8]).toHaveTextContent("—");
  });

  it("risk shows backtest vol note", () => {
    renderStrip(greeksFixture);
    const note = screen.getByTestId("risk-backtest-note");
    expect(note).toHaveTextContent(replayFixture.vol_note);
    expect(note).toHaveTextContent(
      "Each month the backtest buys the same moneyness at that day's price, expiring on the third-Friday monthly.",
    );
  });
});
