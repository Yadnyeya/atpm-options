/** Position strip: the strategy with every leg's details. The details come from the /greeks result; the one input is each option leg's
 * backtest vol ratio (D104). */
import { useEffect, useState } from "react";
import { Box, Button, Link, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { useOptionsStore } from "../../stores/optionsStore";
import { useReplay } from "../../hooks/useOptionsQuery";
import type { GreeksResult } from "../../types/options";
import { color, radius } from "../../theme/tokens";
import { fmtDate, fmtNum, fmtStrike } from "../../utils/format";
import { LegPrice } from "./BookPanel";
import { strategySummary } from "./StrategyTab";

export interface PositionStripProps { greeks?: GreeksResult }

const VOL_REASON = { no_quote: "no quote", past_as_of: "past date", manual: "manual vol", no_base: "no base vol" };

const HEADS = ["Side", "Qty", "Kind", "Strike", "Expiry", "Style", "Price", "Backtest strike", "Backtest vol"];

export default function PositionStrip({ greeks }: PositionStripProps) {
  const book = useOptionsStore((s) => s.book);
  const legs = book.legs;
  // The same query the Delta hedge section runs (one cache entry): its vol note and the m it bought each leg at.
  const replay = useReplay(legs.length > 0).data;
  const volNote = replay?.vol_note;
  const setLegs = useOptionsStore((s) => s.setLegs);
  // Text typed into a ratio box that is not saved (outside 0.1 to 5.0), by leg index; it is dropped when the legs change shape.
  const [typed, setTyped] = useState<Record<number, string>>({});
  useEffect(() => setTyped({}), [book.preset, legs.length]);

  // Empty = automatic (null); a number outside 0.1 to 5.0 is red and not saved. The book keeps its preset (D104).
  const ratioValid = (v: string) => v.trim() === "" || (Number.isFinite(Number(v)) && Number(v) >= 0.1 && Number(v) <= 5);
  const setOverride = (i: number, v: string) => {
    setTyped((t) => {
      const { [i]: _drop, ...rest } = t;
      return ratioValid(v) ? rest : { ...rest, [i]: v };
    });
    if (!ratioValid(v)) return;
    setLegs(legs.map((l, j) => (j === i ? { ...l, vol_ratio_override: v.trim() === "" ? null : Number(v) } : l)), book.preset);
  };

  return (
    <Box
      data-testid="position-strip"
      sx={{
        border: `1px solid ${color.border.subtle}`,
        borderRadius: `${radius.md}px`,
        bgcolor: color.bg.surface,
        p: 2,
        display: "flex",
        flexDirection: "column",
        gap: 1.5,
      }}
    >
      {legs.length === 0 ? (
        <Box sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 2 }}>
          <Typography sx={{ color: color.text.secondary }}>No position yet</Typography>
          <Link component={RouterLink} to="/strategy">
            Build one in Strategy
          </Link>
        </Box>
      ) : (
        <>
          <Box sx={{ display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: 2 }}>
            <Typography variant="h6" component="h2" data-testid="risk-strategy-title" sx={{ color: color.text.primary }}>
              {`Strategy: ${book.preset ? book.preset.replace(/_/g, " ") : "Custom"}`}
            </Typography>
            <Link component={RouterLink} to="/strategy">
              Edit in Strategy
            </Link>
          </Box>
          <Box sx={{ overflowX: "auto" }}>
            <Table size="small" data-testid="risk-legs">
              <TableHead>
                <TableRow>
                  {HEADS.map((h) => (
                    <TableCell key={h} sx={{ color: color.text.muted }}>{h}</TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {legs.map((leg, i) => {
                  const g = greeks?.legs[i];
                  const under = leg.kind === "underlying";
                  const first = replay?.first_legs.find((f) => f.leg_index === i);
                  const backtestPct = first?.m_pct ?? g?.backtest_pct;
                  return (
                    <TableRow key={i} data-testid="risk-leg-row">
                      <TableCell>{leg.qty > 0 ? "Buy" : "Sell"}</TableCell>
                      <TableCell>{fmtNum(Math.abs(leg.qty), 0)}</TableCell>
                      <TableCell>{leg.kind}</TableCell>
                      <TableCell>{under ? "—" : g?.strike != null ? fmtStrike(g.strike) : leg.strike_mode === "pct" ? `${leg.strike}% of spot` : fmtStrike(leg.strike)}</TableCell>
                      <TableCell>
                        {under || !g?.expiry ? "—" : `${fmtDate(g.expiry)} · ${g.days_left}d`}
                      </TableCell>
                      <TableCell>{under ? "—" : (g?.style ?? "—")}</TableCell>
                      <TableCell>{under ? "—" : <LegPrice leg={leg} modelPrice={g?.price} />}</TableCell>
                      <TableCell>{under || backtestPct == null ? "—" : `${backtestPct.toFixed(1)}% of spot`}</TableCell>
                      <TableCell>
                        {under || !g ? (
                          "—"
                        ) : (
                          <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, whiteSpace: "nowrap" }}>
                            <TextField
                              type="number"
                              size="small"
                              value={typed[i] ?? leg.vol_ratio_override ?? ""}
                              placeholder={(first?.vol_ratio ?? g.vol_ratio).toFixed(2)}
                              error={typed[i] !== undefined}
                              onChange={(e) => setOverride(i, e.target.value)}
                              inputProps={{ "aria-label": `backtest vol ratio leg ${i + 1}`, step: 0.05, min: 0.1, max: 5 }}
                              sx={{ width: 76 }}
                            />
                            <span>
                              × {greeks?.vol_base}
                              {leg.vol_ratio_override != null
                                ? " (yours)"
                                : g.vol_ratio_reason ? ` (${VOL_REASON[g.vol_ratio_reason]})` : ""}
                            </span>
                            {leg.vol_ratio_override != null && (
                              <Button size="small" sx={{ minWidth: 0, p: 0.25 }} aria-label={`auto backtest vol leg ${i + 1}`}
                                onClick={() => setOverride(i, "")}>
                                Auto
                              </Button>
                            )}
                          </Box>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </Box>
          <Typography variant="caption" data-testid="risk-backtest-note" sx={{ color: color.text.muted }}>
            {volNote ? `${volNote} ` : ""}Each month the backtest buys the same moneyness at that day's price, expiring on the third-Friday monthly. Each leg's vol = its ratio × the base vol that day.
          </Typography>
          {greeks && (
            <Typography variant="body1" data-testid="risk-summary">
              {strategySummary(greeks.strategy)}
            </Typography>
          )}
        </>
      )}
    </Box>
  );
}
