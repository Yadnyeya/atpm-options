/** Risk page (D87): position strip, then four sections read top to bottom, Delta hedge, Trade record (D96), VaR and Stress test (D105).
 * Delta hedge and VaR have their settings in a 260 px rail on the left; the trade record has none. Nothing is computed here; an empty book mounts no section. */
import type { ReactNode } from "react";
import { Box, Typography } from "@mui/material";
import { useOptionsStore } from "../../stores/optionsStore";
import type { GreeksResult } from "../../types/options";
import { color } from "../../theme/tokens";
import PositionStrip from "../../components/options/PositionStrip";
import SettingsRail, { type SectionId } from "../../components/options/SettingsRail";
import HedgeReplayTab from "../../components/options/HedgeReplayTab";
import TradeRecord from "../../components/options/TradeRecord";
import VarStressTab from "../../components/options/VarStressTab";
import StressTable from "../../components/options/StressTable";

export interface RiskPageProps { data?: GreeksResult; isLoading: boolean; error: unknown }

function RiskSection({ id, title, rail, children }: { id: string; title: string; rail?: SectionId[]; children: ReactNode }) {
  return (
    <Box component="section" sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography variant="h6" component="h2" sx={{ color: color.text.primary }}>
        {title}
      </Typography>
      {rail ? (
        <Box sx={{ display: "grid", gridTemplateColumns: "260px minmax(0, 1fr)", gap: 2, alignItems: "start" }}>
          <Box component="aside" data-testid={`${id}-rail`}>
            <SettingsRail sections={rail} />
          </Box>
          <Box sx={{ minWidth: 0 }}>{children}</Box>
        </Box>
      ) : (
        <Box sx={{ minWidth: 0 }}>{children}</Box>
      )}
    </Box>
  );
}

export default function RiskPage({ data }: RiskPageProps) {
  const hasLegs = useOptionsStore((s) => s.book.legs.length > 0);

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <PositionStrip greeks={data} />
      {!hasLegs ? (
        <Typography sx={{ color: color.text.secondary }}>
          Risk needs a position. Add legs in Strategy first.
        </Typography>
      ) : (
        <>
          <RiskSection id="hedge" title="Delta hedge" rail={["hedge", "rebalance", "costs", "replay"]}>
            <HedgeReplayTab />
          </RiskSection>
          <RiskSection id="trades" title="Trade record">
            <TradeRecord />
          </RiskSection>
          <RiskSection id="var" title="VaR" rail={["var"]}>
            <VarStressTab />
          </RiskSection>
          <RiskSection id="stress" title="Stress test">
            <StressTable />
          </RiskSection>
        </>
      )}
    </Box>
  );
}
