import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

vi.mock("../../../hooks/useOptionsQuery", () => ({
  useReplay: vi.fn(),
}));

import TradeRecord from "../TradeRecord";
import { useReplay } from "../../../hooks/useOptionsQuery";
import { replayFixture, metaFixture } from "../../../test/fixtures";
import { useOptionsStore } from "../../../stores/optionsStore";
import { fmtUsd } from "../../../utils/format";

const useReplayMock = vi.mocked(useReplay);
const HEADER =
  "Date,Action,Leg,Kind,Strike,Expiry,Qty,Spot,Price,Volatility,Delta,Cash,Fee,Shares after,Net delta after,Cum PnL";

beforeEach(() => {
  useOptionsStore.getState().initFromMeta(metaFixture);
  useOptionsStore.getState().setSettings("replay.start", "2020-07-01");   // /meta leaves it empty (D100)
  useReplayMock.mockReset();
  useReplayMock.mockReturnValue({ data: replayFixture, isLoading: false, error: null } as never);
});

describe("TradeRecord", () => {
  it("trade record shows pick a start date while start is empty", () => {
    useOptionsStore.getState().setSettings("replay.start", null);
    useReplayMock.mockReturnValue({ data: undefined, isLoading: false, error: null } as never);
    render(<TradeRecord />);
    expect(screen.getByText("Pick a start date to run the backtest.")).toBeInTheDocument();
    expect(screen.queryByTestId("trades-table")).toBeNull();
  });

  it("trade record filters by year", async () => {
    render(<TradeRecord />);
    const table = screen.getByTestId("trades-table");
    expect(within(table).getAllByTestId("trade-row")).toHaveLength(3);   // default: the latest year, 2024
    expect(within(table).queryByText("2023-12-15")).toBeNull();

    await userEvent.click(within(screen.getByTestId("trades-year")).getByRole("combobox"));
    await userEvent.click(await screen.findByRole("option", { name: "2023" }));
    expect(within(screen.getByTestId("trades-table")).getAllByTestId("trade-row")).toHaveLength(2);
    expect(within(screen.getByTestId("trades-table")).getAllByText("2023-12-15").length).toBe(2);
  });

  it("trade record csv has header and all rows", async () => {
    const blobs: Blob[] = [];
    const created = vi.fn((b: Blob) => (blobs.push(b), "blob:trades"));
    Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() });
    const names: string[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
    render(<TradeRecord />);
    await userEvent.click(screen.getByTestId("trades-csv"));

    expect(created).toHaveBeenCalledTimes(1);
    const lines = (await blobs[0].text()).trim().split("\n");
    expect(lines[0]).toBe(HEADER);
    expect(lines).toHaveLength(1 + replayFixture.trades.length);   // all years, not only the one shown
    expect(lines[1]).toBe("2023-12-15,Buy option,1,put,10400,2024-01-19,1,10433,310.5,0.29,-0.45,-31050,0,0,-45,");
    expect(lines[2]).toBe("2023-12-15,Buy underlying,,underlying,,,45,10433,10433,,,-469485,46.95,45,0,");
    expect(names).toEqual([`trades-${useOptionsStore.getState().settings!.market.ticker}-2020-07-01-2020-07-08.csv`]);
    click.mockRestore();
  });

  it("trade table shows ten columns", () => {
    render(<TradeRecord />);
    const heads = within(screen.getByTestId("trades-table")).getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toEqual(["Date", "Action", "Contract", "Qty", "Spot", "Price", "Cash $", "Shares held", "Net Δ after", "Cum. P&L"]);
    const cells = (r: HTMLElement) => within(r).getAllByRole("cell").map((c) => c.textContent?.replace(/[▸▾]\s*/, ""));
    const rows = screen.getAllByTestId("trade-row");
    expect(cells(rows[0])).toEqual(["2024-01-19", "Settle put", "10,400 · 2024-01-19", "1", "10,300.00", "100.00", "$10,000", "45.00", "45.00", "$1,234.56"]);
    expect(cells(rows[1])).toEqual(["2024-01-19", "Buy put", "10,300 · 2024-02-16", "1", "10,300.00", "290.25", "-$29,025", "45.00", "-5.00", "—"]);
    expect(cells(rows[2])).toEqual(["2024-01-19", "Sell", "—", "-5", "10,300.00", "10,300.00", "$51,500", "40.00", "0.00", "—"]);
  });

  it("trade net delta column shows zero after a hedge row", () => {
    render(<TradeRecord />);
    const rows = screen.getAllByTestId("trade-row");
    const net = (r: HTMLElement) => (r.querySelectorAll("td")[8] as HTMLElement).textContent;
    expect(rows.map((r) => (r.querySelectorAll("td")[1] as HTMLElement).textContent)[2]).toBe("Sell");
    expect(net(rows[2])).toBe("0.00");
    expect(net(rows[1])).toBe("-5.00");
  });

  it("trade action shows hedge label", async () => {
    const base = replayFixture.trades;
    const trades = [{ ...base[1], label: "Buy to cover" }];
    useReplayMock.mockReturnValue({ data: { ...replayFixture, trades }, isLoading: false, error: null } as never);
    const blobs: Blob[] = [];
    Object.assign(URL, { createObjectURL: vi.fn((b: Blob) => (blobs.push(b), "blob:trades")), revokeObjectURL: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<TradeRecord />);
    const cell = (screen.getAllByTestId("trade-row")[0].querySelectorAll("td")[1] as HTMLElement).textContent;
    expect(cell).toBe("Buy to cover");
    await userEvent.click(screen.getByTestId("trades-csv"));
    expect(await blobs[0].text()).toContain("Buy underlying");
    click.mockRestore();
  });

  it("trade action names the option kind", () => {
    const base = replayFixture.trades;
    const trades = [
      { ...base[0], action: "Sell option" as const, kind: "call" as const },
      { ...base[0], action: "Exercise option" as const, kind: "put" as const },
      base[1],
    ];
    useReplayMock.mockReturnValue({ data: { ...replayFixture, trades }, isLoading: false, error: null } as never);
    render(<TradeRecord />);
    const rows = screen.getAllByTestId("trade-row");
    expect(rows.map((r) => (r.querySelectorAll("td")[1] as HTMLElement).textContent)).toEqual(["Sell call", "Exercise put", "Buy"]);
  });

  it("trade contract joins strike and expiry", () => {
    render(<TradeRecord />);
    const rows = screen.getAllByTestId("trade-row");
    expect((rows[1].querySelectorAll("td")[2] as HTMLElement).textContent).toBe("10,300 · 2024-02-16");
    expect((rows[2].querySelectorAll("td")[2] as HTMLElement).textContent).toBe("—");
  });

  it("clicking a trade row shows its details", async () => {
    render(<TradeRecord />);
    expect(screen.queryByTestId("trade-detail")).toBeNull();
    const rows = screen.getAllByTestId("trade-row");
    await userEvent.click(rows[1]);
    expect(screen.getByTestId("trade-detail")).toHaveTextContent("Leg 1 · σ 27.0% · Delta -0.500 · Fee $0.00");
    expect(screen.getByTestId("trade-detail").querySelector("td")).toHaveAttribute("colspan", "10");
    await userEvent.click(rows[2]);   // several rows can be open; the underlying row has no Leg, σ or Delta
    const details = screen.getAllByTestId("trade-detail");
    expect(details).toHaveLength(2);
    expect(details[1]).toHaveTextContent(/^Fee \$5\.15$/);
    await userEvent.click(rows[1]);
    expect(screen.getAllByTestId("trade-detail")).toHaveLength(1);
    await userEvent.click(rows[2]);
    expect(screen.queryByTestId("trade-detail")).toBeNull();
  });

  it("changing the year closes the open details", async () => {
    render(<TradeRecord />);
    await userEvent.click(screen.getAllByTestId("trade-row")[0]);
    expect(screen.getAllByTestId("trade-detail")).toHaveLength(1);
    await userEvent.click(within(screen.getByTestId("trades-year")).getByRole("combobox"));
    await userEvent.click(await screen.findByRole("option", { name: "2023" }));
    expect(screen.queryByTestId("trade-detail")).toBeNull();
  });

  it("trade csv keeps all sixteen columns", async () => {
    const blobs: Blob[] = [];
    Object.assign(URL, { createObjectURL: vi.fn((b: Blob) => (blobs.push(b), "blob:trades")), revokeObjectURL: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<TradeRecord />);
    await userEvent.click(screen.getByTestId("trades-csv"));
    const lines = (await blobs[0].text()).trim().split("\n");
    expect(lines[0].split(",")).toHaveLength(16);
    expect(lines.every((l) => l.split(",").length === 16)).toBe(true);
    expect(lines[3]).toBe("2024-01-19,Settle option,1,put,10400,2024-01-19,1,10300,100,0.27,-1,10000,0,45,45,1234.56");
    click.mockRestore();
  });

  it("trade record shows cumulative pnl on settle rows", () => {
    render(<TradeRecord />);
    expect(within(screen.getByTestId("trades-table")).getByText("Cum. P&L")).toBeTruthy();
    const rows = within(screen.getByTestId("trades-table")).getAllByTestId("trade-row");
    const cum = (r: HTMLElement) => (r.querySelectorAll("td")[9] as HTMLElement).textContent;
    expect(rows.map((r) => (r.querySelectorAll("td")[1] as HTMLElement).textContent)).toEqual(["Settle put", "Buy put", "Sell"]);
    expect(cum(rows[0])).toBe(fmtUsd(1234.56, 2));
    expect(cum(rows[1])).toBe("—");
    expect(cum(rows[2])).toBe("—");
  });

  it("trade record csv has cum pnl column", async () => {
    const blobs: Blob[] = [];
    Object.assign(URL, { createObjectURL: vi.fn((b: Blob) => (blobs.push(b), "blob:trades")), revokeObjectURL: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<TradeRecord />);
    await userEvent.click(screen.getByTestId("trades-csv"));
    const lines = (await blobs[0].text()).trim().split("\n");
    expect(lines[0].split(",").pop()).toBe("Cum PnL");
    expect(lines[3].split(",").pop()).toBe("1234.56");   // settle row: the raw number
    expect(lines[1].split(",").pop()).toBe("");           // other rows: empty
    click.mockRestore();
  });

  it("trade record shows the reconciliation line", () => {
    render(<TradeRecord />);
    const c = replayFixture.trade_check;
    const line = screen.getByTestId("trades-check").textContent ?? "";
    expect(line).toContain("Check:");
    for (const v of [c.cash_sum, c.fees_sum, c.interest_sum, c.dividends_sum, c.final_positions_value, c.capital, c.final_equity, c.engine_equity]) {
      expect(line).toContain(fmtUsd(v, 2));
    }
    expect(line).toContain(`(difference ${fmtUsd(c.difference, 2)})`);
  });

  it("trade record shows zero cash without a minus sign", () => {
    const base = replayFixture.trades.filter((t) => t.date.startsWith("2024"));
    const trades = [
      { ...base[0], cash: -0, fee: -0.001 },
      { ...base[1], cash: -0.004, fee: 0 },
    ];
    useReplayMock.mockReturnValue({ data: { ...replayFixture, trades }, isLoading: false, error: null } as never);
    render(<TradeRecord />);
    const text = within(screen.getByTestId("trades-table")).getAllByTestId("trade-row").map((r) => r.textContent ?? "");
    expect(text.join("|")).not.toMatch(/-\$?0\.00(?!\d)|\$-0\.00/);
    expect(text[0]).toContain("$0.00");
    expect(text[1]).toContain("$0.00");
    expect(fmtUsd(-0, 2)).toBe("$0.00");
    expect(fmtUsd(-0.004, 2)).toBe("$0.00");
    expect(fmtUsd(-0.005, 2)).toBe("-$0.01");
  });

  it("trade record large cash shows no cents", () => {
    const base = replayFixture.trades.filter((t) => t.date.startsWith("2024"));
    const trades = [
      { ...base[0], cash: -468506.4, cum_pnl: 468506.4 },
      { ...base[1], cash: -9999.5, cum_pnl: -1234.56 },
    ];
    useReplayMock.mockReturnValue({ data: { ...replayFixture, trades }, isLoading: false, error: null } as never);
    render(<TradeRecord />);
    const rows = within(screen.getByTestId("trades-table")).getAllByTestId("trade-row");
    const cell = (r: HTMLElement, i: number) => (r.querySelectorAll("td")[i] as HTMLElement).textContent;
    expect(cell(rows[0], 6)).toBe("-$468,506");
    expect(cell(rows[0], 9)).toBe("$468,506");
    expect(cell(rows[1], 6)).toBe("-$9,999.50");
    expect(cell(rows[1], 9)).toBe("-$1,234.56");
  });

  it("trade record table uses compact cells", () => {
    render(<TradeRecord />);
    const table = screen.getByTestId("trades-table");
    const head = table.querySelector("thead th") as HTMLElement;
    const cell = table.querySelector("tbody td") as HTMLElement;
    expect(head.className).toContain("MuiTableCell-sizeSmall");
    expect(cell.className).toContain("MuiTableCell-sizeSmall");
    for (const el of [head, cell]) {
      const cs = getComputedStyle(el);
      expect(cs.fontSize).toBe("11px");
      expect(cs.paddingLeft).toBe("4px");
      expect(cs.paddingRight).toBe("4px");
    }
    expect(getComputedStyle(head).whiteSpace).not.toBe("nowrap");
    expect(table.querySelectorAll("thead th")).toHaveLength(10);
  });
});
