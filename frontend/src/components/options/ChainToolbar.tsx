/** Filter row of the Market page (02-pages §10.3): expiry, strike range, unit, columns, status, legend, vol panel. */
import { useState, type ReactNode } from "react";
import {
  Box, Button, Checkbox, FormControlLabel, IconButton, InputAdornment, MenuItem, Popover, Select, TextField,
  Tooltip, Typography,
} from "@mui/material";
import { CHAIN_COLS, useOptionsStore, type ChainView } from "../../stores/optionsStore";
import { fmtDate, fmtStrike, fmtTime } from "../../utils/format";
import { alpha, color, radius } from "../../theme/tokens";
import type { ChainResult } from "../../types/options";
import { COLS, hasData } from "./chainColumns";

/** Expiry dropdown. `setting` marks it for the settings coverage (full mode only). */
export function ExpiryPicker({ data, setting }: { data: ChainResult; setting?: string }) {
  const setChainView = useOptionsStore((s) => s.setChainView);
  return (
    <Select
      size="small"
      data-testid="chain-expiry"
      data-setting={setting}
      value={data.expiry}
      onChange={(e) => setChainView({ expiry: e.target.value })}
      sx={{ minWidth: 190, fontSize: 13, borderRadius: `${radius.pill}px` }}
    >
      {data.expiries.map((e) => (
        <MenuItem key={e.expiry} value={e.expiry}>{`${fmtDate(e.expiry)} · ${e.tenor_days}d`}</MenuItem>
      ))}
    </Select>
  );
}

/** Whole numbers in [lo, hi], or null. */
const wholeIn = (t: string, lo: number, hi: number): number | null =>
  /^\d+$/.test(t.trim()) && Number(t) >= lo && Number(t) <= hi ? Number(t) : null;

interface BoxDef {
  setting: string;
  label: string;
  width: number;
  hint?: string;
  unit?: (v: ChainView) => string;
  show: (v: ChainView, d: ChainResult) => string;
  parse: (text: string, v: ChainView) => Partial<ChainView> | null;
}

const BOXES: BoxDef[] = [
  {
    setting: "chain.tenors", label: "Expiries (days)", width: 130,
    show: (v) => v.tenors.join(","),
    parse: (t) => {
      const n = t.split(",").map((s) => wholeIn(s, 1, 730));
      return n.length >= 1 && n.length <= 6 && n.every((x) => x !== null) ? { tenors: n as number[] } : null;
    },
  },
  {
    setting: "chain.width", label: "Strike range ±", width: 128,
    hint: "Only strikes within this distance of the current price are listed.",
    unit: () => "$",
    show: (v, d) => String(v.width_usd ?? Math.round(d.range_usd)),
    parse: (t) => {
      const n = Number(t);
      return t.trim() !== "" && n > 0 ? { width_usd: n } : null;
    },
  },
];

function Dot({ live }: { live: boolean }) {
  return (
    <Box
      data-live={String(live)}
      sx={{
        width: 8, height: 8, borderRadius: "50%", flexShrink: 0,
        bgcolor: live ? color.semantic.profit : color.text.muted,
        ...(live ? { animation: "chainPulse 1.5s ease-in-out infinite" } : {}),
        "@keyframes chainPulse": { "0%, 100%": { opacity: 1 }, "50%": { opacity: 0.25 } },
      }}
    />
  );
}

function statusText(d: ChainResult): string {
  if (d.provider === "yahoo") return `Delayed ${d.delayed_minutes} min · updated ${fmtTime(d.fetched_at)}`;
  if (d.provider === "polygon") return `End of day (Polygon) · ${d.market_session}`;
  return "Model prices";
}

function ColumnsMenu({ data }: { data: ChainResult }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const picked = useOptionsStore((s) => s.chainView.columns);
  const setChainView = useOptionsStore((s) => s.setChainView);
  const toggle = (id: (typeof CHAIN_COLS)[number]) =>
    setChainView({ columns: CHAIN_COLS.filter((c) => (c === id ? !picked.includes(c) : picked.includes(c))) });
  return (
    <>
      <Button size="small" variant="outlined" data-testid="chain-columns" onClick={(e) => setAnchor(e.currentTarget)}>
        Columns ▾
      </Button>
      <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)}>
        <Box sx={{ display: "flex", flexDirection: "column", p: 1.5 }}>
          {CHAIN_COLS.map((id) => (
            <FormControlLabel
              key={id}
              label={COLS[id].label}
              disabled={!hasData(data.rows, id)}
              control={<Checkbox size="small" checked={picked.includes(id)} onChange={() => toggle(id)} />}
            />
          ))}
        </Box>
      </Popover>
    </>
  );
}

export default function ChainToolbar({ data, onRefresh }: { data: ChainResult; onRefresh: () => void }) {
  const chainView = useOptionsStore((s) => s.chainView);
  const setChainView = useOptionsStore((s) => s.setChainView);
  const [draft, setDraft] = useState<Record<string, string>>({});

  const box = (b: BoxDef): ReactNode => {
    const field = (
      <TextField
        key={b.setting}
        data-setting={b.setting}
        size="small"
        label={b.label}
        sx={{ width: b.width }}
        value={draft[b.setting] ?? b.show(chainView, data)}
        onChange={(e) => setDraft({ ...draft, [b.setting]: e.target.value })}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
        onBlur={() => {
          const patch = b.setting in draft ? b.parse(draft[b.setting], chainView) : null;
          if (patch) setChainView(patch);
          setDraft(({ [b.setting]: _drop, ...rest }) => rest);
        }}
        slotProps={
          b.unit ? { input: { endAdornment: <InputAdornment position="end">{b.unit(chainView)}</InputAdornment> } } : undefined
        }
      />
    );
    return b.hint ? <Tooltip key={b.setting} title={b.hint} describeChild placement="top">{field}</Tooltip> : field;
  };

  const live = data.refresh_seconds != null;
  return (
    <Box sx={{ mb: 1.5 }}>
      <Box sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 1 }}>
        <ExpiryPicker data={data} setting="chain.expiry" />
        {data.source === "model" && box(BOXES[0])}
        {box(BOXES[1])}
        <ColumnsMenu data={data} />
        <Box sx={{ flex: 1 }} />
        <Box
          data-testid="chain-status"
          data-live={String(live)}
          sx={{ display: "flex", alignItems: "center", gap: 0.75, fontSize: 12, color: color.text.secondary }}
        >
          <Dot live={live} />
          {statusText(data)}
          <IconButton size="small" aria-label="Refresh quotes" onClick={onRefresh} sx={{ fontSize: 16 }}>⟳</IconButton>
        </Box>
        <Box
          data-testid="chain-itm-legend"
          sx={{ display: "flex", alignItems: "center", gap: 0.75, fontSize: 12, color: color.text.secondary }}
        >
          <Box
            sx={{
              width: 12, height: 12, bgcolor: alpha(color.brand.teal, 0.08),
              boxShadow: `inset 2px 0 0 ${color.brand.teal}`,
            }}
          />
          In the money
        </Box>
      </Box>
      {data.rows.length > 0 && (
        <Typography data-testid="chain-range-note" variant="caption" sx={{ display: "block", mt: 0.5, color: color.text.secondary }}>
          {data.rows.length === 1
            ? `Showing 1 strike: ${fmtStrike(data.rows[0].strike)}.`
            : `Showing ${data.rows.length} strikes: ${fmtStrike(data.rows[0].strike)} to ${fmtStrike(data.rows[data.rows.length - 1].strike)}.`}
          {data.capped && " Only the 201 nearest the price are listed; narrow the range to see them all."}
        </Typography>
      )}
      {data.provider === "yahoo" && (
        <Typography variant="caption" sx={{ display: "block", color: color.text.muted }}>
          Options data delayed by {data.delayed_minutes} minutes.
        </Typography>
      )}
    </Box>
  );
}
