import { useEffect, useRef } from "react";
import { Box, Link as MuiLink } from "@mui/material";
import { Link } from "react-router-dom";
import BookPanel from "../../components/options/BookPanel";
import ChainPanel from "../../components/options/ChainPanel";
import StrategyTab from "../../components/options/StrategyTab";
import { useOptionsStore } from "../../stores/optionsStore";
import { color, radius } from "../../theme/tokens";
import type { GreeksResult } from "../../types/options";

export interface StrategyPageProps { data?: GreeksResult; isLoading: boolean; error: unknown }

/** Strategy step: the position builder, an add-only chain, the payoff and odds, then on to Risk. */
export default function StrategyPage({ data, isLoading, error }: StrategyPageProps) {
  const pickTarget = useOptionsStore((s) => s.pickTarget);
  const chainBox = useRef<HTMLDetailsElement>(null);
  // Pressing Pick opens the chain it picks from (02-pages §13).
  useEffect(() => {
    const d = chainBox.current;
    if (pickTarget === null || !d) return;
    d.open = true;
    d.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [pickTarget]);

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
      <BookPanel greeks={data} />
      <Box
        component="details"
        ref={chainBox}
        data-testid="add-from-chain"
        sx={{
          p: 1.5,
          border: `1px solid ${color.border.subtle}`,
          borderRadius: `${radius.md}px`,
          bgcolor: color.bg.surface,
        }}
      >
        <Box component="summary" sx={{ cursor: "pointer", color: color.text.secondary }}>
          Add from chain
        </Box>
        <Box sx={{ mt: 1 }}>
          <ChainPanel mode="compact" />
        </Box>
      </Box>
      <StrategyTab data={data} isLoading={isLoading} error={error} />
      <MuiLink
        component={Link}
        to="/risk"
        data-testid="next-risk"
        underline="hover"
        sx={{ alignSelf: "flex-end", color: color.brand.teal }}
      >
        Next: Risk
      </MuiLink>
    </Box>
  );
}
