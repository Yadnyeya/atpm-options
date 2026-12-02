// TypeScript mirrors of the backend Pydantic models (T05-schemas).
// Field names stay snake_case to match the wire format; types mapped per
// 01-architecture §6: float/int → number, str → string, date → ISO string,
// X | None → null, list[X] → X[], dict[str, X] → Record<string, X>,
// Literal[...] → string-literal union. Every field is required: the server
// always sends it.
//
// Order and names follow backend/app/options/schemas.py exactly. A result type lists only the fields the app
// reads (the /var rows keep method, level, book and var_usd).

export type Kind = "call" | "put" | "underlying";
export type Style = "auto" | "european" | "american";
export type GreekName = "delta" | "gamma" | "theta" | "vega" | "rho";
export type VarMethod = "historical" | "parametric" | "monte_carlo";

// ---- settings and book (01-architecture §6) ----
export interface Leg {
  kind: Kind;
  qty: number;
  strike_mode: "abs" | "pct";
  strike: number;
  tenor_days: number;
  style: Style;
  exercise_on?: string | null;
  /** Per-unit fill price picked from the chain (D89); unset = the leg costs its model price. */
  entry_price?: number | null;
  entry_source?: EntrySource | null;
  /** The user's backtest vol ratio for this leg, 0.1 to 5.0; unset or null = automatic (D104). */
  vol_ratio_override?: number | null;
}

export type EntrySource = "ask" | "bid" | "last" | "model";

export interface Book {
  legs: Leg[];
  as_of: string | null;
  /** The preset the legs came from (D89); null = Custom. Sent along, ignored by the backend. */
  preset?: string | null;
}

export interface MarketSettings {
  source: "class" | "polygon";
  ticker: string;
  multiplier: number;
  capital: number;
  rate_mode: "data" | "manual";
  rate_manual: number;
  q: number;
}

export interface PricingSettings {
  tree_steps: number;
}

export interface VolSettings {
  source: "vxn" | "realized" | "ewma" | "manual" | "implied";
  realized_window: number;
  ewma_lambda: number;
  manual: number;
  implied: number | null;
  shift_pts: number;
}

export interface CostSettings {
  hedge_bp: number;
  option_pct: number;
}

export interface HedgeSettings {
  mode: "none" | "delta";
  target: "zero" | "band_edge";
}

export interface RebalanceSettings {
  trigger: "schedule" | "band" | "either";
  every_n: number;
  unit: "rolls" | "days" | "weeks" | "months" | "years";
  band_units: number;
}

export interface ReplaySettings {
  start: string | null;   // null until the user picks a date; the replay does not run without it (D100)
  end: string | null;   // null: the last date of the ticker's data (D95)
  at_expiry: "stop" | "roll";
  after_exercise: "wait" | "same_day";
  is_start: string;
  is_end: string;
  oos_start: string;
  oos_end: string;
}

export interface VarSettings {
  methods: VarMethod[];
  levels: number[];
  horizon_days: number;
  window: number;
  mc_draws: number;
  seed: number;
  vol_shocks: boolean;
  limit_pct: number;
  limit_level: number;
}

export interface StressScenario {
  name: string;
  spot_pct: number;
  vol_pts: number;
  days: number;
}

export interface StressSettings {
  scenarios: StressScenario[] | null;
}

export interface Settings {
  market: MarketSettings;
  pricing: PricingSettings;
  vol: VolSettings;
  costs: CostSettings;
  hedge: HedgeSettings;
  rebalance: RebalanceSettings;
  replay: ReplaySettings;
  var: VarSettings;
  stress: StressSettings;
}

export interface RunRequest {
  settings: Settings;
  book: Book;
}

// ---- /meta and /greeks ----
export interface MetaResult {
  source: string;
  ticker: string;
  first_date: string;
  last_date: string;
  underlying_kind: "index" | "stock";
  defaults: Settings;
  presets: Record<string, Leg[]>;
  atm_strike: number;
  preset_notes: Record<string, string>;
  default_preset: string;
  /** The scenarios the stress table runs while `settings.stress.scenarios` is null (D105). */
  stress_defaults: StressScenario[];
  vxn_applies: boolean;
  implied_vol: number | null;
}

// ---- /tickers (02-pages §9.2) ----
export interface TickerHit {
  symbol: string;
  name: string;
  asset_class: "equity" | "etf" | "index";
  exchange: string;
  currency: string;
  display: string;
  source: "class" | "polygon";
}

export interface TickerSearchResult {
  status: "ready" | "building" | "unavailable";
  hits: TickerHit[];
  note: string | null;
}

export interface GreeksRequest extends RunRequest {
  greek: GreekName;
  spot_range_pct: number;
  later_days: number;
  leg_index: number;
  scenario_vol_pts: number;
}

export interface LegGreeks {
  index: number;
  kind: Kind;
  style: "european" | "american" | null;
  strike: number | null;
  /** Today's strike over the as-of spot, in percent; null for an underlying leg (D93). */
  moneyness_pct: number | null;
  /** The moneyness the backtest buys each month, in percent; null for an underlying leg (D93). */
  backtest_pct: number | null;
  /** The chain's implied vol for this contract today; null without a quote (D98). */
  iv_today: number | null;
  /** iv_today over the base vol today, clamped; the backtest prices the leg at ratio × the base vol that day (D98). */
  vol_ratio: number;
  vol_ratio_source: "chain" | "none" | "user";
  /** Why the ratio is 1.00 when the source is "none"; null for a chain ratio or an underlying leg (D98). */
  vol_ratio_reason: "no_quote" | "past_as_of" | "manual" | "no_base" | null;
  expiry: string | null;
  days_left: number | null;
  price: number;
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
  rho: number;
  european_price: number | null;
  early_exercise_premium: number | null;
  value_usd: number;
  delta_units: number;
  delta_usd: number;
  gamma_usd_1pct: number;
  theta_usd: number;
  vega_usd_1pt: number;
  rho_usd_1pct: number;
}

export interface NetGreeks {
  value_usd: number;
  delta_units: number;
  delta_usd: number;
  gamma: number;
  gamma_usd_1pct: number;
  theta_usd: number;
  vega_usd_1pt: number;
  rho_usd_1pct: number;
}

export interface Curve {
  x: number[];
  series: Record<string, number[]>;
}

export interface StrategyProfile {
  x: number[];
  legs_profit: number[][];
  legs_payoff: number[][];
  cum_profit: number[][];
  cum_payoff: number[][];
  net_premium: number;
  breakevens: number[];
  max_profit: number | null;
  max_loss: number | null;
  today: number[];
  later: number[];
  pop: number | null;
  expected_move: number | null;
  expected_low: number | null;
  expected_high: number | null;
  horizon_days: number | null;
}

export interface GreeksResult {
  as_of: string;
  spot: number;
  sigma: number;
  rate: number;
  q: number;
  legs: LegGreeks[];
  /** Name of the backtest base vol: VXN, realized, EWMA or manual (D98). */
  vol_base: string;
  net: NetGreeks;
  greek_vs_spot: Curve;
  payoff: Curve;
  greek_vs_days: Curve;
  strategy: StrategyProfile;
  warnings: string[];
}

// ---- /replay ----
export interface RunStats {
  total_pnl: number;
  pnl_std_ann: number;
  max_drawdown_usd: number;
  max_drawdown_pct: number;
  sharpe: number;
  hedge_error: number;
  n_hedge_trades: number;
  total_costs: number;
  turnover: number;
  n_rolls: number;
  n_early_exercises: number;
}

export interface ReplayEvent {
  date: string;
  type: "roll" | "expiry" | "early_exercise" | "user_exercise";
  leg_index: number;
  detail: string;
}

export interface ExerciseCompare {
  total_pnl_user: number;
  total_pnl_model: number;
  difference: number;
}

export interface MonthlyPnl {
  cycle_end: string[];
  pnl_hedged: number[];
  pnl_unhedged: number[];
  years: number[];
  by_year: Record<string, { pnl_hedged: (number | null)[]; pnl_unhedged: (number | null)[] }>;
}

/** One trade of the hedged backtest (D96): option bought, sold or settled, or an underlying hedge trade. */
export interface TradeRow {
  date: string;
  action: "Buy option" | "Sell option" | "Settle option" | "Exercise option" | "Buy underlying" | "Sell underlying";
  leg_index: number | null;
  kind: "call" | "put" | "underlying";
  strike: number | null;
  expiry: string | null;
  qty: number;
  spot: number;
  price: number;
  vol: number | null;
  delta: number | null;
  cash: number;
  fee: number;
  shares_after: number;
  net_delta_after: number;
  label: string | null;
  /** Over-cash P&L at that day's close (D97); settle and exercise rows only. */
  cum_pnl: number | null;
}

/** The trades' cash, interest, dividends and final positions against the engine's raw final equity. */
export interface TradeCheck {
  cash_sum: number;
  fees_sum: number;
  interest_sum: number;
  dividends_sum: number;
  final_positions_value: number;
  capital: number;
  final_equity: number;
  /** The engine's last raw equity (before the cash benchmark). */
  engine_equity: number;
  difference: number;
}

export interface ReplayResult {
  effective_start: string;
  end: string;
  dates: string[];
  spot: number[];
  sigma: number[];
  equity_hedged: number[];
  equity_unhedged: number[];
  daily_pnl_hedged: number[];
  daily_pnl_unhedged: number[];
  net_delta_before: number[];
  net_delta_after: number[];
  hedge_units: number[];
  rebalanced: boolean[];
  attribution: Record<string, number[]>;
  stats_hedged: RunStats;
  stats_unhedged: RunStats;
  events: ReplayEvent[];
  band_units: number;
  monthly: MonthlyPnl;
  exercise_compare?: ExerciseCompare | null;
  /** Which vol the backtest used per day, e.g. "Backtest vol: VXN history (...)". */
  vol_note: string;
  /** The legs bought on the start day (no event for day 0), with the moneyness (m_pct, percent) and vol ratio the replay used. */
  first_legs: { leg_index: number; K: number; expiry: string; m_pct: number; vol_ratio: number }[];
  trades: TradeRow[];
  trade_check: TradeCheck;
  /** The stress scenarios shocked on the backtest's final position (D107), computed by the backend. */
  stress: StressRow[];
  stress_position: StressPosition;
  /** The last-day position's profit lines over spot, with the hedge it held (D113). */
  hedge_profile: HedgeProfile;
  warnings: string[];
}

/** Lists share the length of x and are empty when no option is open on the last day. */
export interface HedgeProfile {
  x: number[];
  option_expiry: number[];
  hedge: number[];
  hedged_expiry: number[];
  hedged_today: number[];
  expiry: string | null;
  spot: number;
  hedge_units: number;
  as_of: string;
}

export interface StressLeg {
  kind: "call" | "put" | "underlying";
  qty: number;
  /** null for the underlying. */
  strike: number | null;
  expiry: string | null;
  days_left: number | null;
  vol_ratio: number | null;
}

/** What the backtest holds after its last day: the book the stress table shocks. */
export interface StressPosition {
  date: string;
  spot: number;
  /** Base vol on that day, as a decimal. */
  sigma: number;
  hedge_units: number;
  legs: StressLeg[];
}

// ---- /var ----
export interface VarRowOut {
  /** The app reads "historical" and "delta_normal"; the backend sends other methods too. */
  method: string;
  level: number;
  book: "unhedged" | "hedged";
  var_usd: number;
  es_usd: number;
  /** VaR and ES as percent of capital. */
  var_pct: number;
  es_pct: number;
}

/** The numbers behind the VaR table, for the "How it's calculated" box (D109); mu_pnl / sd_pnl are the delta-normal rows' own. */
export interface VarExplain {
  spot: number;
  /** Base vol as a decimal. */
  sigma: number;
  capital: number;
  horizon_days: number;
  window_used: number;
  window_first: string;
  window_last: string;
  net_delta_units: number;
  net_gamma: number;
  net_vega: number;
  /** $ per 1 vol point. */
  net_vega_1pt: number;
  net_theta: number;
  hedge_units: number;
  var_dS: number;
  var_dsigma: number;
  cov_dS_dsigma: number;
  /** z by level, keyed "0.95" / "0.99". */
  z: Record<string, number>;
  /** Normal density at z by level, keyed like z. */
  pdf_z: Record<string, number>;
  /** Historical losses at or beyond that book's VaR: book → level → days. Empty without the historical method. */
  tail_days: Record<string, Record<string, number>>;
  books: Record<"unhedged" | "hedged", { delta_units: number; mu_pnl: number; sd_pnl: number }>;
}

export interface Histogram {
  bin_edges: number[];
  counts: number[];
}

export interface StressRow {
  name: string;
  spot_pct: number;
  vol_pts: number;
  days: number;
  /** The shocked spot, computed by the backend. */
  spot_after: number;
  pnl_unhedged: number;
  pnl_hedged: number;
}

export interface VarResult {
  as_of: string;
  rows: VarRowOut[];
  histograms: Record<string, Histogram>;
  explain: VarExplain | null;
  warnings: string[];
}

// ---- /polygon/fetch ----
export interface PolygonFetchRequest {
  ticker: string;
  refresh: boolean;
}

export interface PolygonFetchResult {
  ticker: string;
  rows: number;
  first_date: string;
  last_date: string;
  path: string;
}

// ---- /tree (D45) ----
export interface TreeRequest extends RunRequest {
  leg_index: number;
  steps: number;
}

export interface TreeNode {
  step: number;
  down: number;
  t_days: number;
  spot: number;
  value: number;
  intrinsic: number;
  exercise: boolean;
}

export interface TreeResult {
  as_of: string;
  leg_index: number;
  american: boolean;
  steps: number;
  dt_days: number;
  u: number;
  d: number;
  p: number;
  price: number;
  model_price: number;
  nodes: TreeNode[];
}

// ---- /chain (02-pages §5.1) ----
export interface ChainRequest {
  settings: Settings;
  as_of: string | null;
  expiry: string | null;
  tenors: number[];
  /** The strike range in $ (02-pages §10.2); omitted until the user types one. */
  width_usd?: number;
  refresh?: boolean;
}

export interface ChainExpiry {
  expiry: string;
  tenor_days: number;
  atm_iv: number | null;
}

export interface ChainQuote {
  model: number;
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
  rho: number;
  market: number | null;
  iv: number | null;
  volume: number | null;
  open_interest: number | null;
  bid: number | null;
  ask: number | null;
  change: number | null;
  /** In percent (1.5 = 1.5%). */
  change_pct: number | null;
  last_trade: string | null;
  contract: string | null;
  itm: boolean;
  /** The price to buy at and to sell at, with where each came from (D89). */
  buy_price: number;
  buy_source: EntrySource;
  sell_price: number;
  sell_source: EntrySource;
}

export interface ChainRow {
  strike: number;
  moneyness_pct: number;
  atm: boolean;
  call: ChainQuote;
  put: ChainQuote;
}

export type MarketState = "open" | "pre" | "post" | "closed";

/** The underlying's quote (Yahoo only). */
export interface ChainUnderlying {
  name: string | null;
  price: number;
  change: number | null;
  change_pct: number | null;
  time: string | null;
  market_state: MarketState;
}

export interface ChainResult {
  as_of: string;
  spot: number;
  sigma: number;
  rate: number;
  q: number;
  american: boolean;
  source: "model" | "market";
  note: string | null;
  market_session: string | null;
  expiries: ChainExpiry[];
  expiry: string;
  tenor_days: number;
  rows: ChainRow[];
  warnings: string[];
  provider: "yahoo" | "polygon" | null;
  provider_note: string | null;
  quote: ChainUnderlying | null;
  delayed_minutes: number | null;
  fetched_at: string | null;
  refresh_seconds: number | null;
  range_usd: number;
  range_pct: number;
  /** True when the Yahoo list was cut to the 201 nearest the price (02-pages §10.6). */
  capped: boolean;
}
