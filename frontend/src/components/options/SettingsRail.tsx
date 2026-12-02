/** Settings rail (T12, T40). One collapsible group per section, a control for
 * every core field, and "Reset to defaults". The `sections` prop picks which
 * groups render and in what order. The ticker and multiplier controls are
 * exported pieces for the top bar and the book panel. Every control reads and
 * writes the Zustand store; nothing is computed here. */
import { Fragment, useEffect, useRef, useState, type ChangeEvent, type ReactNode } from "react";
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Button,
  InputAdornment,
  MenuItem,
  Select,
  TextField,
  Typography,
} from "@mui/material";
import { useOptionsStore } from "../../stores/optionsStore";
import { getMeta, postPolygonFetch, errorMessage } from "../../services/optionsService";
import { color } from "../../theme/tokens";
import { fmtDecPct } from "../../utils/format";
import TickerSearch, { type TickerTarget } from "./TickerSearch";

const store = useOptionsStore;
const palette = {
  accent: "rgba(0,212,170,0.9)",
  text: color.text.secondary,
  border: "rgba(255,255,255,0.09)",
  surface: color.bg.surface,
};

/** Numeric bounds copied from backend/app/options/schemas.py. Absent bounds → no
 * limit. `open` = strict inequality. */
const BOUNDS = {
  "market.multiplier": { lo: 0, openLo: true } as Bounds,
  "pricing.tree_steps": { int: true, lo: 50, hi: 2000 } as Bounds,
  "vol.realized_window": { int: true, lo: 2 } as Bounds,
  "vol.ewma_lambda": { lo: 0, hi: 1, openLo: true, openHi: true } as Bounds,
  "vol.manual": { lo: 0, openLo: true } as Bounds,
  "costs.hedge_bp": { lo: 0 } as Bounds,
  "costs.option_pct": { lo: 0 } as Bounds,
  "rebalance.every_n": { int: true, lo: 1 } as Bounds,
  "rebalance.band_units": { lo: 0 } as Bounds,
  "var.horizon_days": { int: true, lo: 1 } as Bounds,
  "var.window": { int: true, lo: 50, hi: 5000 } as Bounds,
};

type Bounds = {
  int?: boolean;
  lo?: number;
  hi?: number;
  openLo?: boolean;
  openHi?: boolean;
};

/** Parse + validate a number input. Invalid (empty, NaN, wrong int, out of
 * bounds) returns ok=false and no write. */
function validateNumber(text: string, b?: Bounds): { ok: true; value: number } | { ok: false } {
  if (text.trim() === "") return { ok: false };
  const n = Number(text);
  if (!Number.isFinite(n)) return { ok: false };
  if (b?.int && !Number.isInteger(n)) return { ok: false };
  if (b?.lo !== undefined) {
    if (b.openLo) {
      if (!(n > b.lo)) return { ok: false };
    } else if (!(n >= b.lo)) return { ok: false };
  }
  if (b?.hi !== undefined) {
    if (b.openHi) {
      if (!(n < b.hi)) return { ok: false };
    } else if (!(n <= b.hi)) return { ok: false };
  }
  return { ok: true, value: n };
}

/** Number input: keeps its own text, writes the store only when valid. With
 * `percent` the field shows the stored decimal x 100 (2 decimals) and a typed
 * value is divided by 100 before it is validated and written. */
function NumInput({
  path,
  value,
  bounds,
  percent,
}: {
  path: string;
  value: number;
  bounds?: Bounds;
  percent?: boolean;
}) {
  const show = (v: number) => (percent ? (v * 100).toFixed(2) : String(v));
  const parse = (t: string) => validateNumber(percent && t.trim() !== "" ? String(Number(t) / 100) : t, bounds);
  const [text, setText] = useState(show(value));
  const [seen, setSeen] = useState(value);
  // A store change from outside (a new ticker sets q) replaces the text; our own write does not.
  if (value !== seen) {
    setSeen(value);
    const r = parse(text);
    if (!(r.ok && r.value === value)) setText(show(value));
  }
  const res = parse(text);
  const handleChange = (e: ChangeEvent<HTMLInputElement>) => {
    const t = e.target.value;
    setText(t);
    const r = parse(t);
    if (r.ok) store.getState().setSettings(path, r.value);
  };
  return (
    <Box data-setting={path} sx={{ display: "flex", flexDirection: "column" }}>
      <TextField
        type="number"
        size="small"
        fullWidth
        value={text}
        onChange={handleChange}
        error={!res.ok}
        aria-invalid={!res.ok ? "true" : undefined}
        variant="filled"
        sx={{
          "& .MuiFilled-input-root": { color: palette.text, fontFamily: "inherit" },
        }}
        slotProps={percent ? { input: { endAdornment: <InputAdornment position="end">%</InputAdornment> } } : undefined}
      />
    </Box>
  );
}

/** Select: value round-trips through the store as the option value. */
function SelectField<T extends string>({
  path,
  value,
  options,
  disabled,
}: {
  path: string;
  value: T;
  options: readonly [T, string][];
  disabled?: boolean;
}) {
  return (
    <Box data-setting={path} sx={{ display: "flex" }}>
      <Select
        size="small"
        fullWidth
        variant="filled"
        value={value}
        onChange={(e) =>
          store.getState().setSettings(path, e.target.value as T)
        }
        disabled={disabled}
        sx={{ "& .MuiFilled-input-root": { color: palette.text, fontFamily: "inherit" } }}
      >
        {options.map(([v, label]) => (
          <MenuItem key={v} value={v}>
            {label}
          </MenuItem>
        ))}
      </Select>
    </Box>
  );
}

/** Date input: writes the ISO string when non-empty; empty → error, no write. */
export function DateInput({
  path,
  value,
  min,
  max,
  placeholder,
  helper,
  testId,
}: {
  path: string;
  value: string;
  min: string;
  max: string;
  /** Set: the field may be empty (stored as null) and shows this text when it is. */
  placeholder?: string;
  /** Shown under the field while it is empty (nullable fields only). */
  helper?: string;
  testId?: string;
}) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const empty = text.trim() === "" && placeholder === undefined;
  const handleChange = (e: ChangeEvent<HTMLInputElement>) => {
    const t = e.target.value;
    setText(t);
    if (t.trim() !== "") store.getState().setSettings(path, t);
    else if (placeholder !== undefined) store.getState().setSettings(path, null);
  };
  return (
    <TextField
      type="date"
      size="small"
      fullWidth
      value={text}
      onChange={handleChange}
      error={empty}
      helperText={placeholder !== undefined && text.trim() === "" ? helper : undefined}
      aria-invalid={empty ? "true" : undefined}
      variant="filled"
      InputLabelProps={{ shrink: true }}
      sx={{ "& .MuiFilled-input-root": { color: palette.text, fontFamily: "inherit" } }}
      slotProps={{ htmlInput: { "data-setting": path, "data-testid": testId, placeholder, min, max } as any }}
      InputProps={{ sx: { padding: "4px 8px" } }}
    />
  );
}

function Section({
  title,
  expanded,
  children,
}: {
  title: string;
  expanded: boolean;
  children: React.ReactNode;
}) {
  return (
    <Accordion
      defaultExpanded={expanded}
      disableGutters
      sx={{
        border: `1px solid ${palette.border}`,
        background: palette.surface,
        "& .MuiAccordionSummary-root": { minHeight: 36 },
      }}
    >
      <AccordionSummary
        expandIcon={
          <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden>
            <path fill="currentColor" d="M7 10l5 5 5-5z" />
          </svg>
        }
        sx={{ fontFamily: "inherit" }}
      >
        <Typography sx={{ color: palette.text, fontWeight: 500 }}>{title}</Typography>
      </AccordionSummary>
      <AccordionDetails sx={{ paddingTop: 2, flexDirection: "column", display: "flex" }}>
        {children}
      </AccordionDetails>
    </Accordion>
  );
}

/** One labeled row: label on the left, the control fills the row. */
export function Row({
  label,
  control,
}: {
  label: string;
  control: React.ReactNode;
}) {
  return (
    <Box
      sx={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 2,
        marginBottom: 1.5,
      }}
    >
      <Typography sx={{ color: palette.text, flex: "0 0 auto", maxWidth: 130 }}>{label}</Typography>
      <Box sx={{ flex: "1 1 auto" }}>{control}</Box>
    </Box>
  );
}

export type SectionId =
  | "vol"
  | "rates"
  | "pricing"
  | "hedge"
  | "rebalance"
  | "costs"
  | "replay"
  | "var";

const ALL_SECTIONS: SectionId[] = [
  "vol", "rates", "pricing", "hedge", "rebalance", "costs", "replay", "var",
];

const BarSize = () => (
  <Box data-setting="bar_size" sx={{ marginTop: 1 }}>
    <Typography variant="body2" sx={{ color: palette.text }}>
      Bar size: daily
    </Typography>
  </Box>
);

/** Ticker search box with Refresh, the status line and the VXN warning (02-pages §9.4). */
export function TickerControl() {
  const settings = store((st) => st.settings);
  const vxnApplies = store((st) => st.meta?.vxn_applies);
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [statusError, setStatusError] = useState(false);
  // Only the latest load may touch the store: an earlier one that finishes late is dropped.
  const latest = useRef(0);

  if (!settings) return null;
  const s = settings;

  const loadTicker = async ({ symbol, source }: TickerTarget, refresh = false): Promise<boolean> => {
    const mine = ++latest.current;
    setLoading(true);
    setStatus(`Loading ${symbol}…`);
    setStatusError(false);
    store.getState().setTickerLoading(true);
    try {
      if (source === "polygon") await postPolygonFetch({ ticker: symbol, refresh });
      const m = await getMeta(source, symbol);
      if (mine !== latest.current) return false;
      const prev = store.getState();
      const refreshing = symbol === prev.settings?.market.ticker && source === prev.settings?.market.source;
      // D88: a Refresh keeps the book; a switch carries only a preset, re-struck at the new prices.
      const matched = prev.book.preset;
      store.getState().initFromMeta(m);
      if (refreshing) store.getState().setLegs(prev.book.legs, prev.book.preset);
      else if (matched && m.presets[matched]) store.getState().applyPreset(matched);
      setStatus(null);
      return true;
    } catch (err) {
      if (mine !== latest.current) return false;
      setStatus(errorMessage(err));
      setStatusError(true);
      store.getState().setTickerLoading(false);
      return false;
    } finally {
      if (mine === latest.current) setLoading(false);
    }
  };

  return (
    <Box sx={{ marginBottom: 1.5 }}>
      <Row
        label="Ticker"
        control={
          <Box data-setting="market.ticker" sx={{ display: "flex" }}>
            <TickerSearch loaded={s.market.ticker} onLoad={loadTicker} />
          </Box>
        }
      />
      <Box sx={{ display: "flex", gap: 1 }}>
        <Button
          size="small"
          disabled={loading}
          onClick={() => loadTicker({ symbol: s.market.ticker, source: s.market.source }, true)}
          sx={{ color: palette.text }}
        >
          Refresh
        </Button>
      </Box>
      <Typography
        data-testid="polygon-status"
        variant="body2"
        sx={{ color: statusError ? color.semantic.loss : palette.text }}
      >
        {status ?? ""}
      </Typography>
      {vxnApplies === false && s.vol.source === "vxn" && (
        <Alert severity="warning">
          VXN is the Nasdaq-100 implied vol, not {s.market.ticker}'s. Use realized or EWMA for this ticker.
        </Alert>
      )}
    </Box>
  );
}

export function MultiplierControl() {
  const value = store((st) => st.settings?.market.multiplier);
  if (value === undefined) return null;
  return <Row label="Multiplier" control={<NumInput path="market.multiplier" value={value} bounds={BOUNDS["market.multiplier"]} />} />;
}

export default function SettingsRail({ sections = ALL_SECTIONS }: { sections?: SectionId[] }) {
  const { settings, meta } = store();

  if (!settings) {
    return (
      <Box sx={{ color: palette.text, fontFamily: "inherit", paddingTop: 3 }}>
        <Typography>Loading settings…</Typography>
      </Box>
    );
  }

  const s = settings;

  const volSources: [string, string][] = [
    ["vxn", "VXN"],
    ["realized", "Realized"],
    ["ewma", "EWMA"],
    ["manual", "Manual"],
  ];
  if (meta?.implied_vol != null || s.vol.source === "implied") {
    volSources.push(["implied", "Implied (option chain)"]);
  }

  const parts: Record<SectionId, ReactNode> = {
    vol: (
      <Section title="Vol" expanded={false}>
        <Row
          label="Source"
          control={
            <SelectField
              path="vol.source"
              value={s.vol.source}
              options={volSources}
            />
          }
        />
        {(s.vol.source === "realized" || s.vol.source === "ewma") && (
          <Row label="Realized window (days)" control={<NumInput path="vol.realized_window" value={s.vol.realized_window} bounds={BOUNDS["vol.realized_window"]} />} />
        )}
        {s.vol.source === "ewma" && (
          <Row label="EWMA λ" control={<NumInput path="vol.ewma_lambda" value={s.vol.ewma_lambda} bounds={BOUNDS["vol.ewma_lambda"]} />} />
        )}
        {s.vol.source === "manual" && (
          <Row label="Manual vol" control={<NumInput path="vol.manual" value={s.vol.manual} bounds={BOUNDS["vol.manual"]} />} />
        )}
        {meta?.implied_vol != null && s.vol.source === "implied" && (
          <Row
            key="implied"
            label="Implied vol"
            control={
              <Typography
                data-testid="vol-implied"
                variant="body2"
                title="At-the-money implied vol of the listed expiry nearest 30 days out, from the latest session."
                sx={{ color: palette.text, whiteSpace: "nowrap" }}
              >
                {fmtDecPct(s.vol.implied)}
              </Typography>
            }
          />
        )}
        <Row label="Vol shift (pts)" control={<NumInput path="vol.shift_pts" value={s.vol.shift_pts} />} />
      </Section>
    ),
    rates: (
      <Section title="Rates" expanded>
        <Row
          label="Rate"
          control={
            <SelectField
              path="market.rate_mode"
              value={s.market.rate_mode}
              options={[["data", "Data (3-month T-bill)"], ["manual", "Manual"]]}
            />
          }
        />
        {s.market.rate_mode === "manual" && (
          <Row label="Manual rate" control={<NumInput path="market.rate_manual" value={s.market.rate_manual} percent />} />
        )}
        <Row label="Dividend yield" control={<NumInput path="market.q" value={s.market.q} percent />} />
        <BarSize />
      </Section>
    ),
    pricing: (
      <Section title="Pricing" expanded={false}>
        <Row label="Tree steps" control={<NumInput path="pricing.tree_steps" value={s.pricing.tree_steps} bounds={BOUNDS["pricing.tree_steps"]} />} />
      </Section>
    ),
    hedge: (
      <Section title="Hedge" expanded={false}>
        <Row
          label="Mode"
          control={
            <SelectField path="hedge.mode" value={s.hedge.mode} options={[["none", "None"], ["delta", "Delta"]]} />
          }
        />
        <Row
          label="Target"
          control={
            <SelectField path="hedge.target" value={s.hedge.target} options={[["zero", "Zero delta = zero"], ["band_edge", "Band edge = band_edge"]]} />
          }
        />
      </Section>
    ),
    rebalance: (
      <Section title="Rebalance" expanded={false}>
        <Row
          label="Trigger"
          control={
            <SelectField
              path="rebalance.trigger"
              value={s.rebalance.trigger}
              options={[["schedule", "Schedule"], ["band", "Band"], ["either", "Either"]]}
            />
          }
        />
        <Row label="Every N" control={<NumInput path="rebalance.every_n" value={s.rebalance.every_n} bounds={BOUNDS["rebalance.every_n"]} />} />
        <Row
          label="Unit"
          control={
            <SelectField
              path="rebalance.unit"
              value={s.rebalance.unit}
              options={[["rolls", "option rolls"], ["days", "days"], ["weeks", "weeks"], ["months", "months"], ["years", "years"]]}
            />
          }
        />
        <Row label="Band (Δ units)" control={<NumInput path="rebalance.band_units" value={s.rebalance.band_units} bounds={BOUNDS["rebalance.band_units"]} />} />
        <BarSize />
      </Section>
    ),
    costs: (
      <Section title="Costs" expanded={false}>
        <Row label="Hedge cost (bp)" control={<NumInput path="costs.hedge_bp" value={s.costs.hedge_bp} bounds={BOUNDS["costs.hedge_bp"]} />} />
        <Row label="Option cost (% of price)" control={<NumInput path="costs.option_pct" value={s.costs.option_pct} bounds={BOUNDS["costs.option_pct"]} />} />
      </Section>
    ),
    replay: (
      <Section title="Replay" expanded={false}>
        <Row
          label="At expiry"
          control={
            <SelectField path="replay.at_expiry" value={s.replay.at_expiry} options={[["roll", "Roll"], ["stop", "Stop"]]} />
          }
        />
        <Row
          label="After early exercise"
          control={
            <SelectField
              path="replay.after_exercise"
              value={s.replay.after_exercise}
              options={[["wait", "Wait for expiry"], ["same_day", "Rebuy same day"]]}
              disabled={s.replay.at_expiry === "stop"}
            />
          }
        />
      </Section>
    ),
    var: (
      <Section title="VaR" expanded={false}>
        <Row label="Horizon (days)" control={<NumInput path="var.horizon_days" value={s.var.horizon_days} bounds={BOUNDS["var.horizon_days"]} />} />
        <Row label="Window (days)" control={<NumInput path="var.window" value={s.var.window} bounds={BOUNDS["var.window"]} />} />
      </Section>
    ),
  };

  return (
    <Box
      sx={{
        width: "100%",
        display: "flex",
        flexDirection: "column",
        gap: 1,
        fontFamily: "inherit",
        color: palette.text,
      }}
    >
      {sections.map((id) => (
        <Fragment key={id}>{parts[id]}</Fragment>
      ))}

      <Button
        size="medium"
        onClick={() => store.getState().resetToDefaults()}
        sx={{ marginTop: 1, color: palette.accent }}
      >
        Reset to defaults
      </Button>
    </Box>
  );
}
