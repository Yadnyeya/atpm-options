import { useState } from "react";
import { Alert, Box, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import { useVar } from "../../hooks/useOptionsQuery";
import { ChartPanel, ChartEmpty } from "../charts/chartKit";
import { color } from "../../theme/tokens";
import { fmtDate, fmtDecPct, fmtNum, fmtPct, fmtUsd } from "../../utils/format";
import { errorMessage } from "../../services/optionsService";
import Plot from "./Plot";
import VarExplain from "./VarExplain";

/** The two methods shown, by the name the result rows carry. */
const METHODS: { method: string; label: string }[] = [
  { method: "historical", label: "Historical" },
  { method: "delta_normal", label: "Delta-normal" },
];
const LEVELS = [0.95, 0.99];
const BOOKS = ["unhedged", "hedged"] as const;

type Book = (typeof BOOKS)[number];

const BOOK_LABEL: Record<Book, string> = { unhedged: "Unhedged", hedged: "Hedged" };

/** "95%" → "95": the level in a label like VaR95. */
const pctLabel = (level: number) => fmtDecPct(level, 0).replace("%", "");

/** VaR table (historical and delta-normal at 95% and 99%, unhedged next to hedged, each as $ and % of capital with ES),
 * the inputs line, the "How it's calculated" cards (D110) and the historical loss distribution. All display only: every number
 * is the backend's, the text is joined here (D109). */
export default function VarStressTab() {
  const q = useVar(true);
  const data = q.data;
  const [book, setBook] = useState<Book>("unhedged");

  if (q.isError) {
    return <Alert severity="error">{errorMessage(q.error)}</Alert>;
  }
  if (!data) {
    return <ChartEmpty title="Running VaR…">Pricing and measuring risk on the current book.</ChartEmpty>;
  }

  const varOf = (method: string, level: number, b: Book) =>
    data.rows.find((r) => r.method === method && r.level === level && r.book === b)?.var_usd;
  const rowOf = (method: string, level: number, b: Book) =>
    data.rows.find((r) => r.method === method && r.level === level && r.book === b);
  const dollarsAndPct = (usd: number | undefined, pct: number | undefined) => (usd == null || pct == null ? "—" : `${fmtUsd(usd)} (${fmtPct(pct, 2)})`);
  const ex = data.explain;
  const shown = METHODS.flatMap(({ method }) => LEVELS.flatMap((level) => BOOKS.map((b) => varOf(method, level, b))));

  const hist = data.histograms[`historical_${book}`] ?? { bin_edges: [], counts: [] };
  const barX = hist.bin_edges.slice(0, -1).map((_, i) => (hist.bin_edges[i] + hist.bin_edges[i + 1]) / 2);
  const lines: Partial<Plotly.Shape>[] = LEVELS.flatMap((level) => {
    const x = varOf("historical", level, book);
    return x == null
      ? []
      : [{ type: "line" as const, x0: x, x1: x, yref: "paper" as const, y0: 0, y1: 1, line: { color: color.semantic.warning, dash: "dash" as const } }];
  });
  const lineLabels: Partial<Plotly.Annotations>[] = LEVELS.flatMap((level, i) => {
    const x = varOf("historical", level, book);
    return x == null
      ? []
      : [{ x, y: 1 - i * 0.12, xref: "x" as const, yref: "paper" as const, text: `VaR${pctLabel(level)} ${fmtUsd(x)}`, showarrow: false, xanchor: "left" as const, yanchor: "top" as const, font: { color: color.semantic.warning } }];
  });

  return (
    <Box sx={{ display: "grid", gap: 2 }}>
      {data.warnings.map((w) => (
        <Alert key={w} severity="warning">
          {w}
        </Alert>
      ))}

      {ex && (
        <Typography variant="caption" data-testid="var-inputs" sx={{ color: color.text.muted }}>
          {`As of ${fmtDate(data.as_of)} · spot ${fmtNum(ex.spot, 2)} · σ ${fmtDecPct(ex.sigma)} · horizon ${ex.horizon_days} ${ex.horizon_days === 1 ? "day" : "days"}`
            + ` · window ${ex.window_used} days (${fmtDate(ex.window_first)} → ${fmtDate(ex.window_last)}) · net Δ ${fmtNum(ex.net_delta_units, 2)} units`
            + ` · vega ${fmtUsd(ex.net_vega_1pt)}/vol pt · hedge ${fmtNum(ex.hedge_units, 2)} units · capital ${fmtUsd(ex.capital)}`}
        </Typography>
      )}

      <ChartPanel>
        <Table size="small" data-testid="var-table" sx={{ "& th, & td": { px: 1 } }}>
          <TableHead>
            <TableRow>
              <TableCell rowSpan={2} sx={{ color: color.text.muted }} />
              {BOOKS.map((b) => (
                <TableCell key={b} colSpan={2} sx={{ color: color.text.muted, textAlign: "center" }}>
                  {BOOK_LABEL[b]}
                </TableCell>
              ))}
            </TableRow>
            <TableRow>
              {BOOKS.flatMap((b) => ["VaR", "ES"].map((h) => (
                <TableCell key={`${b}::${h}`} sx={{ color: color.text.muted, textAlign: "right" }}>
                  {h}
                </TableCell>
              )))}
            </TableRow>
          </TableHead>
          <TableBody>
            {METHODS.flatMap(({ method, label }) =>
              LEVELS.map((level) => (
                <TableRow key={`${method}::${level}`} data-testid="var-row">
                  <TableCell sx={{ color: color.text.primary }}>{`${label} ${fmtDecPct(level, 0)}`}</TableCell>
                  {BOOKS.flatMap((b) => {
                    const r = rowOf(method, level, b);
                    return [
                      <TableCell key={`${b}::var`} sx={{ color: color.text.primary, textAlign: "right" }}>
                        {dollarsAndPct(r?.var_usd, r?.var_pct)}
                      </TableCell>,
                      <TableCell key={`${b}::es`} sx={{ color: color.text.primary, textAlign: "right" }}>
                        {dollarsAndPct(r?.es_usd, r?.es_pct)}
                      </TableCell>,
                    ];
                  })}
                </TableRow>
              )),
            )}
          </TableBody>
        </Table>
      </ChartPanel>

      {shown.some((v) => v != null && v < 0) && (
        <Typography
          variant="body2"
          sx={{ color: color.text.secondary }}
          data-testid="var-negative-note"
        >
          {`Negative VaR means no loss is expected at that level: the position gains, for example from time decay. Delta-normal sees only delta, so a delta-hedged position shows little or no risk there.`}
        </Typography>
      )}

      {ex && (
        <ChartPanel>
          <VarExplain ex={ex} rows={data.rows} />
        </ChartPanel>
      )}

      <ChartPanel
        title="Loss distribution"
        caption="Each bar counts days whose re-priced loss fell in that range."
      >
        <Box sx={{ display: "flex", gap: 2, mb: 2, flexWrap: "wrap" }}>
          <select
            aria-label="histogram book"
            value={book}
            onChange={(e) => setBook(e.target.value as Book)}
          >
            <option value="unhedged">Unhedged</option>
            <option value="hedged">Hedged</option>
          </select>
        </Box>
        <Plot
          data={[
            {
              x: barX,
              y: hist.counts,
              type: "bar",
              name: `Historical ${book === "unhedged" ? "Unhedged" : "Hedged"}`,
              marker: { color: color.semantic.info },
            },
          ]}
          layout={{ shapes: lines, annotations: lineLabels, xaxis: { title: { text: "Loss $ (right = losing money, left = gaining)" } } }}
        />
      </ChartPanel>
    </Box>
  );
}
