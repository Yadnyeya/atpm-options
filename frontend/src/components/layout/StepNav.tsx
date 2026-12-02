/** Step bar (02-pages §1): the three pages in order, the current one marked, the
 * Strategy link carrying the leg count. Display only. */
import { Fragment } from "react";
import { Box, Link as MuiLink, Typography } from "@mui/material";
import { NavLink } from "react-router-dom";
import { useOptionsStore } from "../../stores/optionsStore";
import { color, radius } from "../../theme/tokens";

const STEPS = [
  { id: "market", to: "/market", label: "Market" },
  { id: "strategy", to: "/strategy", label: "Strategy" },
  { id: "risk", to: "/risk", label: "Risk" },
] as const;

export default function StepNav() {
  const legs = useOptionsStore((s) => s.book.legs.length);

  return (
    <Box
      component="nav"
      aria-label="steps"
      sx={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 1, px: 2, py: 1 }}
    >
      <Typography variant="h6" sx={{ color: color.text.primary, mr: 2 }}>
        Options Lab
      </Typography>
      {STEPS.map((s, i) => (
        <Fragment key={s.id}>
          {i > 0 && (
            <Typography aria-hidden sx={{ color: color.text.muted }}>
              →
            </Typography>
          )}
          <MuiLink
            component={NavLink}
            to={s.to}
            underline="none"
            data-testid={`step-${s.id}`}
            sx={{
              px: 1.5,
              py: 0.5,
              borderRadius: `${radius.md}px`,
              border: `1px solid ${color.border.subtle}`,
              color: color.text.secondary,
              whiteSpace: "nowrap",
              "&[aria-current=page]": { color: color.text.primary, bgcolor: color.bg.selected },
            }}
          >
            {i + 1} {s.label}
            {s.id === "strategy" && ` · ${legs} ${legs === 1 ? "leg" : "legs"}`}
          </MuiLink>
        </Fragment>
      ))}
    </Box>
  );
}
