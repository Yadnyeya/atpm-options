/**
 * Design tokens — the single source of truth for the My Quant UI.
 *
 * Everything visual derives from here: the MUI theme (theme.ts), the CSS
 * variables injected on :root, Plotly / lightweight-charts configs, and any
 * component that needs a raw string (e.g. a canvas renderer).
 *
 * Rules
 *  - No other file defines a font stack or a brand hex. Import from here.
 *  - Dependency-free on purpose: chart configs import this without pulling MUI.
 *  - Dark trading-terminal only. There is no light mode.
 */

/* ------------------------------------------------------------------ */
/*  Typography                                                         */
/* ------------------------------------------------------------------ */

/** One family for the whole app. JetBrains Mono carries UI, prose and data. */
export const FONT_MONO =
  '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';

export const font = {
  family: FONT_MONO,
  weight: { light: 300, regular: 400, medium: 500, semibold: 600, bold: 700, black: 800 },
  /** Tabular numerals so columns of prices line up. */
  numeric: '"tnum", "zero"',
  tracking: { tight: "-0.03em", snug: "-0.015em", normal: "0em", wide: "0.06em", wider: "0.12em" },
} as const;

/* ------------------------------------------------------------------ */
/*  Colour                                                             */
/* ------------------------------------------------------------------ */

export const color = {
  /** Backgrounds, darkest to lightest. Navy-black, a cool cast. */
  bg: {
    base: "#070A17", // app canvas
    surface: "#0A0E1B", // cards, panels, tables
    raised: "#0E1322", // inputs, hovered rows, nested panels
    overlay: "#111829", // menus, popovers, tooltips (opaque fallback for glass)
    hover: "rgba(255,255,255,0.04)", // row / item hover wash
    selected: "rgba(0,212,170,0.10)", // selected row / item wash
  },
  border: {
    subtle: "rgba(255,255,255,0.06)",
    default: "rgba(255,255,255,0.09)",
    strong: "rgba(255,255,255,0.14)",
    focus: "rgba(0,212,170,0.55)",
  },
  text: {
    primary: "#F4F6FA",
    secondary: "#9AA4B8",
    muted: "#5E6A80",
    faint: "rgba(255,255,255,0.30)", // de-emphasised captions, placeholders
    disabled: "#3A4354",
    inverse: "#070A17", // text on a teal/white fill
  },
  brand: {
    teal: "#00D4AA",
    tealBright: "#2EF0C8",
    tealDim: "#00A880",
    violet: "#7B61FF",
    violetBright: "#A78BFA",
    violetDim: "#5B41DF",
  },
  semantic: {
    profit: "#00D4AA",
    profitBright: "#2EF0C8",
    profitDim: "#00A880",
    loss: "#FF3B69",
    lossBright: "#FF7096",
    lossDim: "#CC1F4A",
    warning: "#F5A623",
    warningBright: "#FFD166",
    warningDim: "#C07D10",
    info: "#7FA6D1",
    infoBright: "#A7C4E6",
    infoDim: "#4E7AA8",
    neutral: "#9AA4B8",
  },
  /** Ordered series palette for multi-line charts, heatmaps, allocations. */
  series: [
    "#00D4AA", // teal
    "#7B61FF", // violet
    "#F5A623", // amber
    "#38BDF8", // sky
    "#FF3B69", // rose
    "#A3E635", // lime
    "#FB923C", // orange
    "#F472B6", // pink
  ],
  /** 36 distinct categorical hues for allocations and long legends. Every entry is at least CIE76 deltaE 25 from profit, profitBright, loss and lossBright, so a slice never reads as a P&L signal. */
  categorical: [
    "#00B8D9",
    "#7B61FF",
    "#F5A623",
    "#38BDF8",
    "#E879F9",
    "#A3E635",
    "#FB923C",
    "#955E50",
    "#BFD2AC",
    "#818CF8",
    "#FACC15",
    "#22D3EE",
    "#C084FC",
    "#84CC16",
    "#F97316",
    "#95508E",
    "#3CDD6C",
    "#6366F1",
    "#EAB308",
    "#0EA5E9",
    "#D946EF",
    "#65A30D",
    "#EA580C",
    "#509557",
    "#C32293",
    "#A5B4FC",
    "#FDE047",
    "#7DD3FC",
    "#E9D5FF",
    "#BEF264",
    "#FDBA74",
    "#F9A8D4",
    "#0891B2",
    "#4F46E5",
    "#CA8A04",
    "#0284C7",
  ],
  chart: {
    paper: "transparent",
    plot: "transparent",
    grid: "rgba(255,255,255,0.05)",
    axis: "#9AA4B8",
    axisLine: "rgba(255,255,255,0.10)",
    crosshair: "#5E6A80",
    crosshairLabel: "#111829",
    candleUp: "#00D4AA",
    candleDown: "#FF3B69",
    volumeUp: "rgba(0,212,170,0.35)",
    volumeDown: "rgba(255,59,105,0.35)",
    tooltipBg: "rgba(17,24,41,0.92)",
    tooltipBorder: "rgba(255,255,255,0.09)",
    /** Default colour for a user-drawn line / shape and for a single-series line chart. */
    line: "#4F8CFF",
    /** Drawing handles: fill + stroke. */
    handleFill: "#F4F6FA",
    handleStroke: "#4F8CFF",
  },
  /**
   * Named indicator colours for the charting suite. Each is distinct from the
   * others, from the candles (teal / rose) and from the drawing line (blue).
   */
  indicator: {
    sma: "#F5A623", // amber
    ema: "#38BDF8", // sky
    wma: "#FB923C", // orange
    vwap: "#E879F9", // magenta
    bollingerBasis: "#A3E635", // lime
    bollingerBand: "rgba(163,230,53,0.45)",
    ichimokuTenkan: "#818CF8", // indigo
    ichimokuKijun: "#F5A623",
    ichimokuSenkouA: "rgba(0,212,170,0.55)",
    ichimokuSenkouB: "rgba(255,59,105,0.55)",
    ichimokuChikou: "#C084FC",
    psar: "#F472B6", // pink
    rsi: "#7B61FF", // violet
    stochK: "#38BDF8",
    stochD: "#FB923C",
    macd: "#38BDF8",
    macdSignal: "#F5A623",
    macdHistUp: "rgba(0,212,170,0.6)",
    macdHistDown: "rgba(255,59,105,0.6)",
    atr: "#E879F9",
    adx: "#F5A623",
    adxPlusDi: "#00D4AA",
    adxMinusDi: "#FF3B69",
    cci: "#C084FC",
    mfi: "#A3E635",
    obv: "#7FA6D1",
    roc: "#FB923C",
    williamsR: "#F472B6",
    volume: "#9AA4B8",
  },
} as const;

/**
 * Suite accent registry. Marks which product suite a nav item or launcher
 * belongs to. Use ONLY on navigation chrome and launch cards, never on data
 * panels, tables or P&L.
 */
export type SuiteId =
  | "modelEngine"
  | "notebook"
  | "desk"
  | "portfolio"
  | "backtesting"
  | "tradebot"
  | "fundamentals"
  | "charts"
  | "neutral";

export const suite: Record<SuiteId, string> = {
  modelEngine: "#48DAB0", // Model Engine registry and forecasts
  notebook: "#C095F9", // AI Notebook authoring and experiments
  desk: "#F7A54A", // The Desk (Standard / Research)
  portfolio: "#64B7FD", // Portfolio Optimization
  backtesting: "#8B6DFD", // Backtesting: Strategy Builder / Library
  tradebot: "#22D3EE", // Tradebot
  fundamentals: "#F9C138", // Fundamentals: Analysis, Market Data
  charts: "#8CDC87", // Charts / Market Analysis
  neutral: "#9AA4B8", // Profile, Docs, Dashboard
};

/* ------------------------------------------------------------------ */
/*  Surfaces: glass tiers                                              */
/* ------------------------------------------------------------------ */

export type GlassTier = {
  background: string;
  backdropFilter: string;
  WebkitBackdropFilter: string;
  border: string;
  boxShadow: string;
};

const glassTier = (bg: string, blur: string, border: string, shadow: string): GlassTier => ({
  background: bg,
  backdropFilter: blur,
  WebkitBackdropFilter: blur,
  border,
  boxShadow: shadow,
});

/**
 * Glass is for *floating* surfaces: menus, popovers, dialogs, chat, flyouts.
 * Resting panels (cards, tables) use solid `color.bg.surface` and thin borders.
 */
export const glass = {
  heavy: glassTier(
    "rgba(10,14,27,0.80)",
    "blur(24px) saturate(1.6)",
    `1px solid ${color.border.default}`,
    "0 16px 48px rgba(0,0,0,0.55), inset 0 1px 0 rgba(255,255,255,0.05)",
  ),
  medium: glassTier(
    "rgba(10,14,27,0.64)",
    "blur(14px) saturate(1.4)",
    `1px solid ${color.border.subtle}`,
    "0 8px 24px rgba(0,0,0,0.40)",
  ),
  subtle: glassTier(
    "rgba(14,19,34,0.48)",
    "blur(8px)",
    `1px solid ${color.border.subtle}`,
    "none",
  ),
  get heavyTinted(): GlassTier {
    return { ...this.heavy, border: "1px solid rgba(0,212,170,0.14)" };
  },
  get mediumTinted(): GlassTier {
    return { ...this.medium, border: "1px solid rgba(0,212,170,0.10)" };
  },
  get subtleTinted(): GlassTier {
    return { ...this.subtle, border: "1px solid rgba(0,212,170,0.08)" };
  },
};

/* ------------------------------------------------------------------ */
/*  Shape, elevation, motion                                           */
/* ------------------------------------------------------------------ */

/**
 * Near-square corners: the app is an instrument, not a consumer app.
 * sm = controls (buttons, inputs, chips, badges, menu items, tabs)
 * md = cards, panels, dialogs, popovers, tooltips
 * lg = outer panes and drawers (0 where a pane touches the viewport edge)
 * pill = progress bars, scrollbar thumbs, the live dot. Nothing else.
 */
export const radius = { xs: 2, sm: 2, md: 3, lg: 4, pill: 999 } as const;

export const shadow = {
  none: "none",
  sm: "0 1px 2px rgba(0,0,0,0.5)",
  md: "0 4px 16px rgba(0,0,0,0.45)",
  lg: "0 12px 40px rgba(0,0,0,0.55)",
  xl: "0 24px 80px rgba(0,0,0,0.65)",
  /** Teal edge glow for the one active / focused thing on screen. */
  glow: "0 0 0 1px rgba(0,212,170,0.30), 0 0 20px rgba(0,212,170,0.18)",
  glowStrong: "0 0 0 1px rgba(0,212,170,0.45), 0 0 36px rgba(0,212,170,0.30)",
  glowLoss: "0 0 0 1px rgba(255,59,105,0.30), 0 0 20px rgba(255,59,105,0.18)",
} as const;

/** Durations in ms. Nothing in the UI animates longer than `slow`. */
export const motion = {
  duration: { instant: 80, fast: 120, base: 180, slow: 260 },
  ease: {
    out: "cubic-bezier(0.22, 1, 0.36, 1)",
    inOut: "cubic-bezier(0.4, 0, 0.2, 1)",
    spring: "cubic-bezier(0.34, 1.56, 0.64, 1)",
  },
  /** framer-motion spring presets. */
  spring: { type: "spring" as const, stiffness: 380, damping: 30 },
  springGentle: { type: "spring" as const, stiffness: 200, damping: 28 },
} as const;

export const layout = {
  sidebarWidth: 64,
  sidebarExpanded: 232,
  headerHeight: 52,
  tickerHeight: 32,
  /** Document-page gutter on every side (= theme.spacing(3)). Mobile uses 16px. */
  pageGutter: 24,
} as const;

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

/** `alpha("#00D4AA", 0.2)` → `rgba(0,212,170,0.2)`. Hex 3/6 digits. */
export function alpha(hex: string, a: number): string {
  const h = hex.replace("#", "");
  const full = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  const n = parseInt(full, 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  return `rgba(${r},${g},${b},${a})`;
}

/** Launcher-card top lines and flyout edges fade at both ends. */
export function suiteLine(hex: string, direction: "x" | "y" = "x"): string {
  return `linear-gradient(${direction === "x" ? "90deg" : "180deg"}, transparent 0%, ${hex} 50%, transparent 100%)`;
}

/** Direction colour for a signed number. Zero and NaN read as neutral. */
export function pnlColor(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value) || value === 0) return color.text.secondary;
  return value > 0 ? color.semantic.profit : color.semantic.loss;
}

/* ------------------------------------------------------------------ */
/*  CSS variables                                                      */
/* ------------------------------------------------------------------ */

/**
 * Flat map of CSS custom properties, injected on :root by the MUI baseline.
 * Legacy names (--font-mono, --color-profit, --color-loss, --color-amber,
 * --border-dim, --sidebar-width) are kept so existing CSS keeps working.
 */
export const cssVars: Record<string, string> = {
  "--font-mono": FONT_MONO,
  "--font-sans": FONT_MONO,

  "--bg-base": color.bg.base,
  "--bg-surface": color.bg.surface,
  "--bg-raised": color.bg.raised,
  "--bg-overlay": color.bg.overlay,

  "--suite-model-engine": suite.modelEngine,
  "--suite-notebook": suite.notebook,
  "--suite-desk": suite.desk,
  "--suite-portfolio": suite.portfolio,
  "--suite-backtesting": suite.backtesting,
  "--suite-tradebot": suite.tradebot,
  "--suite-fundamentals": suite.fundamentals,
  "--suite-charts": suite.charts,
  "--suite-neutral": suite.neutral,

  "--border-subtle": color.border.subtle,
  "--border-default": color.border.default,
  "--border-strong": color.border.strong,
  "--border-dim": color.border.subtle,

  "--text-primary": color.text.primary,
  "--text-secondary": color.text.secondary,
  "--text-muted": color.text.muted,

  "--color-teal": color.brand.teal,
  "--color-violet": color.brand.violet,
  "--color-profit": color.semantic.profit,
  "--color-loss": color.semantic.loss,
  "--color-amber": color.semantic.warning,
  "--color-info": color.semantic.info,
  "--color-grid": color.chart.grid,

  "--radius-sm": `${radius.sm}px`,
  "--radius-md": `${radius.md}px`,
  "--radius-lg": `${radius.lg}px`,

  "--dur-fast": `${motion.duration.fast}ms`,
  "--dur-base": `${motion.duration.base}ms`,
  "--dur-slow": `${motion.duration.slow}ms`,
  "--ease-out": motion.ease.out,

  "--sidebar-width": `${layout.sidebarWidth}px`,
  "--header-height": `${layout.headerHeight}px`,
};

export const tokens = { font, color, suite, glass, radius, shadow, motion, layout } as const;
export default tokens;
