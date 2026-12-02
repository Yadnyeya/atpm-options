import type { ReactElement } from "react";
import PlotlyPlot from "react-plotly.js";
import { plotAxis, plotConfig, plotLayout } from "../charts/chartKit";

interface PlotProps {
  data: Plotly.Data[];
  layout?: Partial<Plotly.Layout>;
  height?: number;
  filename?: string;
}

/** Plotly wrapper in Main's chart style (axes included, so grids are never Plotly's white). Only per-chart specifics go in. */
export default function Plot({
  data,
  layout,
  height,
  filename,
}: PlotProps): ReactElement {
  return (
    <PlotlyPlot
      data={data}
      layout={plotLayout({
        height: height ?? 320,
        ...(layout ?? {}),
        xaxis: plotAxis(layout?.xaxis),
        yaxis: plotAxis(layout?.yaxis),
      })}
      config={plotConfig(filename)}
      useResizeHandler
      style={{ width: "100%" }}
    />
  );
}
