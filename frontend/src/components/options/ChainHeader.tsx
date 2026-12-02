/** Quote header of the Market page (02-pages §10.3): name, price, signed change, market state. */
import { Box, Typography } from "@mui/material";
import { fmtDate, fmtMarketTime, fmtNum, fmtSigned } from "../../utils/format";
import { color, pnlColor } from "../../theme/tokens";
import type { ChainResult, MarketState } from "../../types/options";

const STATE: Record<MarketState, string> = {
  closed: "Market closed", open: "Market open", pre: "Pre-market", post: "After hours",
};

export default function ChainHeader({ data, ticker }: { data: ChainResult; ticker?: string }) {
  const q = data.quote;
  const tone = pnlColor(q?.change);
  const when = !q
    ? `Last close ${fmtDate(data.as_of)}`
    : `${q.market_state === "closed" ? "At close" : "As of"} ${fmtMarketTime(q.time)} ET · ${STATE[q.market_state]}`;
  return (
    <Box
      data-testid="chain-header"
      sx={{ display: "flex", alignItems: "baseline", gap: 1.5, flexWrap: "wrap", mb: 1.5 }}
    >
      <Typography variant="h6" component="span" sx={{ fontWeight: 700 }}>{ticker}</Typography>
      {q?.name && <Typography component="span" sx={{ color: color.text.secondary }}>{q.name}</Typography>}
      <Typography component="span" sx={{ fontSize: 24, fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>
        {fmtNum(q ? q.price : data.spot, 2)}
      </Typography>
      {q && (
        <Typography component="span" sx={{ color: tone, fontVariantNumeric: "tabular-nums" }}>
          {fmtSigned(q.change, 2)} ({fmtSigned(q.change_pct, 2)}%)
        </Typography>
      )}
      <Typography component="span" variant="caption" sx={{ color: color.text.muted }}>{when}</Typography>
    </Box>
  );
}
