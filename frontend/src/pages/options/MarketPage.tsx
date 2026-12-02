/** Market page (02-pages §10.3): the Yahoo-style chain, full width. */
import { Box } from "@mui/material";
import ChainPanel from "../../components/options/ChainPanel";
import { color, radius } from "../../theme/tokens";

export default function MarketPage() {
  return (
    <Box
      sx={{
        p: 2,
        border: `1px solid ${color.border.subtle}`,
        borderRadius: `${radius.md}px`,
        bgcolor: color.bg.surface,
      }}
    >
      <ChainPanel />
    </Box>
  );
}
