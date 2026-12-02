/**
 * Strategy tab (T32). Shows how the book's payoff forms leg by leg: a main
 * chart (profit or payoff) plus one small build-up chart per leg. Display only:
 * no math — the data comes from greeks.data.strategy. See 01-architecture §6.
 */
import { useState } from "react";
import {
  Alert,
  Box,
  TextField,
  Typography,
  ToggleButton,
  ToggleButtonGroup,
} from "@mui/material";
import { fmtDecPct, fmtNum, fmtStrike, fmtUsd } from "../../utils/format";
import { useOptionsStore } from "../../stores/optionsStore";
import type { GreeksResult, Leg, StrategyProfile } from "../../types/options";
import Plot from "./Plot";
import { ChartPanel, ChartEmpty } from "../charts/chartKit";
import { plotLayout, plotAxis } from "../charts/chartKit";
import { color } from "../../theme/tokens";
import { errorMessage } from "../../services/optionsService";

type StrategyMode = "profit" | "payoff";

/** Summary line: net debit/credit, breakevens, max profit, max loss. Also shown on the Risk page. */
export function strategySummary(s: StrategyProfile): string {
  const premiumLabel =
    s.net_premium > 0
      ? `Net debit ${fmtUsd(Math.abs(s.net_premium))}`
      : s.net_premium < 0
        ? `Net credit ${fmtUsd(Math.abs(s.net_premium))}`
        : "Net premium $0";
  const breakevenText =
    s.breakevens.length === 0
      ? "Breakeven none"
      : `Breakeven ${s.breakevens.map((b: number) => fmtNum(b, 2)).join(" / ")}`;
  const maxProfitText = s.max_profit == null ? "unlimited" : fmtUsd(s.max_profit);
  const maxLossText = s.max_loss == null ? "unlimited" : fmtUsd(s.max_loss);
  return `${premiumLabel} · ${breakevenText} · Max profit ${maxProfitText} · Max loss ${maxLossText}`;
}

export interface StrategyTabProps { data?: GreeksResult; isLoading: boolean; error: unknown }

/** Dashed thin per-leg trace, coloured from the ordered series palette. */
export function legTrace(x: number[], y: number[], name: string, ci: number): Plotly.Data {
  return {
    x,
    y,
    name,
    type: "scatter",
    mode: "lines",
    line: { color: color.series[ci % color.series.length], dash: "dash", width: 1 },
  } as Plotly.Data;
}

/** Solid scenario trace (Today / later): thicker than a leg line, thinner than Total. */
export function scenarioTrace(x: number[], y: number[], name: string, ci: number): Plotly.Data {
  return {
    x,
    y,
    name,
    type: "scatter",
    mode: "lines",
    line: { color: color.series[ci % color.series.length], width: 2 },
  } as Plotly.Data;
}

/** Bold cumulative trace. */
export function totalTrace(x: number[], y: number[], ci: number, name = "Total"): Plotly.Data {
  return {
    x,
    y,
    name,
    type: "scatter",
    mode: "lines",
    line: { color: color.series[ci % color.series.length], width: 3 },
  } as Plotly.Data;
}

/** Spot vertical line. */
export function spotShape(spot: number): Partial<Plotly.Shape> {
  return {
    type: "line",
    x0: spot,
    x1: spot,
    yref: "paper",
    y0: 0,
    y1: 1,
    line: { color: color.text.muted, dash: "dash" },
  };
}

/** Expected-move band from the backend's low/high, full chart height. */
function bandShape(low: number, high: number): Partial<Plotly.Shape> {
  return {
    type: "rect",
    x0: low,
    x1: high,
    yref: "paper",
    y0: 0,
    y1: 1,
    fillcolor: color.brand.violet,
    opacity: 0.12,
    line: { width: 0 },
    layer: "below",
  };
}

/** Number box that keeps its own text and writes the store only when the text is valid. */
function NumBox({ label, testId, value, parse, onValid, width }: {
  label: string;
  testId: string;
  value: number;
  parse: (t: string) => number | null;
  onValid: (n: number) => void;
  width: number;
}) {
  const [text, setText] = useState(String(value));
  return (
    <TextField
      type="number"
      size="small"
      label={label}
      value={text}
      error={parse(text) === null}
      data-testid={testId}
      sx={{ width }}
      onChange={(e) => {
        setText(e.target.value);
        const n = parse(e.target.value);
        if (n !== null) onValid(n);
      }}
    />
  );
}

const parseDays = (t: string) => (t.trim() !== "" && Number.isInteger(Number(t)) && Number(t) >= 0 ? Number(t) : null);
const parseVol = (t: string) => (t.trim() !== "" && Number(t) >= -50 && Number(t) <= 100 ? Number(t) : null);

/** Leg label from the store's book legs: underlying has no strike. */
function legLabel(bookLegs: Leg[], i: number): string {
  const leg = bookLegs[i];
  if (!leg) return `Leg ${i + 1}`;
  if (leg.kind === "underlying") return `Leg ${i + 1}: ${leg.qty} underlying`;
  return `Leg ${i + 1}: ${leg.qty} ${leg.kind} ${leg.strike_mode === "pct" ? `${leg.strike}% of spot` : fmtStrike(leg.strike)}`;
}

export default function StrategyTab({ data, isLoading, error }: StrategyTabProps) {
  const book = useOptionsStore((s) => s.book);
  const greeksView = useOptionsStore((s) => s.greeksView);
  const setGreeksView = useOptionsStore((s) => s.setGreeksView);
  const [mode, setMode] = useState<StrategyMode>("profit");
  const hasData = !!data;

  if (error) {
    return <Alert severity="error">{errorMessage(error)}</Alert>;
  }
  if (isLoading && !data) {
    return (
      <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
        {["", "", ""].map((_, i) => (
          <ChartEmpty key={i}>Calculating…</ChartEmpty>
        ))}
      </Box>
    );
  }
  if (hasData && data!.strategy.legs_profit.length === 0) {
    return <ChartEmpty>Add a leg to see the strategy</ChartEmpty>;
  }
  if (!data) return null;

  const { strategy, spot } = data;
  const legs = mode === "profit" ? strategy.legs_profit : strategy.legs_payoff;
  const cum = mode === "profit" ? strategy.cum_profit : strategy.cum_payoff;
  const x = strategy.x;
  const n = legs.length;
  const axisY = mode === "profit" ? "Profit $" : "Payoff $";
  const profit = mode === "profit";
  const laterDays = greeksView.later_days;
  const hasBand = profit && strategy.expected_low != null && strategy.expected_high != null;
  const shapes = [
    spotShape(spot),
    ...(hasBand ? [bandShape(strategy.expected_low!, strategy.expected_high!)] : []),
  ];

  /** Main chart traces: dashed per-leg lines, bold Total, then Today / later in profit mode. */
  const mainData = legs.map((y, i) => legTrace(x, y, legLabel(book.legs, i), i)).concat(
    totalTrace(x, cum[cum.length - 1], n),
    ...(profit ? [scenarioTrace(x, strategy.today, "Today", n + 1)] : []),
    ...(profit && laterDays > 0 ? [scenarioTrace(x, strategy.later, `In ${laterDays} days`, n + 2)] : []),
  );

  /** One build-up chart per leg: leg k dashed, cumulative row k bold. */
  const buildup = legs.map((yLeg, k) => ({
    k,
    traces: [
      legTrace(x, yLeg, "", k),
      totalTrace(x, cum[k], k),
    ],
  }));

  const oddsText =
    strategy.pop == null
      ? ""
      : ` · Model odds of profit ${fmtDecPct(strategy.pop, 0)} · Expected move ±${fmtUsd(strategy.expected_move, 2)} in ${strategy.horizon_days} days`;
  const summary = `${strategySummary(strategy)}${oddsText}`;

  return (
    <Box>
      {/* Mode toggle */}
      <ToggleButtonGroup
        size="small"
        exclusive
        value={mode}
        onChange={(_e, v) => v && setMode(v)}
        data-testid="strategy-mode"
        sx={{ mb: 2 }}
      >
        <ToggleButton value="profit">Profit</ToggleButton>
        <ToggleButton value="payoff">Payoff</ToggleButton>
      </ToggleButtonGroup>

      {/* Scenario controls (profit mode only) */}
      {profit && (
        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2, mb: 2, alignItems: "flex-end" }}>
          <NumBox
            label="Days forward"
            testId="strategy-later-days"
            value={laterDays}
            parse={parseDays}
            onValid={(n) => setGreeksView({ later_days: n })}
            width={140}
          />
          <NumBox
            label="Vol shift (pts)"
            testId="strategy-vol-shift"
            value={greeksView.scenario_vol_pts}
            parse={parseVol}
            onValid={(n) => setGreeksView({ scenario_vol_pts: n })}
            width={140}
          />
        </Box>
      )}

      {/* Profit summary, or payoff caption instead */}
      {mode === "profit" ? (
        <Typography variant="body1" data-testid="strategy-summary" sx={{ mb: 2 }}>
          {summary}
        </Typography>
      ) : (
        <Typography variant="caption" sx={{ display: "block", color: color.text.muted, mb: 2 }}>
          Payoff at expiry, premiums not included
        </Typography>
      )}

      {/* Main chart */}
      <Box data-testid="strategy-chart">
      <ChartPanel
        title={mode === "profit" ? "Strategy" : "Payoff"}
        legend={[
          ...book.legs.map((_, i) => ({ label: legLabel(book.legs, i), color: color.series[i % color.series.length] })),
          { label: "Total", color: color.series[n % color.series.length] },
          ...(profit ? [{ label: "Today", color: color.series[(n + 1) % color.series.length] }] : []),
          ...(profit && laterDays > 0
            ? [{ label: `In ${laterDays} days`, color: color.series[(n + 2) % color.series.length] }]
            : []),
        ]}
      >
        <Plot
          data={mainData}
          layout={{
            ...plotLayout({ height: 320 }),
            showlegend: false,
            shapes,
            xaxis: { ...plotAxis(), title: { text: "Spot at expiry" } },
            yaxis: { ...plotAxis(), title: { text: axisY } },
          }}
        />
      </ChartPanel>
      </Box>

      {/* Build-up: one small chart per leg */}
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))",
          gap: 2,
          mt: 2,
          minHeight: 220,
        }}
      >
        {buildup.map(({ k, traces }) => (
          <Box key={k} data-testid={`buildup-${k}`}>
          <ChartPanel title={k === 0 ? "Leg 1" : `Legs 1–${k + 1}`}>
            <Plot
              data={traces}
              layout={{
                ...plotLayout({ height: 220 }),
                xaxis: { ...plotAxis(), title: { text: "Spot at expiry" } },
                yaxis: { ...plotAxis(), title: { text: axisY } },
              }}
            />
          </ChartPanel>
          </Box>
        ))}
      </Box>
    </Box>
  );
}
