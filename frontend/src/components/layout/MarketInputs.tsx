/** "Market inputs" button and its panel (02-pages §1): the vol, rate and pricing
 * settings, closed by default. The panel takes a full row of the market bar. */
import { useState } from "react";
import { Box, Button, TextField, Typography } from "@mui/material";
import SettingsRail from "../options/SettingsRail";
import { useOptionsStore } from "../../stores/optionsStore";
import { color, radius } from "../../theme/tokens";

export default function MarketInputs() {
  const [open, setOpen] = useState(false);
  const meta = useOptionsStore((s) => s.meta);
  const asOf = useOptionsStore((s) => s.book.as_of);
  const setAsOf = useOptionsStore((s) => s.setAsOf);
  return (
    <>
      <Button
        size="small"
        aria-expanded={open}
        aria-controls="market-inputs"
        onClick={() => setOpen((o) => !o)}
        endIcon={<span aria-hidden>{open ? "▴" : "▾"}</span>}
        sx={{ color: color.text.secondary }}
      >
        Market inputs
      </Button>
      {open && (
        <Box
          id="market-inputs"
          data-testid="market-inputs"
          sx={{
            flex: "1 0 100%",
            p: 1.5,
            border: `1px solid ${color.border.subtle}`,
            borderRadius: `${radius.md}px`,
            bgcolor: color.bg.surface,
          }}
        >
          {meta && (
            <Box sx={{ mb: 1.5 }}>
              <TextField
                size="small"
                label="Valuation date"
                value={asOf ?? ""}
                onChange={(e) => setAsOf(e.target.value === "" ? null : e.target.value)}
                slotProps={{
                  inputLabel: { shrink: true },
                  htmlInput: { "aria-label": "as of", type: "date", min: meta.first_date, max: meta.last_date },
                }}
              />
              <Typography variant="caption" sx={{ color: color.text.muted, display: "block" }}>
                Blank = latest day. A past date prices every page as of that day; the chain then shows model prices only.
              </Typography>
            </Box>
          )}
          <Box
            sx={{
              // The rail is one column of sections; lay them out in a wrapping grid here.
              "& > div": {
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
                alignItems: "start",
                gap: 1.5,
              },
              "& > div > button": { gridColumn: "1 / -1", justifySelf: "start", mt: 0 },
            }}
          >
            <SettingsRail sections={["vol", "rates", "pricing"]} />
          </Box>
        </Box>
      )}
    </>
  );
}
