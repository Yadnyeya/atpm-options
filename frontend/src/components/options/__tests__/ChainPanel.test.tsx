import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { vi } from "vitest";

vi.mock("../../../services/optionsService", async (orig) => ({
  ...(await orig<typeof import("../../../services/optionsService")>()),
  postChain: vi.fn(),
}));

import ChainPanel from "../ChainPanel";
import * as service from "../../../services/optionsService";
import { CHAIN_COLS, useOptionsStore, type ChainCol } from "../../../stores/optionsStore";
import { color } from "../../../theme/tokens";
import { chainFixture, chainModelFixture, chainPolygonFixture, metaFixture } from "../../../test/fixtures";
import type { DrawnCol } from "../chainColumns";
import type { ChainRequest, ChainResult } from "../../../types/options";

const postChain = vi.mocked(service.postChain);
const DEFAULT_COLS: ChainCol[] = ["last", "chg_pct", "volume", "open_int", "iv", "model", "delta"];

function renderPanel(mode?: "full" | "compact") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/market"]}>
        <Routes>
          <Route path="/market" element={<ChainPanel mode={mode} />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, qc };
}
/** Renders and waits for the first answer. */
async function loaded(mode?: "full" | "compact") {
  const view = renderPanel(mode);
  await screen.findByTestId("chain-row-650");
  return view;
}

const lastReq = (): ChainRequest => postChain.mock.calls.at(-1)![0];
const heads = (c: HTMLElement) => [...c.querySelectorAll("th[data-col]")].map((h) => h.textContent);
const row = (strike: number) => screen.getByTestId(`chain-row-${strike}`);
const input = (setting: string) => document.querySelector(`[data-setting="${setting}"] input`) as HTMLInputElement;
const typeInto = (setting: string, text: string) => {
  fireEvent.change(input(setting), { target: { value: text } });
  fireEvent.blur(input(setting));
};
const withQuote = (over: Partial<NonNullable<ChainResult["quote"]>>): ChainResult => ({
  ...chainFixture, quote: { ...chainFixture.quote!, ...over },
});

describe("ChainPanel", () => {
  beforeEach(() => {
    postChain.mockReset();
    postChain.mockResolvedValue(chainFixture);
    useOptionsStore.getState().initFromMeta(metaFixture);
    useOptionsStore.getState().setChainView({
      tenors: [7, 30, 60, 90], width_usd: null, expiry: null,
      columns: DEFAULT_COLS,
    });
    localStorage.clear();
  });

  it("header shows name, price, signed change and market state", async () => {
    useOptionsStore.getState().setSettings("market.ticker", "QQQ");
    const { unmount } = renderPanel();
    const header = await screen.findByTestId("chain-header");
    expect(header).toHaveTextContent("QQQ");
    expect(header).toHaveTextContent("Invesco QQQ Trust");
    expect(header).toHaveTextContent("650.99");
    expect(header).toHaveTextContent("+4.12 (+0.64%)");
    expect(within(header).getByText(/\+4\.12/)).toHaveStyle({ color: color.semantic.profit });
    expect(header).toHaveTextContent("At close Nov 27, 4:00 PM ET · Market closed");
    unmount();

    const cases: [Partial<NonNullable<ChainResult["quote"]>>, string][] = [
      [{ market_state: "open", change: -1.2, change_pct: -0.18 }, "As of Nov 27, 4:00 PM ET · Market open"],
      [{ market_state: "pre" }, "Pre-market"],
      [{ market_state: "post" }, "After hours"],
    ];
    for (const [over, text] of cases) {
      postChain.mockResolvedValue(withQuote(over));
      const v = renderPanel();
      expect(await screen.findByTestId("chain-header")).toHaveTextContent(text);
      if (over.change) {
        expect(screen.getByTestId("chain-header")).toHaveTextContent("-1.20 (-0.18%)");
        expect(within(screen.getByTestId("chain-header")).getByText(/-1\.20/)).toHaveStyle({ color: color.semantic.loss });
      }
      v.unmount();
    }
  });

  it("header falls back to spot and last close without a quote", async () => {
    postChain.mockResolvedValue(chainModelFixture);
    renderPanel();
    const header = await screen.findByTestId("chain-header");
    expect(header).toHaveTextContent("USATECH");
    expect(header).toHaveTextContent("650.99");
    expect(header).toHaveTextContent("Last close Nov 27, 2026");
    expect(header).not.toHaveTextContent("(");
  });

  it("expiry dropdown lists every expiry and asks for the picked one", async () => {
    await loaded();
    expect(postChain.mock.calls[0][0].expiry).toBeNull();
    fireEvent.mouseDown(within(screen.getByTestId("chain-expiry")).getByRole("combobox"));
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Dec 18, 2026 · 21d", "Jan 29, 2027 · 63d",
    ]);
    fireEvent.click(screen.getByRole("option", { name: "Jan 29, 2027 · 63d" }));
    expect(useOptionsStore.getState().chainView.expiry).toBe("2027-01-29");
    await waitFor(() => expect(lastReq().expiry).toBe("2027-01-29"));
  });

  it("tenor box only for model source", async () => {
    const { unmount } = await loaded();
    expect(document.querySelector('[data-setting="chain.tenors"]')).toBeNull();
    for (const s of ["chain.expiry", "chain.width"]) {
      expect(document.querySelector(`[data-setting="${s}"]`), s).not.toBeNull();
    }
    unmount();
    postChain.mockResolvedValue(chainModelFixture);
    renderPanel();
    await screen.findByTestId("chain-row-650");
    expect(input("chain.tenors").value).toBe("7,30,60,90");
  });

  it("default columns per side in order, same order on both sides", async () => {
    const { container } = await loaded();
    expect(heads(container)).toEqual([
      "Last", "Bid", "Ask", "Chg %", "Volume", "Open int", "IV", "Model", "Delta",
      "Last", "Bid", "Ask", "Chg %", "Volume", "Open int", "IV", "Model", "Delta",
    ]);
    expect(screen.getByTestId("chain-cell-C-650")).toHaveAttribute("data-col", "last");
    expect(row(650).children).toHaveLength(19); // 9 + strike + 9, no Buy / Sell cells
  });

  it("every value cell carries its column and side", async () => {
    await loaded();
    for (const strike of [640, 650, 660]) {
      for (const side of ["C", "P"]) {
        const cells = [...row(strike).querySelectorAll(`td[data-side="${side}"]`)];
        expect(cells.map((c) => c.getAttribute("data-col")), `${strike} ${side}`).toEqual(["last", "bid", "ask", "chg_pct", "volume", "open_int", "iv", "model", "delta"]);
        expect(cells.map((c) => c.getAttribute("data-itm"))).toEqual(cells.map(() => cells[0].getAttribute("data-itm")));
      }
    }
    // the first value cell of a side is the one with the test id
    expect(screen.getByTestId("chain-cell-P-650")).toHaveAttribute("data-side", "P");
    expect(row(650).querySelectorAll("td[data-col]")).toHaveLength(18);
  });

  it("bid and ask cells show the quotes, null shows a dash", async () => {
    await loaded();
    for (const t of ["19.90", "20.40", "18.30", "18.80"]) expect(within(row(650)).getByText(t)).toBeInTheDocument();
    expect(within(row(650)).getByText("+4.90%")).toHaveStyle({ color: color.semantic.profit });
    expect(within(row(650)).getByText("-3.20%")).toHaveStyle({ color: color.semantic.loss });
    // the 660 put has no market fields: Last, Chg %, Bid, Ask, Volume, Open int and IV are dashes
    expect(within(row(660)).getAllByText("—")).toHaveLength(7);
  });

  it("bid and ask shown when no row has a quote", async () => {
    const noQuote = (q: ChainResult["rows"][number]["call"]) => ({ ...q, bid: null, ask: null });
    postChain.mockResolvedValue({ ...chainFixture, rows: chainFixture.rows.map((r) => ({ ...r, call: noQuote(r.call), put: noQuote(r.put) })) });
    const { container } = await loaded();
    expect(heads(container).filter((h) => h === "Bid" || h === "Ask")).toEqual(["Bid", "Ask", "Bid", "Ask"]);
    for (const col of ["bid", "ask"]) {
      const cells = row(650).querySelectorAll(`td[data-col="${col}"]`);
      expect(cells).toHaveLength(2);
      cells.forEach((c) => expect(c).toHaveTextContent("—"));
    }
  });

  it("stored columns cannot hide bid and ask", async () => {
    localStorage.setItem("options_chain_columns", JSON.stringify(["last", "model"]));
    vi.resetModules();
    const fresh = await import("../../../stores/optionsStore");
    fresh.useOptionsStore.getState().initFromMeta(metaFixture);
    useOptionsStore.getState().setChainView({ columns: fresh.useOptionsStore.getState().chainView.columns });
    const { container } = await loaded();
    expect(heads(container)).toEqual(["Last", "Bid", "Ask", "Model", "Last", "Bid", "Ask", "Model"]);
  });

  it("in-the-money cells are marked", async () => {
    await loaded();
    const itm = (r: number, v: string) => row(r).querySelectorAll(`[data-itm="${v}"]`).length;
    expect([itm(640, "true"), itm(640, "false")]).toEqual([9, 9]); // call side in the money
    expect([itm(650, "true"), itm(650, "false")]).toEqual([9, 9]); // call in, put out
    expect([itm(660, "true"), itm(660, "false")]).toEqual([9, 9]); // put side in the money
    expect(screen.getByTestId("chain-cell-C-650")).toHaveAttribute("data-itm", "true");
    expect(screen.getByTestId("chain-cell-P-650")).toHaveAttribute("data-itm", "false");
    expect(screen.getByTestId("chain-cell-P-660")).toHaveAttribute("data-itm", "true");
    expect(screen.getByTestId("chain-itm-legend")).toHaveTextContent("In the money");
  });

  it("ATM row is marked", async () => {
    await loaded();
    expect(row(650)).toHaveAttribute("data-atm", "true");
    expect(row(640)).not.toHaveAttribute("data-atm");
    expect([...document.querySelectorAll('[data-testid^="chain-row-"]')].map((r) => r.getAttribute("data-testid"))).toEqual([
      "chain-row-640", "chain-row-650", "chain-row-660",
    ]);
  });

  it("column menu hides and shows a column and remembers it", async () => {
    const { container } = await loaded();
    fireEvent.click(screen.getByTestId("chain-columns"));
    expect(screen.getAllByRole("checkbox")).toHaveLength(11);
    expect(screen.queryByRole("checkbox", { name: "Bid" })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: "Ask" })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Chg %" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Gamma" })).not.toBeChecked();

    fireEvent.click(screen.getByRole("checkbox", { name: "Chg %" }));
    expect(heads(container)).not.toContain("Chg %");
    expect(heads(container)).toHaveLength(16);
    const saved = JSON.parse(localStorage.getItem("options_chain_columns") as string);
    expect(saved).toEqual(DEFAULT_COLS.filter((c) => c !== "chg_pct"));
    // a fresh page load reads it back
    vi.resetModules();
    const fresh = await import("../../../stores/optionsStore");
    expect(fresh.useOptionsStore.getState().chainView.columns).toEqual(saved);

    fireEvent.click(screen.getByRole("checkbox", { name: "Chg %" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Gamma" }));
    expect(heads(container).slice(0, 10)).toEqual([
      "Last", "Bid", "Ask", "Chg %", "Volume", "Open int", "IV", "Model", "Delta", "Gamma",
    ]);
  });

  it("a column with no data is not drawn", async () => {
    postChain.mockResolvedValue(chainModelFixture);
    const { container } = renderPanel();
    await screen.findByTestId("chain-row-650");
    expect(heads(container)).toEqual(["Bid", "Ask", "Model", "Delta", "Bid", "Ask", "Model", "Delta"]);
    fireEvent.click(screen.getByTestId("chain-columns"));
    expect(screen.getByRole("checkbox", { name: "Volume" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Gamma" })).toBeEnabled();
  });

  it("every header has its hover text", async () => {
    const CHANGE = "Change from the previous close.";
    const TEXT: Record<DrawnCol, string> = {
      last: "Price of the most recent trade.",
      chg: CHANGE,
      chg_pct: CHANGE,
      bid: "Highest price a buyer is offering now. You sell at the bid.",
      ask: "Lowest price a seller is asking now. You buy at the ask.",
      volume: "Contracts traded today.",
      open_int: "Contracts still open (not closed or exercised).",
      iv: "Implied volatility: the yearly volatility that makes the pricing model match this option's market price. High IV means the market expects big moves and the option is expensive.",
      model: "The lab's own fair value from the pricing model, using the vol in the top bar. Above the ask, the option looks cheap under your vol; below the bid, expensive.",
      delta: "Change in the option price for a $1 move in the stock.",
      gamma: "Change in delta for a $1 move in the stock.",
      theta: "Value lost per calendar day.",
      vega: "Change in price for a 1-point move in volatility.",
    };
    useOptionsStore.getState().setChainView({ columns: [...CHAIN_COLS] });
    const { container } = await loaded();
    for (const id of Object.keys(TEXT)) {
      const ths = container.querySelectorAll(`th[data-col="${id}"]`);
      expect(ths, id).toHaveLength(2); // call side and put side
      ths.forEach((th) => expect(th, id).toHaveAttribute("title", TEXT[id]));
    }
    // the MUI tooltip shows the same text on hover
    fireEvent.mouseOver(container.querySelector('th[data-col="iv"]') as HTMLElement);
    expect(await screen.findByRole("tooltip")).toHaveTextContent(TEXT.iv);
  });

  it("chain shows strike price without percent", async () => {
    await loaded();
    for (const strike of [640, 650, 660]) {
      expect(within(row(strike)).getByText(String(strike))).toBeInTheDocument();
    }
    const cell = within(row(650)).getByText("650").closest("td") as HTMLElement;
    expect(cell.textContent).toBe("650");
    expect(row(650).textContent).not.toContain("99.8%");
  });

  it("strike range is in dollars only", async () => {
    await loaded();
    const range = () => document.querySelector('[data-setting="chain.width"]') as HTMLElement;
    expect(document.querySelector('[data-setting="chain.strike_unit"]')).toBeNull();
    expect(screen.queryByTestId("strike-unit")).toBeNull();
    expect(range()).toHaveTextContent("$");
    expect(range()).not.toHaveTextContent("%");
    expect(input("chain.width").value).toBe(String(Math.round(chainFixture.range_usd)));
    expect(lastReq().width_usd).toBeUndefined();
    expect(lastReq()).not.toHaveProperty("width_pct");
    typeInto("chain.width", "40");
    await waitFor(() => expect(lastReq().width_usd).toBe(40));
    for (const bad of ["0", "", "x"]) {
      typeInto("chain.width", bad);
      expect(useOptionsStore.getState().chainView.width_usd, bad).toBe(40);
    }
  });

  it("chain has no percent strike caption", async () => {
    await loaded();
    expect(screen.queryByText(/strikes follow the price/)).toBeNull();
  });

  it("strike range box shows whole dollars", async () => {
    postChain.mockResolvedValue({ ...chainFixture, range_usd: 88.845599 });
    await loaded();
    expect(input("chain.width").value).toBe("89");
  });

  it("strike range has a plain label and hover text", async () => {
    await loaded();
    const range = document.querySelector('[data-setting="chain.width"]') as HTMLElement;
    expect(within(range).getByLabelText("Strike range ±")).toBe(input("chain.width"));
    expect(screen.queryByText("Strikes ±")).toBeNull();
    expect(range).toHaveAttribute("title", "Only strikes within this distance of the current price are listed.");
    fireEvent.mouseOver(range);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Only strikes within this distance of the current price are listed.");
  });

  it("no max rows box and the request carries no max_strikes", async () => {
    await loaded();
    expect(document.querySelector('[data-setting="chain.max_strikes"]')).toBeNull();
    expect(screen.queryByLabelText("Max rows")).toBeNull();
    expect(screen.queryByText("Max rows")).toBeNull();
    expect("max_strikes" in useOptionsStore.getState().chainView).toBe(false);
    expect(postChain.mock.calls.length).toBeGreaterThan(0);
    for (const [req] of postChain.mock.calls) expect(req, JSON.stringify(req)).not.toHaveProperty("max_strikes");
  });

  it("range note counts the strikes on screen", async () => {
    await loaded();
    expect(screen.getByTestId("chain-range-note")).toHaveTextContent("Showing 3 strikes: 640 to 660.");
    expect(screen.getByTestId("chain-range-note").textContent).toBe("Showing 3 strikes: 640 to 660.");

    postChain.mockResolvedValue({ ...chainFixture, rows: [chainFixture.rows[1]] });
    typeInto("chain.width", "11");
    await waitFor(() => expect(screen.getByTestId("chain-range-note").textContent).toBe("Showing 1 strike: 650."));

    postChain.mockResolvedValue({ ...chainFixture, rows: [] });
    typeInto("chain.width", "13");
    await waitFor(() => expect(screen.queryByTestId("chain-range-note")).toBeNull());
  });

  it("range note says so when the list is capped", async () => {
    postChain.mockResolvedValue({ ...chainFixture, capped: true });
    await loaded();
    expect(screen.getByTestId("chain-range-note").textContent).toBe(
      "Showing 3 strikes: 640 to 660. Only the 201 nearest the price are listed; narrow the range to see them all.",
    );
  });

  it("new leg is european", async () => {
    useOptionsStore.getState().setLegs([]);
    await loaded("compact");
    fireEvent.click(screen.getByRole("button", { name: "Buy 650 call" }));
    fireEvent.click(screen.getByRole("button", { name: "Sell 640 put" }));
    expect(useOptionsStore.getState().book.legs.map((l) => l.style)).toEqual(["european", "european"]);
  });

  it("chain buy adds a price strike", async () => {
    useOptionsStore.getState().setLegs([]);
    await loaded("compact");
    fireEvent.click(screen.getByRole("button", { name: "Buy 650 call" }));
    expect(screen.getByTestId("chain-added")).toHaveTextContent("Bought 1 × 650 call. Strategy has 1 leg.");
    expect(screen.getByTestId("chain-added")).toHaveAttribute("aria-live", "polite");
    fireEvent.click(screen.getByRole("button", { name: "Sell 640 put" }));
    expect(screen.getByTestId("chain-added")).toHaveTextContent("Sold 1 × 640 put. Strategy has 2 legs.");
    expect(useOptionsStore.getState().book.legs).toEqual([
      { kind: "call", qty: 1, strike_mode: "abs", strike: 650, tenor_days: 21, style: "european", exercise_on: null,
        entry_price: 20.4, entry_source: "ask" },
      { kind: "put", qty: -1, strike_mode: "abs", strike: 640, tenor_days: 21, style: "european", exercise_on: null,
        entry_price: 14.5, entry_source: "bid" },
    ]);
  });

  it("B twice gives one leg with qty 2; a sell is its own leg unless it fills at the same price", async () => {
    useOptionsStore.getState().setLegs([]);
    await loaded("compact");
    const buy = screen.getByRole("button", { name: "Buy 650 call" });
    fireEvent.click(buy);
    fireEvent.click(buy);
    expect(useOptionsStore.getState().book.legs).toEqual([
      { kind: "call", qty: 2, strike_mode: "abs", strike: 650, tenor_days: 21, style: "european", exercise_on: null,
        entry_price: 20.4, entry_source: "ask" },
    ]);
    const sell = screen.getByRole("button", { name: "Sell 650 call" });
    fireEvent.click(sell);
    fireEvent.click(sell);
    expect(useOptionsStore.getState().book.legs).toMatchObject([
      { qty: 2, entry_price: 20.4, entry_source: "ask" },
      { qty: -2, entry_price: 19.9, entry_source: "bid" },
    ]); // the bid differs from the ask: no merge (D89)
    expect(screen.getByTestId("chain-added")).toHaveTextContent("Sold 1 × 650 call. Strategy has 2 legs.");
  });

  it("with no quotes a buy and a sell at the model price merge and cancel", async () => {
    postChain.mockResolvedValue(chainModelFixture);
    useOptionsStore.getState().setLegs([]);
    await loaded("compact");
    fireEvent.click(screen.getByRole("button", { name: "Buy 650 call" }));
    fireEvent.click(screen.getByRole("button", { name: "Sell 650 call" }));
    expect(useOptionsStore.getState().book.legs).toEqual([]);
  });

  it("chain buy carries entry price", async () => {
    useOptionsStore.getState().setLegs([]);
    await loaded("compact");
    fireEvent.click(screen.getByRole("button", { name: "Buy 650 call" }));
    fireEvent.click(screen.getByRole("button", { name: "Sell 650 call" })); // bid 19.9: a different price, so a second leg
    expect(useOptionsStore.getState().book.legs).toMatchObject([
      { qty: 1, entry_price: 20.4, entry_source: "ask" },
      { qty: -1, entry_price: 19.9, entry_source: "bid" },
    ]);
  });

  it("pick fills preset slot with chain contract", async () => {
    useOptionsStore.getState().applyPreset("bull_call_spread");
    useOptionsStore.getState().setPickTarget(1);
    await loaded("compact");
    expect(screen.queryByRole("button", { name: "Sell 650 call" })).toBeNull(); // Pick replaces Buy / Sell on the call side
    expect(screen.getByRole("button", { name: "Buy 650 put" })).toBeDisabled(); // the other side is disabled
    fireEvent.click(screen.getByRole("button", { name: "Pick 650 call" }));
    expect(useOptionsStore.getState().book.legs[1]).toMatchObject({
      kind: "call", qty: -1, strike: 650, tenor_days: 21, entry_price: 19.9, entry_source: "bid",
    });
    expect(useOptionsStore.getState().book.preset).toBe("bull_call_spread");
    expect(useOptionsStore.getState().pickTarget).toBeNull();
    expect(screen.getByTestId("chain-added")).toHaveTextContent("Leg 2 is now Sell 1 × 650 call at 19.90 (bid).");
    expect(screen.queryByRole("button", { name: "Pick 650 call" })).toBeNull(); // Buy / Sell are back
    expect(screen.getByRole("button", { name: "Buy 650 call" })).toBeEnabled();
  });

  it("market page chain has no pick", async () => {
    useOptionsStore.getState().applyPreset("bull_call_spread");
    useOptionsStore.getState().setPickTarget(1);
    await loaded();
    expect(screen.queryByRole("button", { name: /^(Pick|Buy|Sell) / })).toBeNull();
  });

  it("status chip per provider", async () => {
    const { unmount } = await loaded();
    expect(screen.getByTestId("chain-status").textContent).toMatch(/Delayed 15 min · updated \d{1,2}:\d{2}:\d{2} (AM|PM)/);
    expect(screen.getByTestId("chain-status")).toHaveAttribute("data-live", "false"); // market closed: no refresh_seconds
    expect(screen.queryByTestId("chain-note")).toBeNull();
    unmount();

    postChain.mockResolvedValue(chainPolygonFixture);
    const poly = renderPanel();
    await screen.findByTestId("chain-row-650");
    expect(screen.getByTestId("chain-status")).toHaveTextContent("End of day (Polygon) · 2026-11-27");
    expect(screen.getByTestId("chain-note")).toHaveTextContent(
      "Live quotes unavailable: Yahoo did not answer for QQQ. Showing end-of-day prices.",
    );
    poly.unmount();

    postChain.mockResolvedValue(chainModelFixture);
    renderPanel();
    await screen.findByTestId("chain-row-650");
    expect(screen.getByTestId("chain-status")).toHaveTextContent("Model prices");
  });

  it("refresh button asks with refresh true", async () => {
    const { qc } = await loaded();
    expect(postChain.mock.calls[0][0].refresh).toBeUndefined();
    fireEvent.click(screen.getByRole("button", { name: "Refresh quotes" }));
    await waitFor(() => expect(postChain).toHaveBeenCalledTimes(2));
    expect(lastReq().refresh).toBe(true);
    expect(JSON.stringify(qc.getQueryCache().getAll().map((q) => q.queryKey))).not.toContain("refresh");
    // only that one request: the next ask is a plain one
    typeInto("chain.width", "8");
    await waitFor(() => expect(postChain).toHaveBeenCalledTimes(3));
    expect(lastReq().refresh).toBeUndefined();
  });

  it("auto refresh follows refresh_seconds", async () => {
    vi.useFakeTimers();
    try {
      const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
      postChain.mockResolvedValue(chainFixture); // refresh_seconds null
      const idle = renderPanel();
      await tick(400);
      expect(postChain).toHaveBeenCalledTimes(1);
      await tick(120_000);
      expect(postChain).toHaveBeenCalledTimes(1);
      idle.unmount();

      postChain.mockReset();
      postChain.mockResolvedValue({ ...withQuote({ market_state: "open" }), refresh_seconds: 15 });
      renderPanel();
      await tick(400);
      expect(postChain).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("chain-status")).toHaveAttribute("data-live", "true");
      await tick(14_000);
      expect(postChain).toHaveBeenCalledTimes(1);
      await tick(1_500);
      expect(postChain).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("chain-row-650")).toBeInTheDocument(); // rows stay while it runs
      await tick(15_000);
      expect(postChain).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("chain controls write chainView", async () => {
    postChain.mockResolvedValue(chainModelFixture);
    renderPanel();
    await screen.findByTestId("chain-row-650");
    expect(input("chain.tenors").value).toBe("7,30,60,90");
    typeInto("chain.tenors", "5, 45");
    typeInto("chain.width", "8.5");
    const v = useOptionsStore.getState().chainView;
    expect([v.tenors, v.width_usd]).toEqual([[5, 45], 8.5]);
    expect(input("chain.tenors").value).toBe("5,45");
    for (const bad of ["7,x", "0", "", "1,2,3,4,5,6,7", "7.5"]) {
      typeInto("chain.tenors", bad);
      expect(useOptionsStore.getState().chainView.tenors, bad).toEqual([5, 45]);
      expect(input("chain.tenors").value).toBe("5,45");
    }
    for (const bad of ["0", ""]) {
      typeInto("chain.width", bad);
      expect(useOptionsStore.getState().chainView.width_usd, bad).toBe(8.5);
    }
  });

  it("model note and warnings show under the grid", async () => {
    postChain.mockResolvedValue({ ...chainModelFixture, warnings: ["Strike range clipped."] });
    renderPanel();
    await screen.findByTestId("chain-row-650");
    expect(screen.getByTestId("chain-note")).toHaveTextContent("USATECH has no listed option chain.");
    expect(screen.getByTestId("chain-note")).toHaveTextContent("Strike range clipped.");
  });

  it("compact mode shows Bid, Ask, Last, Model only", async () => {
    const { container } = await loaded("compact");
    expect(heads(container)).toEqual(["Last", "Bid", "Ask", "Model", "Last", "Bid", "Ask", "Model"]);
    expect(screen.queryByTestId("chain-header")).toBeNull();
    expect(screen.queryByTestId("chain-columns")).toBeNull();
    expect(screen.getByTestId("chain-expiry")).toBeInTheDocument();
    expect(document.querySelector("[data-setting]")).toBeNull();
    expect(screen.queryByText("Open int")).toBeNull();
  });

  it("strategy chain keeps buy sell buttons", async () => {
    await loaded("compact");
    expect(screen.getAllByLabelText("Add")).toHaveLength(2);
    const cells = [...row(650).children];
    expect(within(cells[0] as HTMLElement).getByRole("button", { name: "Buy 650 call" })).toBeInTheDocument();
    expect(within(cells.at(-1) as HTMLElement).getByRole("button", { name: "Sell 650 put" })).toBeInTheDocument();
    expect(cells).toHaveLength(11); // 4 + Buy / Sell on each side, and the strike
  });

  it("chain fits with five digit strikes", async () => {
    // USATECH: 5-digit strikes near 27,500, premiums in the thousands. The grid tightens its cells so
    // the grid fits at a 1280px viewport (assert the cell style, jsdom has no layout).
    const S = 27500;
    const mkq = (over: Record<string, unknown>) => ({
      model: 0, delta: 0, gamma: 0, theta: 0, vega: 0, rho: 0, market: null, iv: null,
      volume: null, open_interest: null, bid: null, ask: null, change: null, change_pct: null,
      last_trade: null, contract: null, itm: false, ...over,
    });
    const rows = [
      { strike: 27000, moneyness_pct: 98.2, atm: false,
        call: mkq({ model: 1234.56, market: 1200.1, bid: 1190, ask: 1210, iv: 0.31, volume: 1200, open_interest: 8000, last_trade: "2026-11-27T20:58:00Z", itm: true }),
        put: mkq({ model: 734.56, market: 720.2, bid: 710, ask: 730, iv: 0.32, volume: 900, open_interest: 6000, last_trade: "2026-11-27T20:57:00Z", itm: false }) },
      { strike: 27500, moneyness_pct: 100, atm: true,
        call: mkq({ model: 1351.23, market: 1320.5, bid: 1310, ask: 1330, iv: 0.308, volume: 3400, open_interest: 15000, last_trade: "2026-11-27T20:59:00Z", itm: true }),
        put: mkq({ model: 1001.23, market: 980.4, bid: 970, ask: 990, iv: 0.316, volume: 2100, open_interest: 12000, last_trade: "2026-11-27T20:59:00Z", itm: false }) },
      { strike: 28000, moneyness_pct: 101.8, atm: false,
        call: mkq({ model: 801.45, market: 780.3, bid: 770, ask: 790, iv: 0.305, volume: 1500, open_interest: 9000, last_trade: "2026-11-27T20:55:00Z", itm: false }),
        put: mkq({ model: 1451.78, market: 1430.6, bid: 1420, ask: 1440, iv: 0.324, volume: 1100, open_interest: 7000, last_trade: "2026-11-27T20:56:00Z", itm: true }) },
    ];
    postChain.mockResolvedValue({
      as_of: "2026-11-27", spot: S, sigma: 0.35, rate: 0.0434, q: 0.0049, american: true, source: "market",
      note: null, market_session: "2026-11-27",
      expiries: [{ expiry: "2026-12-18", tenor_days: 21, atm_iv: null }],
      term_structure: [],
      expiry: "2026-12-18", tenor_days: 21, rows, warnings: [],
      provider: "yahoo", provider_note: null,
      quote: { name: "US Tech 100", price: S, change: 50, change_pct: 0.19, time: "2026-11-27T21:00:00Z", market_state: "closed" },
      delayed_minutes: 15, fetched_at: "2026-11-28T19:32:05Z", refresh_seconds: null,
      range_usd: 1000, range_pct: 3.6, capped: false,
    } as unknown as ChainResult);
    const { container } = renderPanel();
    await screen.findByTestId("chain-row-27500");
    const cell = screen.getByTestId("chain-cell-C-27500");
    expect(cell).toHaveStyle({ fontSize: "11px", paddingLeft: "4px" });
    expect(container.querySelector("th[data-col]") as HTMLElement).toHaveStyle({ fontSize: "11px" });
    // every value cell of every side is tight, not just the first
    expect(screen.getAllByTestId(/chain-cell-C-2\d{4}$/).length).toBe(3);
  });

  describe("scroll position", () => {
    // Scrolling is a write to the box's scrollTop; this records each write and the element it was made on.
    const scrollTo = vi.fn();
    let top = 0;
    const rect = (top: number, height: number) => ({ top, height, bottom: top + height, left: 0, right: 0, width: 0, x: 0, y: top, toJSON: () => ({}) });
    beforeEach(() => {
      scrollTo.mockReset();
      top = 0;
      Object.defineProperty(HTMLElement.prototype, "scrollTop", {
        configurable: true,
        get() { return top; },
        set(this: HTMLElement, v: number) {
          if (this.dataset.testid !== "chain-scroll") return; // MUI menus write scrollTop too
          top = v;
          scrollTo.call(this, { top: v });
        },
      });
      // jsdom has no layout: the box is 200 high at y 100, the ATM row is 20 high at y 600.
      vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
        if (this.dataset.testid === "chain-scroll") return rect(100, 200) as DOMRect;
        if (this.dataset.atm === "true") return rect(600 - top, 20) as DOMRect; // moves as the box scrolls
        return rect(0, 0) as DOMRect;
      });
      Object.defineProperty(HTMLElement.prototype, "clientHeight", {
        configurable: true,
        get(this: HTMLElement) { return this.dataset.testid === "chain-scroll" ? 200 : 0; },
      });
    });
    afterEach(() => {
      vi.restoreAllMocks();
      delete (HTMLElement.prototype as { clientHeight?: number }).clientHeight;
      delete (HTMLElement.prototype as { scrollTop?: number }).scrollTop;
    });
    // row top 500 below the box top, minus half of (box 200 - row 20)
    const CENTRED = { top: 410 };

    it("ATM row is centred when a chain first shows and after an expiry change", async () => {
      postChain.mockImplementation(async (r) => ({ ...chainFixture, expiry: r.expiry ?? chainFixture.expiry }));
      await loaded();
      await waitFor(() => expect(scrollTo).toHaveBeenCalledTimes(1));
      expect(scrollTo).toHaveBeenCalledWith(CENTRED);
      expect(scrollTo.mock.contexts[0]).toBe(screen.getByTestId("chain-scroll")); // the box, not the window

      top = 0; // the new expiry's rows start at the top again
      fireEvent.mouseDown(within(screen.getByTestId("chain-expiry")).getByRole("combobox"));
      fireEvent.click(screen.getByRole("option", { name: "Jan 29, 2027 · 63d" }));
      await waitFor(() => expect(scrollTo).toHaveBeenCalledTimes(2));
      expect(scrollTo).toHaveBeenLastCalledWith(CENTRED);

      act(() => useOptionsStore.getState().setSettings("market.ticker", "AAPL"));
      await waitFor(() => expect(scrollTo).toHaveBeenCalledTimes(3));
    });

    it("a refresh does not move the scroll position", async () => {
      await loaded();
      await waitFor(() => expect(scrollTo).toHaveBeenCalledTimes(1));
      fireEvent.click(screen.getByRole("button", { name: "Refresh quotes" }));
      await waitFor(() => expect(postChain).toHaveBeenCalledTimes(2));
      typeInto("chain.width", "8");
      await waitFor(() => expect(postChain).toHaveBeenCalledTimes(3));
      await screen.findByTestId("chain-row-650");
      await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
      expect(scrollTo).toHaveBeenCalledTimes(1);
    });

    it("compact chain scrolls in a bounded box", async () => {
      await loaded("compact");
      const box = screen.getByTestId("chain-scroll");
      expect(box).toHaveStyle({ overflow: "auto", maxHeight: "420px" });
      expect(box.querySelector("thead th")).not.toBeNull(); // the sticky header lives inside the box
      await waitFor(() => expect(scrollTo).toHaveBeenCalledTimes(1));
      expect(scrollTo).toHaveBeenCalledWith(CENTRED);
    });
  });

  it("loading and error states", async () => {
    postChain.mockReturnValue(new Promise(() => {}));
    const { unmount } = renderPanel();
    expect(screen.getByText("Calculating…")).toBeInTheDocument();
    expect(screen.queryByTestId("chain-header")).toBeNull();
    unmount();
    postChain.mockRejectedValue({
      isAxiosError: true, message: "x", response: { data: { detail: "Expiry must be one of: 2026-12-18" } },
    });
    renderPanel();
    expect(await screen.findByRole("alert")).toHaveTextContent("Expiry must be one of: 2026-12-18");
  });
});
