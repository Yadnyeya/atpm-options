/** Market bar (02-pages §1): ticker, past-date tag, read-only readouts from the
 * page-level /greeks result, and the "Market inputs" panel. At most one row high
 * with the panel closed (it wraps only for the status line or the VXN warning).
 * Display only: no maths. */
import { Box, IconButton, Typography } from "@mui/material";
import { useOptionsStore } from "../../stores/optionsStore";
import { TickerControl } from "../options/SettingsRail";
import { fmtDecPct, fmtNum } from "../../utils/format";
import { alpha, color, radius } from "../../theme/tokens";
import type { GreeksResult } from "../../types/options";
import MarketInputs from "./MarketInputs";

const VOL_LABEL = { vxn: "VXN", realized: "Realized", ewma: "EWMA", manual: "Manual", implied: "Implied" } as const;

export default function MarketBar({ greeks }: { greeks?: GreeksResult }) {
  const meta = useOptionsStore((s) => s.meta);
  const asOf = useOptionsStore((s) => s.book.as_of);
  const setAsOf = useOptionsStore((s) => s.setAsOf);
  const volSource = useOptionsStore((s) => s.settings?.vol.source);
  const stale = useOptionsStore((s) => s.tickerLoading);

  if (!meta) return null;

  const readouts = [
    ["spot", `Spot ${fmtNum(greeks?.spot)}`],
    ["vol", `Vol ${fmtDecPct(greeks?.sigma)}${volSource ? ` (${VOL_LABEL[volSource]})` : ""}`],
    ["rate", `Rate ${fmtDecPct(greeks?.rate, 2)}`],
    ["q", `Dividend ${fmtDecPct(greeks?.q, 2)}`],
  ] as const;

  return (
    <Box
      data-testid="market-bar"
      data-stale={stale ? "true" : "false"}
      sx={{
        display: "flex",
        alignItems: "center",
        flexWrap: "wrap",
        gap: 2,
        px: 2,
        py: 1,
        minWidth: 0,
        borderTop: `1px solid ${color.border.subtle}`,
        borderBottom: `1px solid ${color.border.subtle}`,
        // TickerControl stacks its parts; put them on one line in the bar.
        "& > div:first-of-type": { display: "flex", alignItems: "center", flexWrap: "wrap", gap: 1, mb: 0 },
        "& > div:first-of-type > div": { mb: 0 },
        "& > div:first-of-type .MuiAlert-root": { py: 0 },
      }}
    >
      <TickerControl />
      {asOf && (
        <Box
          data-testid="asof-tag"
          sx={{
            display: "flex", alignItems: "center", gap: 0.5, pl: 1.25, pr: 0.25, whiteSpace: "nowrap",
            border: `1px solid ${color.brand.teal}`, borderRadius: `${radius.pill}px`, fontSize: 13,
            bgcolor: alpha(color.brand.teal, 0.08), color: color.text.primary,
          }}
        >
          As of {asOf}
          <IconButton size="small" aria-label="Back to latest" onClick={() => setAsOf(null)} sx={{ p: 0.25, fontSize: 14 }}>
            ×
          </IconButton>
        </Box>
      )}
      {readouts.map(([id, text]) => (
        <Typography
          key={id}
          data-testid={`readout-${id}`}
          sx={{ color: color.text.secondary, whiteSpace: "nowrap", opacity: stale ? 0.4 : 1 }}
        >
          {text}
        </Typography>
      ))}
      <MarketInputs />
    </Box>
  );
}
