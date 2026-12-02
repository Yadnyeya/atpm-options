/**
 * Book panel (T13). Sits above the strategy chart: editable legs table, preset
 * picker, the net Greeks strip from the last /greeks result and the model-price
 * notice. The as-of date lives in the market bar.
 *
 * All display only: no pricing, no Greeks. See 01-architecture §6 and p2-b §3.3.
 */
import { useEffect, useState } from "react";
import type { ChangeEvent } from "react";
import {
  Box,
  Button,
  IconButton,
  MenuItem,
  Select,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import type { SelectChangeEvent } from "@mui/material";
import { StatTile } from "../charts/chartKit";
import { fmtNum, fmtStrike, fmtUsd } from "../../utils/format";
import { color, radius } from "../../theme/tokens";
import { useOptionsStore } from "../../stores/optionsStore";
import { MultiplierControl } from "./SettingsRail";
import type { GreeksResult, Kind, Leg, Style } from "../../types/options";

export interface BookPanelProps { greeks?: GreeksResult }

type NumField = "qty" | "strike" | "tenor_days";
type Side = "Buy" | "Sell";

function parseNum(f: NumField, v: string): { ok: boolean; num?: number } {
  if (v.trim() === "") return { ok: false };
  const num = Number(v);
  if (!Number.isFinite(num)) return { ok: false };
  if (f === "tenor_days") return { ok: Number.isInteger(num) && num >= 1, num };
  if (f === "qty") return { ok: num > 0, num };   // the size; the Side select holds the sign (D102)
  return { ok: true, num }; // strike
}

/** A leg's price: its entry price and source tag, else the /greeks model price. Also shown on the Risk page. */
export function LegPrice({ leg, modelPrice }: { leg: Leg; modelPrice?: number }) {
  return (
    <Box data-testid="leg-price" sx={{ whiteSpace: "nowrap" }}>
      {fmtNum(leg.entry_price ?? modelPrice, 2)}
      <Typography component="span" variant="caption" sx={{ ml: 0.5, color: color.text.muted }}>
        {leg.entry_price != null ? leg.entry_source : "model"}
      </Typography>
    </Box>
  );
}

export default function BookPanel({ greeks }: BookPanelProps) {
  const meta = useOptionsStore((s) => s.meta);
  const book = useOptionsStore((s) => s.book);
  const setLegs = useOptionsStore((s) => s.setLegs);
  const applyPreset = useOptionsStore((s) => s.applyPreset);
  const pickTarget = useOptionsStore((s) => s.pickTarget);
  const setPickTarget = useOptionsStore((s) => s.setPickTarget);

  // Hooks all run before any return (rules of hooks).
  const [raws, setRaws] = useState<Record<string, string>>({});
  // A pick sets strikes from the chain: drop typed text so the inputs show them.
  useEffect(() => {
    if (pickTarget === null) setRaws({});
  }, [pickTarget]);

  if (!meta) return null;

  const presetNames = Object.keys(meta.presets);
  const preset = book.preset && meta.presets[book.preset] ? book.preset : "";
  const target = pickTarget === null ? undefined : book.legs[pickTarget];
  const num = (i: number, f: NumField) => raws[`${i}:${f}`] ?? String(f === "qty" ? Math.abs(book.legs[i].qty) : book.legs[i][f]);
  const invalid = (f: NumField, v: string) => !parseNum(f, v).ok;

  const onNum = (i: number, f: NumField, v: string) => {
    setRaws((r) => ({ ...r, [`${i}:${f}`]: v }));
    const parsed = parseNum(f, v);
    if (!parsed.ok || parsed.num === undefined) return;
    // A new strike or tenor is no longer the contract that was picked: its entry price goes (D89). A new size keeps the side.
    const cleared = f === "qty" ? {} : { entry_price: null, entry_source: null };
    const value = f === "qty" ? (book.legs[i].qty > 0 ? parsed.num : -parsed.num) : parsed.num;
    setLegs(book.legs.map((l, j) => (j === i ? { ...l, [f]: value, ...cleared } : l)));
  };
  // Buy/Sell is the sign of qty. The other side is no longer the contract that was picked: its entry price goes (D89, D102).
  const onSide = (i: number, side: Side) => {
    if ((side === "Buy") === (book.legs[i].qty > 0)) return;
    setLegs(book.legs.map((l, j) => (j === i ? { ...l, qty: -l.qty, entry_price: null, entry_source: null } : l)));
  };
  // $ <-> % of spot: the backend's /greeks gives the same strike in the other unit; no maths here (D93).
  // Only for a /greeks row that is this leg: the debounced query keeps the previous answer while a new one loads.
  const freshGreeks = (i: number) => {
    const g = greeks?.legs[i];
    const l = book.legs[i];
    if (!g || g.kind !== l.kind) return undefined;
    const same = l.strike_mode === "pct"
      ? g.moneyness_pct != null && Math.abs(Math.round(g.moneyness_pct * 10) / 10 - l.strike) < 0.05
      : g.strike === l.strike;
    return same ? g : undefined;
  };
  // The same strike in the other unit, shown under the input (D99).
  const strikeCaption = (i: number) => {
    const g = freshGreeks(i);
    if (!g) return null;
    if (book.legs[i].strike_mode === "pct") return g.strike == null ? null : `= $${fmtStrike(g.strike)}`;
    return g.moneyness_pct == null ? null : `= ${g.moneyness_pct.toFixed(1)}% of spot`;
  };
  const onMode = (i: number, mode: Leg["strike_mode"]) => {
    const g = freshGreeks(i);
    const value = mode === "pct" ? (g?.moneyness_pct == null ? null : Math.round(g.moneyness_pct * 10) / 10) : g?.strike;
    if (value == null) return;
    setRaws((r) => {
      const { [`${i}:strike`]: _drop, ...rest } = r;
      return rest;
    });
    setLegs(book.legs.map((l, j) => (j === i ? { ...l, strike_mode: mode, strike: value, entry_price: null, entry_source: null } : l)));
  };
  const onKind = (i: number, kind: Kind) =>
    setLegs(book.legs.map((l, j) => (j === i ? { ...l, kind, entry_price: null, entry_source: null } : l)));
  const onStyle = (i: number, style: Style) =>
    setLegs(book.legs.map((l, j) => {
      if (j !== i) return l;
      // A leg that turns European may not carry an exercise date.
      const exercise_on = style === "european" && l.exercise_on ? null : l.exercise_on;
      return { ...l, style, exercise_on };
    }));
  const onExercise = (i: number, exercise_on: string) =>
    setLegs(book.legs.map((l, j) => (j === i ? { ...l, exercise_on: exercise_on === "" ? null : exercise_on } : l)));
  const onDelete = (i: number) => {
    setLegs(book.legs.filter((_, j) => j !== i));
    setRaws({});
  };
  const onPreset = (name: string) => {
    if (name === "") return;
    setRaws({});
    applyPreset(name);
  };

  return (
    <Box sx={{ bgcolor: color.bg.surface, border: `1px solid ${color.border.subtle}`, borderRadius: `${radius.md}px`, p: 2 }}>
      {/* Header: title, multiplier, preset */}
      <Box sx={{ display: "flex", alignItems: "center", gap: 2, mb: 2, flexWrap: "wrap" }}>
        <Typography variant="h6" sx={{ color: color.text.primary, flex: "0 0 auto" }}>
          Book
        </Typography>
        <Box sx={{ display: "flex", alignItems: "center", gap: 2, ml: "auto", flexWrap: "wrap" }}>
          <Box sx={{ width: 190, "& > div": { mb: 0 } }}>
            <MultiplierControl />
          </Box>
          <Select
            aria-label="preset"
            data-testid="preset-select"
            size="small"
            value={preset}
            displayEmpty
            onChange={(e: SelectChangeEvent<string>) => onPreset(e.target.value)}
          >
            {presetNames.map((p) => (
              <MenuItem key={p} value={p}>
                {p.replace(/_/g, " ")}
              </MenuItem>
            ))}
            {!preset && <MenuItem value="">Custom</MenuItem>}
          </Select>
        </Box>
      </Box>

      {/* Preset note */}
      {preset && meta.preset_notes[preset] && (
        <Typography
          variant="caption"
          data-testid="preset-note"
          sx={{ display: "block", mb: 1.5, color: color.text.muted }}
        >
          {meta.preset_notes[preset]}
        </Typography>
      )}

      {/* Legs table */}
      <Box sx={{ overflowX: "auto" }}>
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell sx={{ color: color.text.muted }}>Side</TableCell>
            <TableCell sx={{ color: color.text.muted }}>Qty</TableCell>
            <TableCell sx={{ color: color.text.muted }}>Kind</TableCell>
            <TableCell sx={{ color: color.text.muted }}>Strike</TableCell>
            <TableCell sx={{ color: color.text.muted }}>Tenor (days)</TableCell>
            <TableCell sx={{ color: color.text.muted }}>Style</TableCell>
            <TableCell sx={{ color: color.text.muted }}>Exercise on</TableCell>
            <TableCell sx={{ color: color.text.muted }}>Price</TableCell>
            <TableCell />
          </TableRow>
        </TableHead>
        <TableBody>
          {book.legs.map((leg, i) => (
            <TableRow key={i} data-testid="leg-row">
              <TableCell>
                <Select
                  size="small"
                  data-testid="side-select"
                  SelectDisplayProps={{ "aria-label": `side leg ${i + 1}` }}
                  value={leg.qty > 0 ? "Buy" : "Sell"}
                  onChange={(e: SelectChangeEvent<string>) => onSide(i, e.target.value as Side)}
                >
                  <MenuItem value="Buy">Buy</MenuItem>
                  <MenuItem value="Sell">Sell</MenuItem>
                </Select>
              </TableCell>
              <TableCell>
                <TextField
                  type="number"
                  size="small"
                  value={num(i, "qty")}
                  error={invalid("qty", num(i, "qty"))}
                  onChange={(e: ChangeEvent<HTMLInputElement>) => onNum(i, "qty", e.target.value)}
                  sx={{ minWidth: 56 }}
                />
              </TableCell>
              <TableCell>
                <Select size="small" value={leg.kind} onChange={(e: SelectChangeEvent<string>) => onKind(i, e.target.value as Kind)}>
                  <MenuItem value="call">call</MenuItem>
                  <MenuItem value="put">put</MenuItem>
                  <MenuItem value="underlying">underlying</MenuItem>
                </Select>
              </TableCell>
              <TableCell>
                {leg.kind === "underlying" ? (
                  "—"
                ) : (
                  <Box>
                    <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
                      <TextField
                        type="number"
                        size="small"
                        value={num(i, "strike")}
                        error={invalid("strike", num(i, "strike"))}
                        onChange={(e: ChangeEvent<HTMLInputElement>) => onNum(i, "strike", e.target.value)}
                        sx={{ minWidth: 72 }}
                      />
                      <Select
                        size="small"
                        data-testid="strike-mode"
                        aria-label={`strike unit leg ${i + 1}`}
                        value={leg.strike_mode}
                        disabled={!freshGreeks(i)}
                        renderValue={(v: string) => (v === "pct" ? "% of spot" : "$")}
                        onChange={(e: SelectChangeEvent<string>) => onMode(i, e.target.value as Leg["strike_mode"])}
                      >
                        <MenuItem value="abs">$</MenuItem>
                        <MenuItem value="pct">% of spot</MenuItem>
                      </Select>
                    </Box>
                    {strikeCaption(i) && (
                      <Typography variant="caption" data-testid="strike-caption" sx={{ display: "block", color: color.text.muted }}>
                        {strikeCaption(i)}
                      </Typography>
                    )}
                  </Box>
                )}
              </TableCell>
              <TableCell>
                {leg.kind === "underlying" ? (
                  "—"
                ) : (
                  <TextField
                    type="number"
                    size="small"
                    value={num(i, "tenor_days")}
                    error={invalid("tenor_days", num(i, "tenor_days"))}
                    onChange={(e: ChangeEvent<HTMLInputElement>) => onNum(i, "tenor_days", e.target.value)}
                    sx={{ minWidth: 72 }}
                  />
                )}
              </TableCell>
              <TableCell>
                {leg.kind === "underlying" ? (
                  "—"
                ) : (
                  <Select
                    size="small"
                    value={leg.style}
                    renderValue={(v: string) => (v === "auto" ? (greeks?.legs[i]?.style ? `auto (${greeks.legs[i]!.style})` : v) : v)}
                    onChange={(e: SelectChangeEvent<string>) => onStyle(i, e.target.value as Style)}
                  >
                    <MenuItem value="auto">auto</MenuItem>
                    <MenuItem value="european">european</MenuItem>
                    <MenuItem value="american">american</MenuItem>
                  </Select>
                )}
              </TableCell>
              <TableCell>
                {leg.kind === "underlying" || greeks?.legs[i]?.style !== "american" ? (
                  "—"
                ) : (
                  <TextField
                    type="date"
                    size="small"
                    value={leg.exercise_on ?? ""}
                    onChange={(e: ChangeEvent<HTMLInputElement>) => onExercise(i, e.target.value)}
                    data-testid="exercise-on"
                    aria-label={`exercise on leg ${i + 1}`}
                    title="Exercise early on this day (replay)"
                    inputProps={{ type: "date", min: meta.first_date, max: meta.last_date }}
                  />
                )}
              </TableCell>
              <TableCell>
                {leg.kind === "underlying" ? (
                  "—"
                ) : (
                  <LegPrice leg={leg} modelPrice={greeks?.legs[i]?.price} />
                )}
              </TableCell>
              <TableCell sx={{ textAlign: "right", whiteSpace: "nowrap" }}>
                {leg.kind !== "underlying" && (
                  <Button
                    size="small"
                    variant={pickTarget === i ? "contained" : "outlined"}
                    aria-label={`Pick leg ${i + 1}`}
                    aria-pressed={pickTarget === i}
                    onClick={() => setPickTarget(pickTarget === i ? null : i)}
                    sx={{ minWidth: 0, mr: 0.5 }}
                  >
                    Pick
                  </Button>
                )}
                <IconButton aria-label="delete leg" size="small" onClick={() => onDelete(i)}>
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden focusable="false">
                    <path d="M6 19a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z" />
                  </svg>
                </IconButton>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      </Box>

      {target && target.kind !== "underlying" && (
        <Typography variant="caption" data-testid="pick-hint" sx={{ display: "block", mt: 1, color: color.text.secondary }}>
          Pick a {target.kind} for leg {(pickTarget ?? 0) + 1} ({target.qty > 0 ? "buy" : "sell"}) from the chain below.
        </Typography>
      )}

      <Box sx={{ mt: 1 }}>
        <Button aria-label="add leg" size="small" variant="outlined" onClick={() => { setRaws({}); setLegs([...book.legs, { kind: "call", qty: 1, strike_mode: "abs", strike: meta.atm_strike, tenor_days: 30, style: "european" }]); }}>
          + Leg
        </Button>
      </Box>

      {/* Net Greeks strip */}
      {greeks && (
        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1.5, mt: 2 }}>
          <StatTile label="Value" value={fmtUsd(greeks.net.value_usd)} />
          <StatTile label="Δ units" value={fmtNum(greeks.net.delta_units, 1)} sub={fmtUsd(greeks.net.delta_usd)} />
          <StatTile label="Γ $/1%" value={fmtUsd(greeks.net.gamma_usd_1pct)} />
          <StatTile label="Θ $/day" value={fmtUsd(greeks.net.theta_usd)} />
          <StatTile label="Vega $/pt" value={fmtUsd(greeks.net.vega_usd_1pt)} />
          <StatTile label="ρ $/1%" value={fmtUsd(greeks.net.rho_usd_1pct)} />
        </Box>
      )}

      <Typography variant="caption" sx={{ display: "block", mt: 1.5, color: color.text.muted }}>
        Value and Greeks use the model (Black-Scholes / binomial) at the chosen vol. The strategy's cost uses each leg's Price: ask to buy, bid to sell, else last trade, else model.
      </Typography>
    </Box>
  );
}
