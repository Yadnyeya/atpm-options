import { Box, Paper, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import type { ReactNode } from "react";
import { color, font } from "../../theme/tokens";
import { fmtDecPct, fmtNum, fmtUsd } from "../../utils/format";
import type { VarExplain as VarExplainData, VarRowOut } from "../../types/options";

const LEVELS = [0.95, 0.99];
const BOOKS = ["unhedged", "hedged"] as const;
const BOOK_LABEL = { unhedged: "Unhedged", hedged: "Hedged" } as const;
const pctLabel = (level: number) => fmtDecPct(level, 0).replace("%", "");

/** "+ $956" for a negative μ_P, "− $956" for a positive one: the sign is chosen here, the amount is the backend's. */
const minusMu = (mu: number) => `${mu < 0 ? "+" : "−"} ${fmtUsd(Math.abs(mu))}`;

function Card({ id, title, summary, formulas, head, rows, example }: {
  id: string; title: string; summary: string; formulas: ReactNode[]; head: string[]; rows: string[][]; example: string[];
}) {
  return (
    <Paper variant="outlined" data-testid={`var-card-${id}`}
      sx={{ p: 2, display: "grid", gap: 1.5, alignContent: "start", bgcolor: color.bg.surface, borderColor: color.border.default }}>
      <Typography variant="subtitle1" component="h4" sx={{ color: color.text.primary }}>{title}</Typography>
      <Typography variant="body2" sx={{ color: color.text.secondary }}>{summary}</Typography>
      <Box data-testid="var-formula"
        sx={{ fontFamily: font.family, fontSize: "1rem", textAlign: "center", p: 1.5, borderRadius: 1, display: "grid", gap: 0.75,
          bgcolor: color.bg.raised, color: color.text.primary, border: `1px solid ${color.border.subtle}` }}>
        {formulas.map((f, i) => <div key={i}>{f}</div>)}
      </Box>
      <Table size="small" sx={{ "& th, & td": { px: 0.75, color: color.text.primary }, "& th": { color: color.text.muted } }}>
        <TableHead>
          <TableRow>{head.map((h, i) => <TableCell key={h} sx={{ textAlign: i ? "right" : "left" }}>{h}</TableCell>)}</TableRow>
        </TableHead>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r[0]}>{r.map((c, i) => <TableCell key={i} sx={{ textAlign: i ? "right" : "left" }}>{c}</TableCell>)}</TableRow>
          ))}
        </TableBody>
      </Table>
      {example.map((e) => <Typography key={e} variant="body2" sx={{ color: color.text.secondary }}>{e}</Typography>)}
    </Paper>
  );
}

/** The "How it's calculated" box: a glossary line and three cards (Historical, Delta-normal, Expected shortfall), each with
 * this run's numbers (D110). Display only: every number is the backend's, the text is joined here. */
export default function VarExplain({ ex, rows }: { ex: VarExplainData; rows: VarRowOut[] }) {
  const rowOf = (method: string, level: number, b: (typeof BOOKS)[number]) =>
    rows.find((r) => r.method === method && r.level === level && r.book === b);
  const usd = (method: string, level: number, b: (typeof BOOKS)[number], key: "var_usd" | "es_usd") => fmtUsd(rowOf(method, level, b)?.[key]);
  const [lo, hi] = LEVELS.map(pctLabel);
  const k = String(LEVELS[0]);
  const days = ex.tail_days?.unhedged?.[k];
  const mu = ex.books.unhedged.mu_pnl;
  const sd = ex.books.unhedged.sd_pnl;

  const histExample = days == null ? [] : [`Unhedged VaR${lo} ${usd("historical", LEVELS[0], "unhedged", "var_usd")}: only ${days} of ${ex.window_used} days lost more.`];
  const esExample = [
    ...(days == null ? [] : [`Unhedged historical ES${lo} ${usd("historical", LEVELS[0], "unhedged", "es_usd")} = average of the ${days} worst of ${ex.window_used} days`]),
    `Unhedged delta-normal ES${lo} = ${fmtUsd(sd)} × ${fmtNum(ex.pdf_z[k], 3)} / 0.05 ${minusMu(mu)} = ${usd("delta_normal", LEVELS[0], "unhedged", "es_usd")}`,
  ];

  return (
    <Box data-testid="var-explain" sx={{ display: "grid", gap: 1.5 }}>
      <Typography variant="h6" component="h3" sx={{ color: color.text.primary }}>How it's calculated</Typography>
      <Typography variant="caption" sx={{ color: color.text.muted }}>
        {`Δ = net delta (units of the underlying) · vega = $ per 1 vol point, Δσ in vol points · σ_P = std dev of daily P&L · μ_P = expected daily P&L · z = normal quantile (${LEVELS.map((l) => `${fmtNum(ex.z[String(l)], 3)} at ${pctLabel(l)}%`).join(", ")}) · φ(z) = normal density at z`}
      </Typography>
      <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: "1fr", "@media (min-width: 1100px)": { gridTemplateColumns: "repeat(3, minmax(0, 1fr))" } }}>
        <Card id="historical" title="Historical"
          summary={`Replays each of the last ${ex.window_used} days' market moves on today's position and ranks the losses.`}
          formulas={[
            <>loss<sub>i</sub> = −[V(S·e<sup>r<sub>i</sub></sup>, σ + Δσ<sub>i</sub>) − V(S, σ)]   (hedged: − h·ΔS<sub>i</sub>)</>,
            <>VaR<sub>{lo}</sub> = {lo}th percentile of the {ex.window_used} losses</>,
          ]}
          head={["Book", `VaR${lo}`, `VaR${hi}`]}
          rows={BOOKS.map((b) => [BOOK_LABEL[b], ...LEVELS.map((l) => usd("historical", l, b, "var_usd"))])}
          example={histExample} />
        <Card id="delta-normal" title="Delta-normal"
          summary="Approximates P&L as a straight line in the price move only (delta), assumed normally distributed. Vol moves are not counted here; the historical method includes them."
          formulas={[
            <>P&L ≈ θ·t + Δ·ΔS</>,
            <>σ<sub>P</sub> = |Δ|·√Var(ΔS)</>,
            <>μ<sub>P</sub> = θ·t + Δ·mean(ΔS)</>,
            <>VaR = z·σ<sub>P</sub> − μ<sub>P</sub></>,
          ]}
          head={["Book", "Δ", "σ_P", "μ_P", `VaR${lo}`, `VaR${hi}`]}
          rows={BOOKS.map((b) => [BOOK_LABEL[b], fmtNum(ex.books[b].delta_units, 2), fmtUsd(ex.books[b].sd_pnl), fmtUsd(ex.books[b].mu_pnl),
            ...LEVELS.map((l) => usd("delta_normal", l, b, "var_usd"))])}
          example={[`Unhedged VaR${lo} = ${fmtNum(ex.z[k], 3)} × ${fmtUsd(sd)} ${minusMu(mu)} = ${usd("delta_normal", LEVELS[0], "unhedged", "var_usd")}`]} />
        <Card id="es" title="Expected shortfall"
          summary="VaR is where the worst days start; ES is the average loss on those days, so it shows how deep the tail goes."
          formulas={[
            <>Historical: ES = average of the losses ≥ VaR</>,
            <>Delta-normal: ES = σ<sub>P</sub>·φ(z) / (1 − level) − μ<sub>P</sub></>,
          ]}
          head={["Book", `Hist ES${lo}`, `Hist ES${hi}`, `DN ES${lo}`, `DN ES${hi}`]}
          rows={BOOKS.map((b) => [BOOK_LABEL[b], ...["historical", "delta_normal"].flatMap((m) => LEVELS.map((l) => usd(m, l, b, "es_usd")))])}
          example={esExample} />
      </Box>
    </Box>
  );
}
