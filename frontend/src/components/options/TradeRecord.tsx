import { Fragment, useState, type ReactElement } from "react";
import { Alert, Box, Button, MenuItem, Select, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from "@mui/material";
import { ChartEmpty } from "../charts/chartKit";
import { color } from "../../theme/tokens";
import { fmtDecPct, fmtNum, fmtStrike, fmtUsd } from "../../utils/format";
import { errorMessage } from "../../services/optionsService";
import { useReplay } from "../../hooks/useOptionsQuery";
import { useOptionsStore } from "../../stores/optionsStore";
import type { TradeRow } from "../../types/options";

const fmtQty = (v: number) => fmtNum(v, Number.isInteger(v) ? 0 : 4);

/** Compact cells (11 px type, small padding); headers and the `wrap` columns break onto two lines. */
const COMPACT_CELLS = { "& .MuiTableCell-root": { fontSize: 11, padding: "6px 4px" } };

/** Cash and P&L: whole dollars from 10,000 up so 6 to 7 digit amounts stay narrow; the CSV keeps the raw number. */
const fmtCash = (v: number) => fmtUsd(v, Math.abs(v) >= 10_000 ? 0 : 2);

/** The CSV's 16 columns (D96): header and cell, headers plain ASCII for a spreadsheet. The CSV carries the rows' numbers as given. */
const CSV_COLUMNS: { head: string; csv: (t: TradeRow) => string | number | null }[] = [
  { head: "Date", csv: (t) => t.date },
  { head: "Action", csv: (t) => t.action },
  { head: "Leg", csv: (t) => (t.leg_index === null ? null : t.leg_index + 1) },
  { head: "Kind", csv: (t) => t.kind },
  { head: "Strike", csv: (t) => t.strike },
  { head: "Expiry", csv: (t) => t.expiry },
  { head: "Qty", csv: (t) => t.qty },
  { head: "Spot", csv: (t) => t.spot },
  { head: "Price", csv: (t) => t.price },
  { head: "Volatility", csv: (t) => t.vol },
  { head: "Delta", csv: (t) => t.delta },
  { head: "Cash", csv: (t) => t.cash },
  { head: "Fee", csv: (t) => t.fee },
  { head: "Shares after", csv: (t) => t.shares_after },
  { head: "Net delta after", csv: (t) => t.net_delta_after },
  { head: "Cum PnL", csv: (t) => t.cum_pnl },
];

/** The table's 10 columns (D108, D112); the rest of a row is in its detail line. */
const TABLE_COLUMNS: { head: string; wrap?: boolean; cell: (t: TradeRow) => string }[] = [
  { head: "Date", cell: (t) => t.date },
  { head: "Action", wrap: true, cell: (t) => t.label ?? (t.kind === "underlying" ? t.action : t.action.replace("option", t.kind)) },
  { head: "Contract", cell: (t) => (t.strike === null ? "—" : `${fmtStrike(t.strike)} · ${t.expiry}`) },
  { head: "Qty", cell: (t) => fmtQty(t.qty) },
  { head: "Spot", cell: (t) => fmtNum(t.spot, 2) },
  { head: "Price", cell: (t) => fmtNum(t.price, 2) },
  { head: "Cash $", cell: (t) => fmtCash(t.cash) },
  { head: "Shares held", cell: (t) => fmtNum(t.shares_after, 2) },
  { head: "Net Δ after", cell: (t) => fmtNum(t.net_delta_after, 2) },
  { head: "Cum. P&L", cell: (t) => (t.cum_pnl === null ? "—" : fmtCash(t.cum_pnl)) },
];

/** The detail line under a clicked row; null parts are left out. */
const detailText = (t: TradeRow): string =>
  [
    t.leg_index === null ? null : `Leg ${t.leg_index + 1}`,
    t.vol === null ? null : `σ ${fmtDecPct(t.vol)}`,
    t.delta === null ? null : `Delta ${fmtNum(t.delta, 3)}`,
    `Fee ${fmtUsd(t.fee, 2)}`,
  ].filter((p) => p !== null).join(" · ");

function toCsv(rows: TradeRow[]): string {
  const lines = rows.map((t) => CSV_COLUMNS.map((c) => c.csv(t) ?? "").join(","));
  return [CSV_COLUMNS.map((c) => c.head).join(","), ...lines].join("\n") + "\n";
}

/**
 * Trade record (D96): every option bought or settled and every hedge trade of the hedged backtest, from the
 * replay response. A year filter, a CSV of all rows, and the line that ties the rows to the engine's equity.
 */
export default function TradeRecord(): ReactElement {
  const q = useReplay(true);
  const ticker = useOptionsStore((s) => s.settings?.market.ticker ?? "");
  const start = useOptionsStore((s) => s.settings?.replay.start);
  const [pickedYear, setPickedYear] = useState<number | null>(null);
  const [open, setOpen] = useState<Set<number>>(new Set());   // rows of the shown year whose detail line is open

  if (!start) {
    return <ChartEmpty>Pick a start date to run the backtest.</ChartEmpty>;
  }
  if (q.error) {
    return <Alert severity="error">{errorMessage(q.error)}</Alert>;
  }
  const d = q.data;
  if (!d) {
    return <ChartEmpty>Running replay…</ChartEmpty>;
  }
  if (d.trades.length === 0) {
    return <ChartEmpty>No trades in this window.</ChartEmpty>;
  }

  const years = [...new Set(d.trades.map((t) => Number(t.date.slice(0, 4))))].sort((a, b) => a - b);
  const year = pickedYear !== null && years.includes(pickedYear) ? pickedYear : years[years.length - 1];
  const rows = d.trades.filter((t) => Number(t.date.slice(0, 4)) === year);
  const c = d.trade_check;

  const download = () => {
    const url = URL.createObjectURL(new Blob([toCsv(d.trades)], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `trades-${ticker}-${d.effective_start}-${d.end}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 2, flexWrap: "wrap" }}>
        <Select size="small" data-testid="trades-year" aria-label="year" value={year} onChange={(e) => {
            setPickedYear(Number(e.target.value));
            setOpen(new Set());
          }}>
          {years.map((y) => (
            <MenuItem key={y} value={y}>
              {y}
            </MenuItem>
          ))}
        </Select>
        <Button size="small" variant="outlined" data-testid="trades-csv" onClick={download}>
          Download CSV
        </Button>
      </Box>
      <TableContainer sx={{ maxHeight: 420 }}>
        <Table stickyHeader size="small" data-testid="trades-table" sx={COMPACT_CELLS}>
          <TableHead>
            <TableRow>
              {TABLE_COLUMNS.map((col) => (
                <TableCell key={col.head} sx={{ color: color.text.muted, lineHeight: 1.2, verticalAlign: "bottom" }}>
                  {col.head}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((t, i) => (
              <Fragment key={i}>
                <TableRow
                  data-testid="trade-row"
                  hover
                  sx={{ cursor: "pointer" }}
                  onClick={() => setOpen((o) => (o.has(i) ? new Set([...o].filter((k) => k !== i)) : new Set(o).add(i)))}
                >
                  {TABLE_COLUMNS.map((col, j) => (
                    <TableCell key={col.head} sx={{ color: color.text.primary, whiteSpace: col.wrap ? "normal" : "nowrap" }}>
                      {j === 0 && <span aria-hidden>{open.has(i) ? "▾ " : "▸ "}</span>}
                      {col.cell(t)}
                    </TableCell>
                  ))}
                </TableRow>
                {open.has(i) && (
                  <TableRow data-testid="trade-detail">
                    <TableCell colSpan={TABLE_COLUMNS.length} sx={{ color: color.text.muted, fontSize: 11 }}>
                      {detailText(t)}
                    </TableCell>
                  </TableRow>
                )}
              </Fragment>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      <Typography variant="caption" data-testid="trades-check" sx={{ color: color.text.muted }}>
        {`Check: cash ${fmtUsd(c.cash_sum, 2)} − fees ${fmtUsd(c.fees_sum, 2)} + interest ${fmtUsd(c.interest_sum, 2)} + dividends ${fmtUsd(c.dividends_sum, 2)} + open positions ${fmtUsd(c.final_positions_value, 2)} + capital ${fmtUsd(c.capital, 2)} = ${fmtUsd(c.final_equity, 2)}; engine equity ${fmtUsd(c.engine_equity, 2)} (difference ${fmtUsd(c.difference, 2)}).`}
      </Typography>
    </Box>
  );
}
