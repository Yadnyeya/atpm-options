import { render, screen, fireEvent } from "@testing-library/react";
import { useOptionsStore } from "../../../stores/optionsStore";
import { vi } from "vitest";

const __plots = vi.hoisted(() => ([] as any[]));
vi.mock("../Plot", () => ({
  default: (p: any) => {
    __plots.push(p);
    return (
      <div data-testid="plot" data-names={p.data.map((t: any) => t.name).join("|")} />
    );
  },
}));

import StrategyTab from "../StrategyTab";
import { metaStraddleFixture, greeksFixture } from "../../../test/fixtures";

describe("StrategyTab", () => {
  beforeEach(() => {
    useOptionsStore.getState().initFromMeta(metaStraddleFixture);
  });

  it("renders total and per-leg traces", () => {
    const container = render(
      <StrategyTab data={greeksFixture} isLoading={false} error={undefined} />,
    ).container;
    const main = container.querySelector('[data-testid="strategy-chart"] [data-testid="plot"]');
    const names = main?.getAttribute("data-names") ?? "";
    expect(names).toContain("Leg 1: -1 call 22,670");
    expect(names).toContain("Leg 2: -1 put 22,670");
    expect(names).toContain("Total");
  });

  it("pct leg label shows percent of spot", () => {
    useOptionsStore.getState().setLegs(
      useOptionsStore.getState().book.legs.map((l, i) => (i === 0 ? { ...l, strike_mode: "pct" as const, strike: 97.5 } : l)),
    );
    const container = render(<StrategyTab data={greeksFixture} isLoading={false} error={undefined} />).container;
    const names = container.querySelector('[data-testid="strategy-chart"] [data-testid="plot"]')?.getAttribute("data-names") ?? "";
    expect(names).toContain("Leg 1: -1 call 97.5% of spot");
    expect(names).toContain("Leg 2: -1 put 22,670");
  });

  it("build-up has one chart per leg", () => {
    render(<StrategyTab data={greeksFixture} isLoading={false} error={undefined} />);
    expect(screen.getByTestId("buildup-0")).toBeInTheDocument();
    expect(screen.getByTestId("buildup-1")).toBeInTheDocument();
    expect(screen.getByText("Leg 1")).toBeInTheDocument();
    expect(screen.getByText("Legs 1–2")).toBeInTheDocument();
  });

  it("profit summary", () => {
    render(<StrategyTab data={greeksFixture} isLoading={false} error={undefined} />);
    const summary = screen.getByTestId("strategy-summary");
    expect(summary.textContent).toContain("Net credit");
    expect(summary.textContent).toContain("Breakeven");
    expect(summary.textContent).toContain("Max loss unlimited");
  });

  it("payoff toggle hides summary, shows caption", () => {
    render(<StrategyTab data={greeksFixture} isLoading={false} error={undefined} />);
    fireEvent.click(screen.getByRole("button", { name: "Payoff" }));
    expect(screen.queryByTestId("strategy-summary")).not.toBeInTheDocument();
    expect(
      screen.getByText("Payoff at expiry, premiums not included"),
    ).toBeInTheDocument();
  });

  it("empty book message", () => {
    render(
      <StrategyTab
        data={{
          ...greeksFixture,
          strategy: {
            ...greeksFixture.strategy,
            legs_profit: [],
            legs_payoff: [],
            cum_profit: [],
            cum_payoff: [],
          },
        }}
        isLoading={false}
        error={undefined}
      />,
    );
    expect(screen.getByText("Add a leg to see the strategy")).toBeInTheDocument();
  });

  it("shows error message", () => {
    render(
      <StrategyTab
        data={undefined}
        isLoading={false}
        error={{
          isAxiosError: true,
          message: "x",
          response: { data: { detail: "No option legs" } },
        }}
      />,
    );
    expect(screen.getByText("No option legs")).toBeInTheDocument();
  });

  it("main chart hides Plotly legend, keeps spot line", () => {
    __plots.length = 0;
    render(<StrategyTab data={greeksFixture} isLoading={false} error={undefined} />);
    const main = __plots.find((p) => p.data.some((t: any) => t.name === "Total"));
    expect(main?.layout?.showlegend).toBe(false);
    expect(main?.layout?.shapes.filter((sh: any) => sh.type === "line")).toHaveLength(1);
  });

  const mainNames = () => {
    const main = document.querySelector('[data-testid="strategy-chart"] [data-testid="plot"]');
    return (main?.getAttribute("data-names") ?? "").split("|");
  };
  const mainPlot = () => __plots.filter((p) => p.layout?.shapes).at(-1);
  const renderTab = (data = greeksFixture) => {
    __plots.length = 0;
    return render(<StrategyTab data={data} isLoading={false} error={undefined} />);
  };
  const withStrategy = (patch: object) => ({ ...greeksFixture, strategy: { ...greeksFixture.strategy, ...patch } });

  it("Today trace in profit mode", () => {
    renderTab();
    expect(mainNames()).toContain("Today");
    const today = mainPlot()?.data.find((t: any) => t.name === "Today");
    expect(today.y).toEqual(greeksFixture.strategy.today);
    expect(today.line.width).toBeLessThan(mainPlot()?.data.find((t: any) => t.name === "Total").line.width);
    expect(today.line.dash).toBeUndefined();
  });

  it("later trace only when later_days > 0, named In N days", () => {
    const { unmount } = renderTab();
    expect(mainNames().some((n) => n.startsWith("In "))).toBe(false);
    unmount();
    useOptionsStore.getState().setGreeksView({ later_days: 5 });
    renderTab();
    expect(mainNames()).toContain("In 5 days");
    expect(mainPlot()?.data.find((t: any) => t.name === "In 5 days").y).toEqual(greeksFixture.strategy.later);
  });

  it("payoff mode hides Today, later, controls and odds", () => {
    useOptionsStore.getState().setGreeksView({ later_days: 5 });
    renderTab();
    fireEvent.click(screen.getByRole("button", { name: "Payoff" }));
    expect(mainNames()).not.toContain("Today");
    expect(mainNames()).not.toContain("In 5 days");
    expect(screen.queryByTestId("strategy-later-days")).not.toBeInTheDocument();
    expect(screen.queryByTestId("strategy-vol-shift")).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain("Model odds");
    expect(mainPlot()?.layout?.shapes.some((sh: any) => sh.type === "rect")).toBe(false);
  });

  it("Days forward and Vol shift write greeksView", () => {
    renderTab();
    const days = screen.getByTestId("strategy-later-days").querySelector("input")!;
    fireEvent.change(days, { target: { value: "7" } });
    expect(useOptionsStore.getState().greeksView.later_days).toBe(7);
    fireEvent.change(days, { target: { value: "-1" } });
    expect(useOptionsStore.getState().greeksView.later_days).toBe(7);
    const vol = screen.getByTestId("strategy-vol-shift").querySelector("input")!;
    fireEvent.change(vol, { target: { value: "-12.5" } });
    expect(useOptionsStore.getState().greeksView.scenario_vol_pts).toBe(-12.5);
    fireEvent.change(vol, { target: { value: "101" } });
    expect(useOptionsStore.getState().greeksView.scenario_vol_pts).toBe(-12.5);
  });

  it("summary shows model odds and expected move", () => {
    renderTab();
    expect(screen.getByTestId("strategy-summary").textContent).toContain(
      "Model odds of profit 57% · Expected move ±$60.10 in 30 days",
    );
  });

  it("no odds text when pop is null", () => {
    renderTab(withStrategy({ pop: null, expected_move: null, expected_low: null, expected_high: null, horizon_days: null }) as any);
    expect(screen.getByTestId("strategy-summary").textContent).not.toContain("Model odds");
  });

  it("expected-move band drawn from expected_low to expected_high", () => {
    renderTab();
    const band = mainPlot()?.layout?.shapes.find((sh: any) => sh.type === "rect");
    expect(band.x0).toBe(greeksFixture.strategy.expected_low);
    expect(band.x1).toBe(greeksFixture.strategy.expected_high);
    expect(band.yref).toBe("paper");
  });

  it("no band when they are null", () => {
    renderTab(withStrategy({ expected_low: null, expected_high: null }) as any);
    expect(mainPlot()?.layout?.shapes.some((sh: any) => sh.type === "rect")).toBe(false);
  });
});
