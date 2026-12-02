import { fireEvent, render, screen, within } from "@testing-library/react";
import axios from "axios";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

vi.mock("../../../hooks/useOptionsQuery", () => ({
  useReplay: vi.fn(),
}));

vi.mock("../Plot", () => ({
  default: (p: {
    data: Array<{ name?: string; type?: string }>;
    layout?: unknown;
  }) => {
    plots.push(p);
    return (
      <div
        data-testid="plot"
        data-names={p.data.map((t) => t.name).join("|")}
        data-types={p.data.map((t) => t.type).join("|")}
      />
    );
  },
}));

/** Captured props for each mocked Plot, newest appended. */
const plots: Array<{
  data: Array<{ name?: string; type?: string; x?: (number | string)[]; y?: (number | null)[] }>;
  layout?: unknown;
}> = [];

/** The newest monthly bar plot (the hedged profit chart renders after it). */
const lastMonthly = () => plots.filter((p) => p.data[0]?.type === "bar").slice(-1)[0];

import HedgeReplayTab from "../HedgeReplayTab";
import { useReplay } from "../../../hooks/useOptionsQuery";
import { replayFixture, replayUserExerciseFixture, metaFixture } from "../../../test/fixtures";
import { useOptionsStore } from "../../../stores/optionsStore";
import { fmtUsd } from "../../../utils/format";
import { color } from "../../../theme/tokens";
import type { ReplayResult } from "../../../types/options";

const useReplayMock = vi.mocked(useReplay);

function setData(data: ReplayResult | null, error: unknown = null) {
  useReplayMock.mockReturnValue({ data, isLoading: false, error } as never);
}

beforeEach(() => {
  useOptionsStore.getState().initFromMeta(metaFixture);
  useOptionsStore.getState().setSettings("replay.start", "2020-07-01");   // /meta leaves it empty (D100)
  useReplayMock.mockReset();
  plots.length = 0;
});

describe("HedgeReplayTab", () => {
  it("hedge shows pick a start date while start is empty", () => {
    useOptionsStore.getState().setSettings("replay.start", null);
    setData(null);
    render(<HedgeReplayTab />);

    expect(screen.getByTestId("replay-pick-start")).toHaveTextContent("Pick a start date to run the backtest.");
    expect(screen.queryByTestId("stats-grid")).toBeNull();
    expect(screen.getByTestId("replay-start")).toHaveValue("");
    expect(screen.getByTestId("replay-data-range")).toHaveTextContent(`Data: ${metaFixture.first_date} to ${metaFixture.last_date}`);
  });

  it("start and end pickers sit above the hedge chart", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    const start = screen.getByTestId("replay-start");
    const end = screen.getByTestId("replay-end");
    const grid = screen.getByTestId("stats-grid");
    const before = (a: Node, b: Node) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(before(start, end) && before(end, grid) && before(end, screen.getAllByTestId("plot")[0])).toBe(true);
    expect(start).toHaveAttribute("min", metaFixture.first_date);
    expect(start).toHaveAttribute("max", metaFixture.last_date);
    expect(start).toHaveValue("2020-07-01");
  });

  it("start and end write the replay settings; end empty shows the latest hint", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);
    const end = screen.getByTestId("replay-end") as HTMLInputElement;

    expect(end.placeholder).toBe(metaFixture.last_date);
    expect(screen.getByText(`Latest: ${metaFixture.last_date}`)).toBeInTheDocument();
    fireEvent.change(end, { target: { value: "2024-03-01" } });
    expect(useOptionsStore.getState().settings?.replay.end).toBe("2024-03-01");
    expect(screen.queryByText(/^Latest:/)).toBeNull();
    fireEvent.change(end, { target: { value: "" } });
    expect(useOptionsStore.getState().settings?.replay.end).toBeNull();
    fireEvent.change(screen.getByTestId("replay-start"), { target: { value: "2021-01-04" } });
    expect(useOptionsStore.getState().settings?.replay.start).toBe("2021-01-04");
  });

  it("stats title says over cash", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    expect(screen.getByText("Stats (over cash)")).toBeInTheDocument();
  });

  it("hedge stats has five rows", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    const rows = screen.getAllByTestId("stat-row");
    expect(rows.map((r) => r.querySelector("td")?.textContent)).toEqual([
      "Total P&L", "P&L std (ann.)", "Max drawdown $", "Hedge trades", "Total costs",
    ]);
    const head = within(screen.getByTestId("stats-grid")).getAllByRole("columnheader");
    expect(head.map((h) => h.textContent)).toEqual(["Metric", "Hedged", "Unhedged"]);
    expect(screen.getAllByTestId("plot")).toHaveLength(2);
  });

  it("renders the monthly P&L chart and the stats from the mocked result", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    expect(screen.getAllByTestId("plot")).toHaveLength(2);
    expect(screen.getByTestId("stats-grid")).toBeInTheDocument();
    expect(
      screen.getByText(fmtUsd(replayFixture.stats_hedged.total_pnl)),
    ).toBeInTheDocument();
  });

  it("shows warnings", () => {
    setData({ ...replayFixture, warnings: ["Replay starts 2020-07-30: the vol source has no value before that day"] });
    render(<HedgeReplayTab />);

    expect(
      screen.getByText("Replay starts 2020-07-30: the vol source has no value before that day"),
    ).toBeInTheDocument();
  });

  it("shows error", () => {
    const err = new Error("boom") as unknown as axios.AxiosError;
    err.isAxiosError = true;
    err.response = { data: { detail: "Replay window has fewer than 2 trading days" } };
    setData(null, err);
    render(<HedgeReplayTab />);

    expect(screen.getByText("Replay window has fewer than 2 trading days")).toBeInTheDocument();
  });

  it("missing stat value shows a dash", () => {
    setData({ ...replayFixture, stats_hedged: { ...replayFixture.stats_hedged, total_costs: undefined as never } });
    render(<HedgeReplayTab />);

    const row = screen.getAllByTestId("stat-row")[4];
    expect(within(row).getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "Total costs", "\u2014", fmtUsd(replayFixture.stats_unhedged.total_costs),
    ]);
  });

  it("renders stats inside an MUI Table", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    expect(screen.getByTestId("stats-grid").tagName).toBe("TABLE");
  });

  it("hedge section has no exercise card", () => {
    setData(replayUserExerciseFixture);
    render(<HedgeReplayTab />);

    expect(screen.queryByTestId("exercise-compare")).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain("Your exercise vs model");
    expect(screen.getAllByTestId("stat-row")).toHaveLength(5);
  });

  it("shows no removed stat or chart", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    const text = document.body.textContent ?? "";
    for (const gone of ["Turnover", "Sharpe", "Rolls", "attribution", "Net delta"]) expect(text, gone).not.toContain(gone);
    expect(screen.queryByRole("button", { name: "Cumulative" })).toBeNull();
  });

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const yearText = () => within(screen.getByTestId("monthly-year")).getByRole("combobox").textContent;

  it("monthly chart shows twelve months for the chosen year", async () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    expect(screen.getByText("Monthly P&L")).toBeInTheDocument();
    expect(screen.getByText("Each bar is the profit of the monthly option that expired in that month. P&L is over cash: interest on idle capital is left out.")).toBeInTheDocument();
    const bar = lastMonthly().data[0] as unknown as { type: string; x: string[]; y: (number | null)[]; hovertemplate: string };
    expect(bar.type).toBe("bar");
    expect(bar.x).toEqual(MONTHS);
    expect(bar.y).toEqual(replayFixture.monthly.by_year["2024"].pnl_hedged);
    expect(bar.hovertemplate).toBe("%{x} 2024: %{y:$,.0f}<extra></extra>");
    const layout = lastMonthly().layout as { yaxis?: { title?: { text?: string }; zeroline?: boolean } };
    expect(layout.yaxis?.title?.text).toBe("P&L ($)");
    expect(layout.yaxis?.zeroline).toBe(true);

    await userEvent.click(within(screen.getByTestId("monthly-year")).getByRole("combobox"));
    await userEvent.click(await screen.findByRole("option", { name: "2023" }));
    const last = lastMonthly().data[0] as unknown as { x: string[]; y: (number | null)[] };
    expect(last.x).toEqual(MONTHS);
    expect(last.y).toEqual(replayFixture.monthly.by_year["2023"].pnl_hedged);
  });

  it("monthly year picker defaults to the latest year", async () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    expect(yearText()).toBe("2024");
    await userEvent.click(within(screen.getByTestId("monthly-year")).getByRole("combobox"));
    expect((await screen.findAllByRole("option")).map((o) => o.textContent)).toEqual(["2023", "2024"]);
  });

  it("monthly chart colours gains and losses", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    const bar = lastMonthly().data[0] as unknown as { marker: { color: string[] } };
    expect(bar.marker.color.slice(0, 3)).toEqual([color.semantic.profit, color.semantic.loss, color.semantic.profit]);
  });

  it("monthly book toggle switches hedged and unhedged", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    const toggle = screen.getByTestId("monthly-book");
    expect(within(toggle).getAllByRole("button").map((b) => b.textContent)).toEqual(["Hedged", "Unhedged"]);
    expect(within(toggle).getByRole("button", { name: "Hedged" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(toggle).getByRole("button", { name: "Unhedged" }));
    const last = lastMonthly().data[0];
    expect(last.y).toEqual(replayFixture.monthly.by_year["2024"].pnl_unhedged);
    expect(last.name).toBe("Unhedged");
    expect(within(toggle).getByRole("button", { name: "Unhedged" })).toHaveAttribute("aria-pressed", "true");
  });

  it("hedge section has no cumulative chart", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);

    expect(document.body.textContent).not.toContain("Cumulative P&L");
    expect(screen.queryByText("Hedged and unhedged equity, starting from capital.")).toBeNull();
    expect(plots.flatMap((p) => p.data.map((t) => t.type))).toEqual(["bar", "scatter", "scatter", "scatter", "scatter"]);
    expect(plots.flatMap((p) => p.data.map((t) => t.name))).not.toContain("Roll");
  });

  it("hedge profile chart shows four lines", () => {
    setData(replayFixture);
    render(<HedgeReplayTab />);
    const panel = screen.getByTestId("hedge-profile");
    expect(screen.getByText("Hedged profit")).toBeInTheDocument();
    expect(within(panel).getByTestId("plot")).toHaveAttribute(
      "data-names",
      "Option (unhedged)|Hedge: -11.00 units|Hedged at expiry|Hedged today",
    );
    const p = plots[plots.length - 1] as { data: { x?: number[]; y?: number[] }[]; layout?: { shapes?: { x0: number }[]; xaxis?: { title?: { text: string } }; yaxis?: { title?: { text: string } } } };
    expect(p.data.map((t) => t.y)).toEqual([
      replayFixture.hedge_profile.option_expiry, replayFixture.hedge_profile.hedge,
      replayFixture.hedge_profile.hedged_expiry, replayFixture.hedge_profile.hedged_today,
    ]);
    expect(p.layout?.shapes?.[0].x0).toBe(10492);
    expect(p.layout?.xaxis?.title?.text).toBe("Spot at expiry");
    expect(p.layout?.yaxis?.title?.text).toBe("Profit $");
    expect(screen.getByText("Backtest position on Jul 8, 2020 with the hedge it held; profit from that day's value, at expiry Jul 31, 2020.")).toBeInTheDocument();
    const order = screen.getAllByRole("heading").map((h) => h.textContent);
    expect(order.indexOf("Monthly P&L")).toBeLessThan(order.indexOf("Hedged profit"));
  });

  it("hedge profile shows empty state without position", () => {
    const empty = { ...replayFixture.hedge_profile, x: [], option_expiry: [], hedge: [], hedged_expiry: [], hedged_today: [], expiry: null };
    setData({ ...replayFixture, hedge_profile: empty });
    render(<HedgeReplayTab />);
    expect(screen.getByText("No open position on the backtest's last day.")).toBeInTheDocument();
    expect(screen.queryByTestId("hedge-profile")).toBeNull();
    expect(plots.flatMap((p) => p.data.map((t) => t.name))).not.toContain("Hedged today");
  });

  it("monthly histogram empty state", () => {
    const empty = { cycle_end: [], pnl_hedged: [], pnl_unhedged: [], years: [], by_year: {} };
    setData({ ...replayFixture, monthly: empty });
    render(<HedgeReplayTab />);

    const note = screen.getByText("Needs at least one completed option cycle.");
    expect(note.parentElement).toBe(screen.getByText("Monthly P&L").parentElement); // plain text in the panel, no nested box
    expect(plots.some((p) => p.data[0]?.type === "bar")).toBe(false);
    expect(screen.getByTestId("stats-grid")).toBeInTheDocument();
  });

  it("renders loading then data without hook errors", () => {
    useReplayMock.mockReset();
    useReplayMock.mockReturnValue({ data: undefined, isLoading: true, error: null } as never);
    const { rerender } = render(<HedgeReplayTab />);
    expect(screen.getByText("Running replay…")).toBeInTheDocument();

    useReplayMock.mockReturnValue({ data: replayFixture, isLoading: false, error: null } as never);
    rerender(<HedgeReplayTab />);

    expect(screen.getAllByTestId("plot")).toHaveLength(2);
    expect(
      screen.getByText(fmtUsd(replayFixture.stats_hedged.total_pnl)),
    ).toBeInTheDocument();
  });
});
