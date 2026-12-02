import { useState, type ReactElement } from "react";
import { Alert, Box, MenuItem, Select, Table, TableBody, TableCell, TableHead, TableRow, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import { ChartEmpty, ChartPanel } from "../charts/chartKit";
import Plot from "./Plot";
import { color } from "../../theme/tokens";
import { useOptionsStore } from "../../stores/optionsStore";
import { DateInput, Row } from "./SettingsRail";
import { fmtDate, fmtNum, fmtUsd } from "../../utils/format";
import { plotAxis, plotLayout } from "../charts/chartKit";
import { legTrace, scenarioTrace, spotShape, totalTrace } from "./StrategyTab";
import { errorMessage } from "../../services/optionsService";
import { useReplay } from "../../hooks/useOptionsQuery";
import type { RunStats } from "../../types/options";

/** Stat grid rows. One per RunStats field: label, key, formatter. */
interface StatRow {
  label: string;
  key: keyof RunStats;
  fmt: (v: number | undefined) => string;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const STAT_ROWS: StatRow[] = [
  { label: "Total P&L", key: "total_pnl", fmt: fmtUsd },
  { label: "P&L std (ann.)", key: "pnl_std_ann", fmt: fmtUsd },
  { label: "Max drawdown $", key: "max_drawdown_usd", fmt: fmtUsd },
  { label: "Hedge trades", key: "n_hedge_trades", fmt: (v) => fmtNum(v, 0) },
  { label: "Total costs", key: "total_costs", fmt: fmtUsd },
];

/** Start and End of the backtest (D100), limited to the ticker's data, with the data range under them. */
function ReplayDates(): ReactElement {
  const meta = useOptionsStore((s) => s.meta);
  const replay = useOptionsStore((s) => s.settings?.replay);
  const first = meta?.first_date ?? "";
  const last = meta?.last_date ?? "";
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
      <Box sx={{ display: "flex", gap: 3, flexWrap: "wrap" }}>
        <Box sx={{ flex: "1 1 220px", minWidth: 0 }}>
          <Row label="Start" control={<DateInput path="replay.start" value={replay?.start ?? ""} min={first} max={last} placeholder="" testId="replay-start" />} />
        </Box>
        <Box sx={{ flex: "1 1 220px", minWidth: 0 }}>
          <Row label="End" control={<DateInput path="replay.end" value={replay?.end ?? ""} min={first} max={last} placeholder={last} helper={`Latest: ${last}`} testId="replay-end" />} />
        </Box>
      </Box>
      <Typography variant="body2" data-testid="replay-data-range" sx={{ color: color.text.muted }}>
        Data: {first} to {last}
      </Typography>
    </Box>
  );
}

/** Delta hedge section body: the date pickers on top, then the replay once a start is picked (D100). */
export default function HedgeReplayTab(): ReactElement {
  const start = useOptionsStore((s) => s.settings?.replay.start);
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <ReplayDates />
      {start ? (
        <HedgeBody />
      ) : (
        <Box data-testid="replay-pick-start">
          <ChartEmpty>Pick a start date to run the backtest.</ChartEmpty>
        </Box>
      )}
    </Box>
  );
}

/**
 * Hedge replay body: monthly P&L bars for one year (Jan to Dec) and the stats grid.
 */
function HedgeBody(): ReactElement {
  const q = useReplay(true);
  const [book, setBook] = useState<"hedged" | "unhedged">("hedged");
  const [pickedYear, setPickedYear] = useState<number | null>(null);

  if (q.error) {
    return <Alert severity="error">{errorMessage(q.error)}</Alert>;
  }
  const d = q.data;
  if (!d) {
    return <ChartEmpty>Running replay…</ChartEmpty>;
  }

  const m = d.monthly;
  const year = pickedYear !== null && m.years.includes(pickedYear) ? pickedYear : m.years[m.years.length - 1];
  const bars = m.by_year[String(year)]?.[book === "hedged" ? "pnl_hedged" : "pnl_unhedged"] ?? [];

  const hp = d.hedge_profile;
  const names = ["Option (unhedged)", `Hedge: ${fmtNum(hp.hedge_units, 2)} units`, "Hedged at expiry", "Hedged today"];
  const profile = [
    { name: names[0], trace: legTrace(hp.x, hp.option_expiry, names[0], 0), color: color.series[0] },
    { name: names[1], trace: legTrace(hp.x, hp.hedge, names[1], 1), color: color.series[1] },
    { name: names[2], trace: totalTrace(hp.x, hp.hedged_expiry, 2, names[2]), color: color.series[2] },
    { name: names[3], trace: scenarioTrace(hp.x, hp.hedged_today, names[3], 3), color: color.series[3] },
  ];

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
      {q.data.warnings.map((w, i) => (
        <Alert key={i} severity="warning">
          {w}
        </Alert>
      ))}

      <ChartPanel title="Monthly P&L" caption="Each bar is the profit of the monthly option that expired in that month. P&L is over cash: interest on idle capital is left out.">
        {m.years.length === 0 ? (
          <Typography variant="body2" sx={{ color: color.text.muted }}>
            Needs at least one completed option cycle.
          </Typography>
        ) : (
          <>
            <Box sx={{ display: "flex", alignItems: "center", gap: 2, mb: 2, flexWrap: "wrap" }}>
              <Select
                size="small"
                data-testid="monthly-year"
                aria-label="year"
                value={year}
                onChange={(e) => setPickedYear(Number(e.target.value))}
              >
                {m.years.map((y) => (
                  <MenuItem key={y} value={y}>
                    {y}
                  </MenuItem>
                ))}
              </Select>
              <ToggleButtonGroup
                size="small"
                exclusive
                value={book}
                onChange={(_e, v) => v && setBook(v)}
                data-testid="monthly-book"
              >
                <ToggleButton value="hedged">Hedged</ToggleButton>
                <ToggleButton value="unhedged">Unhedged</ToggleButton>
              </ToggleButtonGroup>
            </Box>
            <Plot
              data={[
                {
                  type: "bar",
                  name: book === "hedged" ? "Hedged" : "Unhedged",
                  x: MONTHS,
                  y: bars,
                  hovertemplate: `%{x} ${year}: %{y:$,.0f}<extra></extra>`,
                  marker: { color: bars.map((v) => (v !== null && v < 0 ? color.semantic.loss : color.semantic.profit)) },
                },
              ]}
              layout={{
                xaxis: { type: "category", categoryorder: "array", categoryarray: MONTHS },
                yaxis: { title: { text: "P&L ($)" }, zeroline: true },
              }}
              filename="hedge-replay/monthly-pnl"
            />
          </>
        )}
      </ChartPanel>

      <ChartPanel
        title="Hedged profit"
        caption={hp.expiry ? `Backtest position on ${fmtDate(hp.as_of)} with the hedge it held; profit from that day's value, at expiry ${fmtDate(hp.expiry)}.` : undefined}
        legend={hp.x.length ? profile.map((t) => ({ label: t.name, color: t.color })) : undefined}
      >
        {hp.x.length === 0 ? (
          <ChartEmpty>No open position on the backtest's last day.</ChartEmpty>
        ) : (
          <Box data-testid="hedge-profile">
            <Plot
              data={profile.map((t) => t.trace)}
              layout={{
                ...plotLayout({ height: 320 }),
                showlegend: false,
                shapes: [spotShape(hp.spot)],
                xaxis: { ...plotAxis(), title: { text: "Spot at expiry" } },
                yaxis: { ...plotAxis(), title: { text: "Profit $" } },
              }}
              filename="hedge-replay/hedged-profit"
            />
          </Box>
        )}
      </ChartPanel>

      <ChartPanel title="Stats (over cash)">
        <Table data-testid="stats-grid" size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ color: color.text.muted }}>Metric</TableCell>
              <TableCell sx={{ color: color.text.muted, textAlign: "right" }}>Hedged</TableCell>
              <TableCell sx={{ color: color.text.muted, textAlign: "right" }}>Unhedged</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {STAT_ROWS.map((r) => (
              <TableRow
                key={r.label}
                data-testid="stat-row"
                sx={{ "&:last-child td, &:last-child th": { border: 0 } }}
              >
                <TableCell sx={{ color: color.text.primary }}>{r.label}</TableCell>
                <TableCell sx={{ color: color.text.primary, textAlign: "right" }}>
                  {r.fmt(d.stats_hedged[r.key] as number | undefined)}
                </TableCell>
                <TableCell sx={{ color: color.text.primary, textAlign: "right" }}>
                  {r.fmt(d.stats_unhedged[r.key] as number | undefined)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </ChartPanel>

    </Box>
  );
}
