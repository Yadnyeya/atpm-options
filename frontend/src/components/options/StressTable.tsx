/** Stress test table under VaR (D105): the /replay response's stress rows (D107), with each scenario's spot move, vol move and days editable.
 * The backend revalues the backtest's final position; nothing is computed here. */
import { useState } from "react";
import { Box, Button, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { useReplay } from "../../hooks/useOptionsQuery";
import { useOptionsStore } from "../../stores/optionsStore";
import type { StressLeg, StressScenario } from "../../types/options";
import { ChartEmpty, ChartPanel } from "../charts/chartKit";
import { color, pnlColor } from "../../theme/tokens";
import { fmtDate, fmtDecPct, fmtStrike, fmtUsd } from "../../utils/format";

type Field = "spot_pct" | "vol_pts" | "days";

const COLUMNS: { label: string; right?: boolean }[] = [
  { label: "Scenario" },
  { label: "Spot move (%)", right: true },
  { label: "Vol move (pts)", right: true },
  { label: "Days", right: true },
  { label: "Spot after", right: true },
  { label: "P&L unhedged ($)", right: true },
  { label: "P&L hedged ($)", right: true },
];

const INPUTS: { field: Field; aria: string; step: number }[] = [
  { field: "spot_pct", aria: "spot", step: 1 },
  { field: "vol_pts", aria: "vol", step: 1 },
  { field: "days", aria: "days", step: 1 },
];

/** A shock below -100% would price a negative spot. Days are whole and not negative. */
const valid = (field: Field, text: string): boolean => {
  const n = Number(text);
  if (text.trim() === "" || !Number.isFinite(n)) return false;
  if (field === "days") return Number.isInteger(n) && n >= 0;
  return field === "spot_pct" ? n > -100 : true;
};

const legText = (l: StressLeg): string =>
  l.kind === "underlying"
    ? `${fmtStrike(l.qty)} underlying`
    : `${fmtStrike(l.qty)} ${l.kind} ${fmtStrike(l.strike)} exp ${fmtDate(l.expiry ?? "")} (${l.days_left}d left)`;

export default function StressTable() {
  const q = useReplay(true);
  const started = useOptionsStore((s) => s.settings?.replay.start != null);
  const meta = useOptionsStore((s) => s.meta);
  const saved = useOptionsStore((s) => s.settings?.stress.scenarios ?? null);
  const setSettings = useOptionsStore((s) => s.setSettings);
  // Text in a box that was not saved (invalid), by "row:field". A saved edit drops it.
  const [typed, setTyped] = useState<Record<string, string>>({});

  if (!started) return <ChartEmpty>Pick a start date to run the backtest.</ChartEmpty>;
  const rows = q.data?.stress;
  const pos = q.data?.stress_position;
  if (!rows || !pos) return null;

  // The first edit copies the defaults; later edits change the saved list.
  const list: StressScenario[] = saved ?? meta?.stress_defaults ?? rows;

  const edit = (i: number, field: Field, text: string) => {
    const key = `${i}:${field}`;
    if (!valid(field, text)) {
      setTyped((t) => ({ ...t, [key]: text }));
      return;
    }
    setTyped(({ [key]: _drop, ...rest }) => rest);
    setSettings("stress.scenarios", list.map((s, j) => (j === i ? { ...s, [field]: Number(text) } : s)));
  };

  const reset = () => {
    setTyped({});
    setSettings("stress.scenarios", null);
  };

  return (
    <ChartPanel>
      <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
        <Typography variant="body2" data-testid="stress-position" sx={{ color: color.text.primary }}>
          {`Position on ${fmtDate(pos.date)}: ${pos.legs.length ? pos.legs.map(legText).join(", ") : "no open legs"}; `
            + `hedge ${fmtStrike(pos.hedge_units)} units; spot ${fmtStrike(pos.spot)}; σ ${fmtDecPct(pos.sigma)}`}
        </Typography>
        <Table size="small" data-testid="stress-table" sx={{ "& th, & td": { px: 1 } }}>
          <TableHead>
            <TableRow>
              {COLUMNS.map((c) => (
                <TableCell key={c.label} sx={{ color: color.text.muted, textAlign: c.right ? "right" : "left" }}>
                  {c.label}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((r, i) => (
              <TableRow key={`${i}::${r.name}`} data-testid="stress-row">
                <TableCell sx={{ color: color.text.primary }}>{r.name}</TableCell>
                {INPUTS.map(({ field, aria, step }) => {
                  const key = `${i}:${field}`;
                  const bad = typed[key] !== undefined;
                  return (
                    <TableCell key={field} sx={{ textAlign: "right" }}>
                      <TextField
                        type="number"
                        size="small"
                        value={typed[key] ?? String((list[i] ?? r)[field])}
                        error={bad}
                        onChange={(e) => edit(i, field, e.target.value)}
                        slotProps={{ htmlInput: { "aria-label": `stress ${aria} ${r.name}`, step, "aria-invalid": bad ? "true" : undefined } }}
                        sx={{ width: 84 }}
                      />
                    </TableCell>
                  );
                })}
                <TableCell sx={{ color: color.text.primary, textAlign: "right" }}>{fmtStrike(r.spot_after)}</TableCell>
                <TableCell sx={{ color: pnlColor(r.pnl_unhedged), textAlign: "right" }}>{fmtUsd(r.pnl_unhedged)}</TableCell>
                <TableCell sx={{ color: pnlColor(r.pnl_hedged), textAlign: "right" }}>{fmtUsd(r.pnl_hedged)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 2, flexWrap: "wrap" }}>
          <Typography variant="caption" data-testid="stress-caption" sx={{ color: color.text.muted }}>
            Instant shocks on the backtest's position on its last day; hedged keeps the hedge it actually held.
            Crash rows are the Nasdaq-100 and VXN (VIX before 2001) moves over each window, applied to this ticker as one instant shock.
          </Typography>
          <Button size="small" data-testid="stress-reset" onClick={reset}>
            Reset scenarios
          </Button>
        </Box>
      </Box>
    </ChartPanel>
  );
}
