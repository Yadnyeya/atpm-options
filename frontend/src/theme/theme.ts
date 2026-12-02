/**
 * My Quant MUI theme — dark trading terminal.
 *
 * Every value here comes from ./tokens.ts. Do not add a hex or a font stack
 * to this file; add a token and reference it.
 *
 *  - One typeface: JetBrains Mono, UI and data alike.
 *  - Neutral near-black surfaces, razor 1px borders, teal for the one live thing.
 *  - Glass only on floating surfaces (menus, popovers, dialogs, chat).
 */

import { createTheme, type ThemeOptions } from "@mui/material/styles";
import {
  FONT_MONO,
  alpha,
  color,
  cssVars,
  font,
  glass,
  motion,
  radius,
  shadow,
  tokens,
  type GlassTier,
} from "./tokens";

/* ------------------------------------------------------------------ */
/*  Module augmentation                                                */
/* ------------------------------------------------------------------ */

type GlassNamespace = {
  heavy: GlassTier;
  medium: GlassTier;
  subtle: GlassTier;
  heavyTinted: GlassTier;
  mediumTinted: GlassTier;
  subtleTinted: GlassTier;
};

type MetricVariant = {
  fontSize: string;
  fontWeight: number;
  lineHeight: number;
  letterSpacing?: string;
  fontFeatureSettings?: string;
};

type LabelVariant = {
  fontSize: string;
  fontWeight: number;
  letterSpacing: string;
  textTransform: "uppercase";
  lineHeight: number;
};

declare module "@mui/material/styles" {
  interface Palette {
    glass: {
      surface1: string;
      surface2: string;
      surface3: string;
      border: string;
      borderHover: string;
      glow: string;
      glowStrong: string;
    };
    profit: Palette["primary"];
    loss: Palette["primary"];
  }
  interface PaletteOptions {
    glass?: Palette["glass"];
    profit?: PaletteOptions["primary"];
    loss?: PaletteOptions["primary"];
  }
  interface Theme {
    glass: GlassNamespace;
    tokens: typeof tokens;
  }
  interface ThemeOptions {
    glass?: GlassNamespace;
    tokens?: typeof tokens;
  }
  interface TypographyVariants {
    metricXL: MetricVariant;
    metricLG: MetricVariant;
    metricMD: MetricVariant;
    label: LabelVariant;
  }
  interface TypographyVariantsOptions {
    metricXL?: MetricVariant;
    metricLG?: MetricVariant;
    metricMD?: MetricVariant;
    label?: LabelVariant;
  }
}

declare module "@mui/material/Typography" {
  interface TypographyPropsVariantOverrides {
    metricXL: true;
    metricLG: true;
    metricMD: true;
    label: true;
  }
}

declare module "@mui/material/Button" {
  interface ButtonPropsColorOverrides {
    profit: true;
    loss: true;
  }
}
declare module "@mui/material/Chip" {
  interface ChipPropsColorOverrides {
    profit: true;
    loss: true;
  }
}

/* ------------------------------------------------------------------ */
/*  Typography                                                         */
/* ------------------------------------------------------------------ */

const typography: ThemeOptions["typography"] = {
  fontFamily: FONT_MONO,
  fontWeightLight: font.weight.light,
  fontWeightRegular: font.weight.regular,
  fontWeightMedium: font.weight.medium,
  fontWeightBold: font.weight.bold,
  h1: { fontSize: "2.25rem", fontWeight: 700, letterSpacing: font.tracking.tight, lineHeight: 1.1 },
  h2: { fontSize: "1.75rem", fontWeight: 700, letterSpacing: font.tracking.tight, lineHeight: 1.15 },
  h3: { fontSize: "1.375rem", fontWeight: 600, letterSpacing: font.tracking.snug, lineHeight: 1.2 },
  h4: { fontSize: "1.125rem", fontWeight: 600, letterSpacing: font.tracking.snug, lineHeight: 1.3 },
  h5: { fontSize: "1rem", fontWeight: 600, letterSpacing: font.tracking.snug, lineHeight: 1.35 },
  h6: { fontSize: "0.875rem", fontWeight: 600, letterSpacing: font.tracking.normal, lineHeight: 1.4 },
  subtitle1: { fontSize: "0.9375rem", fontWeight: 500, lineHeight: 1.5 },
  subtitle2: { fontSize: "0.8125rem", fontWeight: 500, lineHeight: 1.5 },
  body1: { fontSize: "0.875rem", fontWeight: 400, lineHeight: 1.6, letterSpacing: font.tracking.normal },
  body2: { fontSize: "0.8125rem", fontWeight: 400, lineHeight: 1.55, letterSpacing: font.tracking.normal },
  button: { fontSize: "0.8125rem", fontWeight: 600, letterSpacing: "0.01em", textTransform: "none" },
  caption: { fontSize: "0.6875rem", fontWeight: 500, letterSpacing: "0.02em", lineHeight: 1.4 },
  overline: {
    fontSize: "0.625rem",
    fontWeight: 600,
    letterSpacing: font.tracking.wider,
    textTransform: "uppercase",
    lineHeight: 1.4,
  },
  /* Metric variants: tabular numerals so stacked numbers align. */
  metricXL: { fontSize: "2.5rem", fontWeight: 600, lineHeight: 1.05, letterSpacing: font.tracking.tight, fontFeatureSettings: font.numeric },
  metricLG: { fontSize: "1.625rem", fontWeight: 600, lineHeight: 1.1, letterSpacing: font.tracking.snug, fontFeatureSettings: font.numeric },
  metricMD: { fontSize: "1.0625rem", fontWeight: 500, lineHeight: 1.2, fontFeatureSettings: font.numeric },
  /* Section eyebrow / table header. */
  label: { fontSize: "0.6875rem", fontWeight: 500, letterSpacing: font.tracking.wide, textTransform: "uppercase", lineHeight: 1.3 },
};

/* ------------------------------------------------------------------ */
/*  Shadows (25 slots MUI expects; we only differentiate a few)        */
/* ------------------------------------------------------------------ */

const shadows = [
  "none",
  shadow.sm,
  shadow.sm,
  shadow.md,
  shadow.md,
  shadow.md,
  shadow.md,
  shadow.md,
  shadow.lg,
  shadow.lg,
  shadow.lg,
  shadow.lg,
  shadow.lg,
  shadow.lg,
  shadow.lg,
  shadow.lg,
  shadow.xl,
  shadow.xl,
  shadow.xl,
  shadow.xl,
  shadow.xl,
  shadow.xl,
  shadow.xl,
  shadow.xl,
  shadow.xl,
] as unknown as ThemeOptions["shadows"];

/* ------------------------------------------------------------------ */
/*  Component overrides                                                */
/* ------------------------------------------------------------------ */

const t = {
  fast: `${motion.duration.fast}ms ${motion.ease.out}`,
  base: `${motion.duration.base}ms ${motion.ease.out}`,
};

const components: ThemeOptions["components"] = {
  MuiCssBaseline: {
    styleOverrides: {
      ":root": cssVars,
      "*, *::before, *::after": { boxSizing: "border-box" },
      "pre, code, kbd, samp": { fontFamily: FONT_MONO },
      html: { colorScheme: "dark" },
      body: {
        margin: 0,
        backgroundColor: color.bg.base,
        color: color.text.primary,
        fontFamily: FONT_MONO,
        WebkitFontSmoothing: "antialiased",
        MozOsxFontSmoothing: "grayscale",
        textRendering: "optimizeLegibility",
      },
      "#root": { minHeight: "100vh" },
      "::selection": { background: alpha(color.brand.teal, 0.28), color: color.text.primary },
      "::-webkit-scrollbar": { width: 6, height: 6 },
      "::-webkit-scrollbar-track": { background: "transparent" },
      "::-webkit-scrollbar-thumb": { background: color.border.strong, borderRadius: radius.pill },
      "::-webkit-scrollbar-thumb:hover": { background: alpha(color.brand.teal, 0.45) },
      ":focus-visible": {
        outline: `2px solid ${alpha(color.brand.teal, 0.7)}`,
        outlineOffset: 2,
      },
      ".num, .mono, .price, .pct": { fontVariantNumeric: "tabular-nums" },
      ".profit": { color: color.semantic.profit },
      ".loss": { color: color.semantic.loss },
      "@media (prefers-reduced-motion: reduce)": {
        "*, *::before, *::after": {
          animationDuration: "0.01ms !important",
          animationIterationCount: "1 !important",
          transitionDuration: "0.01ms !important",
          scrollBehavior: "auto !important",
        },
      },
    },
  },

  MuiButton: {
    defaultProps: { disableElevation: true },
    styleOverrides: {
      root: {
        borderRadius: radius.sm,
        padding: "6px 14px",
        minHeight: 32,
        transition: `background-color ${t.fast}, border-color ${t.fast}, color ${t.fast}, box-shadow ${t.fast}, transform ${t.fast}`,
        "&:active": { transform: "scale(0.98)" },
      },
      sizeSmall: { padding: "3px 10px", minHeight: 26, fontSize: "0.75rem" },
      containedPrimary: {
        color: color.text.inverse,
        "&:hover": { backgroundColor: color.brand.tealBright, boxShadow: shadow.glow },
      },
      outlined: {
        borderColor: color.border.default,
        "&:hover": { borderColor: alpha(color.brand.teal, 0.45), backgroundColor: alpha(color.brand.teal, 0.06) },
      },
      text: { "&:hover": { backgroundColor: alpha("#FFFFFF", 0.04) } },
    },
  },

  MuiIconButton: {
    styleOverrides: {
      root: {
        borderRadius: radius.sm,
        transition: `background-color ${t.fast}, color ${t.fast}`,
        "&:hover": { backgroundColor: alpha("#FFFFFF", 0.05) },
      },
    },
  },

  MuiCard: {
    styleOverrides: {
      root: {
        borderRadius: radius.lg,
        backgroundColor: color.bg.surface,
        backgroundImage: "none",
        border: `1px solid ${color.border.subtle}`,
        boxShadow: "none",
        transition: `border-color ${t.base}, box-shadow ${t.base}`,
        "&:hover": { borderColor: color.border.default },
      },
    },
  },
  MuiCardContent: {
    styleOverrides: { root: { padding: 20, "&:last-child": { paddingBottom: 20 } } },
  },

  MuiPaper: {
    styleOverrides: {
      root: {
        backgroundColor: color.bg.surface,
        backgroundImage: "none",
        borderRadius: radius.lg,
      },
      outlined: { border: `1px solid ${color.border.subtle}` },
    },
  },

  MuiAppBar: {
    styleOverrides: {
      root: {
        ...glass.heavy,
        boxShadow: "none",
        border: "none",
        borderBottom: `1px solid ${color.border.subtle}`,
        backgroundImage: "none",
      },
    },
  },

  MuiDrawer: {
    styleOverrides: {
      paper: {
        backgroundColor: color.bg.surface,
        backgroundImage: "none",
        borderRight: `1px solid ${color.border.subtle}`,
        borderRadius: 0,
      },
    },
  },

  MuiChip: {
    styleOverrides: {
      root: {
        borderRadius: radius.xs,
        height: 22,
        fontSize: "0.6875rem",
        fontWeight: 600,
        letterSpacing: "0.02em",
      },
      outlined: { borderColor: color.border.default },
      label: { paddingLeft: 8, paddingRight: 8 },
    },
  },

  MuiOutlinedInput: {
    styleOverrides: {
      root: {
        borderRadius: radius.sm,
        backgroundColor: color.bg.raised,
        fontSize: "0.875rem",
        transition: `box-shadow ${t.fast}`,
        "& .MuiOutlinedInput-notchedOutline": {
          borderColor: color.border.default,
          transition: `border-color ${t.fast}`,
        },
        "&:hover .MuiOutlinedInput-notchedOutline": { borderColor: color.border.strong },
        "&.Mui-focused .MuiOutlinedInput-notchedOutline": {
          borderWidth: 1,
          borderColor: color.border.focus,
        },
        "&.Mui-focused": { boxShadow: `0 0 0 3px ${alpha(color.brand.teal, 0.12)}` },
      },
      input: { padding: "9px 12px" },
      inputSizeSmall: { padding: "6px 10px" },
    },
  },
  MuiInputLabel: {
    styleOverrides: { root: { fontSize: "0.8125rem", color: color.text.secondary } },
  },
  MuiFormHelperText: {
    styleOverrides: { root: { fontSize: "0.6875rem", marginLeft: 2 } },
  },
  MuiSelect: { styleOverrides: { icon: { color: color.text.secondary } } },

  MuiAccordion: {
    defaultProps: { disableGutters: true },
    styleOverrides: {
      root: {
        backgroundColor: color.bg.surface,
        backgroundImage: "none",
        border: `1px solid ${color.border.subtle}`,
        borderRadius: `${radius.md}px !important`,
        boxShadow: "none",
        "&:before": { display: "none" },
      },
    },
  },

  MuiDialog: {
    styleOverrides: {
      paper: {
        ...glass.heavy,
        borderRadius: radius.lg,
        boxShadow: shadow.xl,
      },
    },
  },
  MuiBackdrop: {
    styleOverrides: {
      root: { backgroundColor: alpha(color.bg.base, 0.7), backdropFilter: "blur(4px)" },
      invisible: { backgroundColor: "transparent", backdropFilter: "none" },
    },
  },

  MuiMenu: {
    styleOverrides: {
      paper: { ...glass.heavy, borderRadius: radius.md, boxShadow: shadow.lg, marginTop: 4 },
      list: { padding: 4 },
    },
  },
  MuiMenuItem: {
    styleOverrides: {
      root: {
        borderRadius: radius.xs,
        fontSize: "0.8125rem",
        minHeight: 32,
        transition: `background-color ${t.fast}`,
        "&:hover": { backgroundColor: alpha("#FFFFFF", 0.05) },
        "&.Mui-selected": {
          backgroundColor: alpha(color.brand.teal, 0.12),
          "&:hover": { backgroundColor: alpha(color.brand.teal, 0.16) },
        },
      },
    },
  },
  MuiPopover: {
    styleOverrides: {
      paper: { ...glass.heavy, borderRadius: radius.md, boxShadow: shadow.lg },
    },
  },
  MuiAutocomplete: {
    styleOverrides: {
      paper: { ...glass.heavy, borderRadius: radius.md, boxShadow: shadow.lg },
      option: { fontSize: "0.8125rem", borderRadius: radius.xs, margin: "0 4px" },
    },
  },

  MuiListItemButton: {
    styleOverrides: {
      root: {
        borderRadius: radius.sm,
        transition: `background-color ${t.fast}, color ${t.fast}`,
        "&.Mui-selected": {
          backgroundColor: alpha(color.brand.teal, 0.10),
          "&:hover": { backgroundColor: alpha(color.brand.teal, 0.14) },
        },
      },
    },
  },

  MuiDivider: { styleOverrides: { root: { borderColor: color.border.subtle } } },

  MuiTableContainer: {
    styleOverrides: {
      root: { borderRadius: radius.md, border: `1px solid ${color.border.subtle}` },
    },
  },
  MuiTableCell: {
    styleOverrides: {
      root: {
        borderBottomColor: color.border.subtle,
        fontSize: "0.8125rem",
        padding: "9px 14px",
        fontVariantNumeric: "tabular-nums",
      },
      head: {
        fontSize: "0.625rem",
        fontWeight: 600,
        letterSpacing: font.tracking.wide,
        textTransform: "uppercase",
        color: color.text.muted,
        backgroundColor: color.bg.surface,
        borderBottomColor: color.border.default,
        whiteSpace: "nowrap",
      },
    },
  },
  MuiTableRow: {
    styleOverrides: {
      root: {
        transition: `background-color ${t.fast}`,
        "&:hover": { backgroundColor: alpha("#FFFFFF", 0.025) },
        "&:last-child td": { borderBottom: 0 },
      },
    },
  },

  MuiLinearProgress: {
    styleOverrides: {
      root: { borderRadius: radius.pill, height: 3, backgroundColor: color.border.subtle },
      bar: { borderRadius: radius.pill },
    },
  },
  MuiCircularProgress: { defaultProps: { thickness: 3 } },
  MuiSkeleton: {
    styleOverrides: {
      root: { backgroundColor: alpha("#FFFFFF", 0.05), borderRadius: radius.sm },
    },
  },

  MuiAlert: {
    styleOverrides: {
      root: { borderRadius: radius.md, fontSize: "0.8125rem", border: `1px solid ${color.border.subtle}` },
      standardSuccess: { backgroundColor: alpha(color.semantic.profit, 0.08), color: color.semantic.profitBright },
      standardError: { backgroundColor: alpha(color.semantic.loss, 0.08), color: color.semantic.lossBright },
      standardWarning: { backgroundColor: alpha(color.semantic.warning, 0.08), color: color.semantic.warningBright },
      standardInfo: { backgroundColor: alpha(color.semantic.info, 0.08), color: color.semantic.infoBright },
    },
  },

  MuiTooltip: {
    defaultProps: { arrow: false, enterDelay: 300 },
    styleOverrides: {
      tooltip: {
        ...glass.heavy,
        borderRadius: radius.sm,
        fontSize: "0.6875rem",
        fontWeight: 500,
        color: color.text.primary,
        padding: "5px 9px",
      },
    },
  },

  MuiTabs: {
    styleOverrides: {
      root: { minHeight: 36 },
      indicator: { height: 2, borderRadius: 1, backgroundColor: color.brand.teal, transition: 'left 180ms ease-out, width 180ms ease-out' },
    },
  },
  MuiTab: {
    styleOverrides: {
      root: {
        minHeight: 36,
        padding: "6px 14px",
        fontSize: "0.8125rem",
        fontWeight: 500,
        textTransform: "none",
        color: color.text.secondary,
        transition: `color ${t.fast}`,
        "&.Mui-selected": { color: color.text.primary },
      },
    },
  },

  MuiToggleButtonGroup: {
    styleOverrides: {
      root: { backgroundColor: color.bg.raised, borderRadius: radius.sm, padding: 2, gap: 2 },
    },
  },
  MuiToggleButton: {
    styleOverrides: {
      root: {
        border: "none !important",
        borderRadius: `${radius.xs}px !important`,
        padding: "3px 10px",
        fontSize: "0.75rem",
        fontWeight: 500,
        textTransform: "none",
        color: color.text.secondary,
        transition: `background-color ${t.fast}, color ${t.fast}`,
        "&.Mui-selected": {
          backgroundColor: alpha(color.brand.teal, 0.14),
          color: color.brand.teal,
          "&:hover": { backgroundColor: alpha(color.brand.teal, 0.18) },
        },
      },
    },
  },

  MuiSwitch: {
    styleOverrides: {
      root: { padding: 6 },
      track: { borderRadius: radius.pill, backgroundColor: color.border.strong, opacity: 1 },
      thumb: { boxShadow: "none" },
      switchBase: {
        "&.Mui-checked + .MuiSwitch-track": { backgroundColor: color.brand.teal, opacity: 1 },
        "&.Mui-checked .MuiSwitch-thumb": { backgroundColor: color.text.inverse },
      },
    },
  },
  MuiSlider: {
    styleOverrides: {
      root: { height: 3 },
      rail: { opacity: 1, backgroundColor: color.border.strong },
      thumb: {
        width: 12,
        height: 12,
        "&:hover, &.Mui-focusVisible": { boxShadow: `0 0 0 6px ${alpha(color.brand.teal, 0.16)}` },
      },
      valueLabel: { ...glass.heavy, borderRadius: radius.xs, fontSize: "0.6875rem", padding: "2px 6px" },
    },
  },
  MuiCheckbox: { styleOverrides: { root: { color: color.text.muted, padding: 6 } } },
  MuiRadio: { styleOverrides: { root: { color: color.text.muted, padding: 6 } } },

  MuiSnackbarContent: {
    styleOverrides: {
      root: { ...glass.heavy, borderRadius: radius.md, color: color.text.primary, fontSize: "0.8125rem" },
    },
  },
  MuiBadge: {
    styleOverrides: {
      badge: { fontSize: "0.625rem", fontWeight: 600, minWidth: 16, height: 16, padding: "0 4px" },
    },
  },
  MuiAvatar: {
    defaultProps: { variant: "rounded" },
    styleOverrides: {
      root: { fontSize: "0.75rem", fontWeight: 600, backgroundColor: color.bg.raised, color: color.text.primary },
      rounded: { borderRadius: radius.sm },
    },
  },
  MuiLink: {
    defaultProps: { underline: "hover" },
    styleOverrides: { root: { color: color.brand.teal } },
  },
  MuiTypography: {
    defaultProps: {
      variantMapping: { metricXL: "div", metricLG: "div", metricMD: "div", label: "div" },
    },
  },
};

/* ------------------------------------------------------------------ */
/*  Theme                                                              */
/* ------------------------------------------------------------------ */

const themeOptions: ThemeOptions = {
  palette: {
    mode: "dark",
    primary: { light: color.brand.tealBright, main: color.brand.teal, dark: color.brand.tealDim, contrastText: color.text.inverse },
    secondary: { light: color.brand.violetBright, main: color.brand.violet, dark: color.brand.violetDim, contrastText: "#FFFFFF" },
    success: { light: color.semantic.profitBright, main: color.semantic.profit, dark: color.semantic.profitDim, contrastText: color.text.inverse },
    error: { light: color.semantic.lossBright, main: color.semantic.loss, dark: color.semantic.lossDim, contrastText: "#FFFFFF" },
    warning: { light: color.semantic.warningBright, main: color.semantic.warning, dark: color.semantic.warningDim, contrastText: color.text.inverse },
    info: { light: color.semantic.infoBright, main: color.semantic.info, dark: color.semantic.infoDim, contrastText: color.text.inverse },
    profit: { light: color.semantic.profitBright, main: color.semantic.profit, dark: color.semantic.profitDim, contrastText: color.text.inverse },
    loss: { light: color.semantic.lossBright, main: color.semantic.loss, dark: color.semantic.lossDim, contrastText: "#FFFFFF" },
    background: { default: color.bg.base, paper: color.bg.surface },
    text: { primary: color.text.primary, secondary: color.text.secondary, disabled: color.text.disabled },
    divider: color.border.subtle,
    action: {
      hover: alpha("#FFFFFF", 0.04),
      selected: alpha(color.brand.teal, 0.10),
      focus: alpha(color.brand.teal, 0.14),
      disabled: color.text.disabled,
      disabledBackground: alpha("#FFFFFF", 0.04),
    },
    glass: {
      surface1: alpha("#FFFFFF", 0.03),
      surface2: alpha("#FFFFFF", 0.06),
      surface3: alpha("#FFFFFF", 0.09),
      border: color.border.default,
      borderHover: alpha(color.brand.teal, 0.35),
      glow: shadow.glow,
      glowStrong: shadow.glowStrong,
    },
  },
  typography,
  shape: { borderRadius: radius.md },
  shadows,
  glass,
  tokens,
  components,
};

export const darkTheme = createTheme(themeOptions);

export const theme = darkTheme;
export default darkTheme;
