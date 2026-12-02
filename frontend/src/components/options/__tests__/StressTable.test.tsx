import { fireEvent, render, screen, within } from "@testing-library/react";
import { vi } from "vitest";

vi.mock("../../../hooks/useOptionsQuery", () => ({
  useReplay: () => ({ data: replayFixture, isLoading: false, isError: false, error: null }),
}));

import StressTable from "../StressTable";
import { useOptionsStore } from "../../../stores/optionsStore";
import { metaFixture, replayFixture } from "../../../test/fixtures";

const scenarios = () => useOptionsStore.getState().settings?.stress.scenarios;
const box = (kind: "spot" | "vol" | "days", name: string) => screen.getByLabelText(`stress ${kind} ${name}`) as HTMLInputElement;

describe("StressTable", () => {
  beforeEach(() => {
    useOptionsStore.getState().initFromMeta(metaFixture);
    useOptionsStore.getState().setSettings("replay.start", "2020-07-01");
  });

  it("stress table reads the replay", () => {
    render(<StressTable />);
    expect(screen.getAllByTestId("stress-row")).toHaveLength(replayFixture.stress.length);
    expect(screen.getByTestId("stress-caption")).toHaveTextContent(
      "Instant shocks on the backtest's position on its last day; hedged keeps the hedge it actually held.",
    );
  });

  it("stress position line shows the end legs and hedge", () => {
    render(<StressTable />);
    expect(screen.getByTestId("stress-position")).toHaveTextContent(
      "Position on Jul 8, 2020: 1 call 10,300 exp Jul 31, 2020 (23d left), 100 underlying; hedge -11 units; spot 10,492; σ 29.0%",
    );
  });

  it("stress table asks for a start date without one", () => {
    useOptionsStore.getState().setSettings("replay.start", null);
    render(<StressTable />);
    expect(screen.getByText("Pick a start date to run the backtest.")).toBeInTheDocument();
    expect(screen.queryByTestId("stress-table")).toBeNull();
  });

  it("stress table renders one row per scenario", () => {
    render(<StressTable />);
    const heads = within(screen.getByTestId("stress-table")).getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toEqual(["Scenario", "Spot move (%)", "Vol move (pts)", "Days", "Spot after", "P&L unhedged ($)", "P&L hedged ($)"]);
    const rows = screen.getAllByTestId("stress-row");
    expect(rows).toHaveLength(3);
    const cells = (r: HTMLElement) => within(r).getAllByRole("cell").map((c) => c.textContent?.replace(/​/g, ""));
    expect(cells(rows[0])[0]).toBe("2022 bear");
    expect(cells(rows[0]).slice(4)).toEqual(["18,900", "-$1,520", "$310"]);
    expect(box("spot", "2022 bear").value).toBe("-18");
    expect(box("vol", "2022 bear").value).toBe("12");
    expect(box("days", "2022 bear").value).toBe("5");
  });

  it("stress caption names the crash data source", () => {
    render(<StressTable />);
    expect(screen.getByTestId("stress-caption")).toHaveTextContent(
      "Crash rows are the Nasdaq-100 and VXN (VIX before 2001) moves over each window, applied to this ticker as one instant shock.",
    );
  });

  it("editing a stress spot move writes stress scenarios", () => {
    render(<StressTable />);
    expect(scenarios()).toBeNull();
    fireEvent.change(box("spot", "2022 bear"), { target: { value: "-25" } });
    expect(scenarios()).toEqual([
      { name: "2022 bear", spot_pct: -25, vol_pts: 12, days: 5 },
      metaFixture.stress_defaults[1],
      metaFixture.stress_defaults[2],
    ]);
    fireEvent.change(box("days", "Custom"), { target: { value: "0" } });
    fireEvent.change(box("vol", "Apr 2025 sell-off"), { target: { value: "8.5" } });
    expect(scenarios()?.map((s) => [s.spot_pct, s.vol_pts, s.days])).toEqual([[-25, 12, 5], [-12, 8.5, 3], [-10, 15, 0]]);
  });

  it("reset scenarios clears the override", () => {
    render(<StressTable />);
    fireEvent.change(box("spot", "Custom"), { target: { value: "-5" } });
    expect(scenarios()).not.toBeNull();
    fireEvent.click(screen.getByTestId("stress-reset"));
    expect(scenarios()).toBeNull();
    expect(screen.getByTestId("stress-reset")).toHaveTextContent("Reset scenarios");
  });

  it("invalid stress input is not saved", () => {
    render(<StressTable />);
    for (const [kind, bad] of [["spot", ""], ["spot", "abc"], ["vol", ""], ["days", "-1"], ["days", "1.5"]] as const) {
      fireEvent.change(box(kind, "Custom"), { target: { value: bad } });
      expect(box(kind, "Custom")).toHaveAttribute("aria-invalid", "true");
      expect(scenarios()).toBeNull();
    }
    fireEvent.change(box("days", "Custom"), { target: { value: "2" } });
    expect(box("days", "Custom")).not.toHaveAttribute("aria-invalid", "true");
    expect(scenarios()?.[2].days).toBe(2);
  });
});
