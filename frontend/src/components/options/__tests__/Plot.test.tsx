import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const plotly = vi.hoisted(() => vi.fn((_props: { layout: Plotly.Layout }) => null));
vi.mock("react-plotly.js", () => ({ default: plotly }));

import Plot from "../Plot";
import { color } from "../../../theme/tokens";

describe("Plot", () => {
  it("styles both axes even when the caller passes none, and keeps caller axis settings", () => {
    render(<Plot data={[]} />);
    const bare = plotly.mock.calls[0][0].layout;
    expect(bare.xaxis?.gridcolor).toBe(color.chart.grid);
    expect(bare.yaxis?.gridcolor).toBe(color.chart.grid);

    render(<Plot data={[]} layout={{ yaxis: { title: { text: "Spot" } } }} />);
    const own = plotly.mock.calls[1][0].layout;
    expect(own.yaxis?.gridcolor).toBe(color.chart.grid);
    expect(own.yaxis?.title).toEqual({ text: "Spot" });
  });
});
