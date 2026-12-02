import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

vi.mock("../../../hooks/useOptionsQuery", () => ({
  useVar: () => ({ data: undefined, isLoading: true, isError: false, error: null }),
  useReplay: () => ({ data: undefined }),
}));
vi.mock("../../../components/options/HedgeReplayTab", () => ({ default: () => <div data-testid="hedge-body" /> }));
vi.mock("../../../components/options/TradeRecord", () => ({ default: () => <div data-testid="trade-body" /> }));
vi.mock("../../../components/options/VarStressTab", () => ({ default: () => <div data-testid="var-body" /> }));
vi.mock("../../../components/options/StressTable", () => ({ default: () => <div data-testid="stress-body" /> }));

import RiskPage from "../RiskPage";
import { useOptionsStore } from "../../../stores/optionsStore";
import { greeksFixture, metaFixture } from "../../../test/fixtures";

const renderPage = () =>
  render(
    <MemoryRouter initialEntries={["/risk"]}>
      <Routes>
        <Route path="/risk" element={<RiskPage data={greeksFixture} isLoading={false} error={null} />} />
      </Routes>
    </MemoryRouter>,
  );

// bar_size is the rail's fixed "Bar size: daily" text under Rebalance (T40 keeps it there), not a setting.
const paths = (rail: HTMLElement) =>
  [...new Set([...rail.querySelectorAll("[data-setting]")].map((e) => e.getAttribute("data-setting")))]
    .filter((p) => p !== "bar_size")
    .sort();

describe("RiskPage", () => {
  beforeEach(() => {
    useOptionsStore.getState().initFromMeta(metaFixture);
    useOptionsStore.getState().applyPreset("short_straddle");
  });

  it("risk page shows hedge then var", () => {
    renderPage();
    const strip = screen.getByTestId("position-strip");
    const hedgeHead = screen.getByRole("heading", { level: 2, name: "Delta hedge" });
    const hedge = screen.getByTestId("hedge-body");
    const varHead = screen.getByRole("heading", { level: 2, name: "VaR" });
    const varBody = screen.getByTestId("var-body");
    const stressHead = screen.getByRole("heading", { level: 2, name: "Stress test" });
    const stressBody = screen.getByTestId("stress-body");
    const before = (a: Node, b: Node) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect([strip, hedgeHead, hedge, varHead, varBody, stressHead, stressBody].every((n, i, all) => i === 0 || before(all[i - 1], n))).toBe(true);
    expect(paths(screen.getByTestId("hedge-rail"))).toEqual(
      [
        "hedge.mode", "hedge.target", "rebalance.trigger", "rebalance.every_n", "rebalance.unit",
        "rebalance.band_units", "costs.hedge_bp", "costs.option_pct",
        "replay.at_expiry", "replay.after_exercise",
      ].sort(),
    );
    expect(paths(screen.getByTestId("var-rail"))).toEqual(["var.horizon_days", "var.window"]);
  });

  it("trade record sits between hedge and var", () => {
    renderPage();
    const nodes = [
      screen.getByRole("heading", { level: 2, name: "Delta hedge" }),
      screen.getByTestId("hedge-body"),
      screen.getByRole("heading", { level: 2, name: "Trade record" }),
      screen.getByTestId("trade-body"),
      screen.getByRole("heading", { level: 2, name: "VaR" }),
      screen.getByTestId("var-body"),
    ];
    const before = (a: Node, b: Node) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(nodes.every((n, i) => i === 0 || before(nodes[i - 1], n))).toBe(true);
    expect(screen.queryByTestId("trades-rail")).toBeNull();
  });

  it("empty book mounts no section and shows the message", () => {
    useOptionsStore.getState().setLegs([]);
    renderPage();
    expect(screen.getByText("Risk needs a position. Add legs in Strategy first.")).toBeInTheDocument();
    expect(screen.getByText("No position yet")).toBeInTheDocument();
    expect(screen.queryByTestId("hedge-body")).toBeNull();
    expect(screen.queryByTestId("var-body")).toBeNull();
    expect(screen.queryByTestId("trade-body")).toBeNull();
    expect(screen.queryByTestId("stress-body")).toBeNull();
    expect(screen.queryByTestId("hedge-rail")).toBeNull();
  });
});
