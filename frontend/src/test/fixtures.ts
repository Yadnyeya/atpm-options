/** Shared test data for component tests (written by Claude; tasks T12–T22 read it, never edit it). */
import type {
  ChainQuote, ChainResult, ChainRow,
  StrategyProfile,
  GreeksResult, LegGreeks, Leg, MetaResult, PolygonFetchResult, ReplayResult, RunStats, Settings,
  TickerHit, TreeResult, VarResult, VarRowOut,
} from "../types/options";

const S = 22669.665;
const ATM = 22670;
const leg = (kind: Leg["kind"], qty: number, strike = ATM): Leg =>
  ({ kind, qty, strike_mode: "abs", strike, tenor_days: 30, style: "european" });
const U = (qty: number): Leg => ({ kind: "underlying", qty, strike_mode: "abs", strike: 100, tenor_days: 30, style: "european" });

export const defaultSettings: Settings = {
  market: { source: "class", ticker: "USATECH", multiplier: 100, capital: 1_000_000, rate_mode: "data", rate_manual: 0.04, q: 0.007 },
  pricing: { tree_steps: 200 },
  vol: { source: "vxn", realized_window: 20, ewma_lambda: 0.94, manual: 0.2, implied: null, shift_pts: 0 },
  costs: { hedge_bp: 1, option_pct: 2 },
  hedge: { mode: "delta", target: "zero" },
  rebalance: { trigger: "schedule", every_n: 1, unit: "rolls", band_units: 10 },
  replay: { start: null, end: null, at_expiry: "roll", after_exercise: "wait", is_start: "2020-07-01", is_end: "2023-12-31",
            oos_start: "2024-01-01", oos_end: "2025-06-30" },
  var: { methods: ["historical", "parametric", "monte_carlo"], levels: [0.95, 0.99], horizon_days: 1, window: 500,
         mc_draws: 10_000, seed: 42, vol_shocks: true, limit_pct: 2, limit_level: 0.99 },
  stress: { scenarios: null },
};

export const metaFixture: MetaResult = {
  source: "class", ticker: "USATECH", first_date: "2020-07-01", last_date: "2025-06-30", underlying_kind: "index",
  defaults: defaultSettings,
  atm_strike: ATM,
  presets: {
    short_straddle: [leg("call", -1), leg("put", -1)],
    long_call: [leg("call", 1)],
    long_put: [leg("put", 1)],
    protective_put: [U(100), leg("put", 1, 21535)],
    covered_call: [U(100), leg("call", -1, 23805)],
    collar: [U(100), leg("put", 1, 21535), leg("call", -1, 23805)],
    bull_call_spread: [leg("call", 1), leg("call", -1, 23805)],
    short_strangle: [leg("call", -1, 23805), leg("put", -1, 21535)],
    iron_condor: [leg("put", -1, 21535), leg("put", 1, 20400), leg("call", -1, 23805), leg("call", 1, 24935)],
  },
  preset_notes: {
    protective_put: "Long stock + long put. The put sets a floor at its strike and keeps the upside. By put-call parity it has the same payoff as a long call plus a bond paying the strike at expiry.",
  },
  default_preset: "long_call",
  stress_defaults: [
    { name: "2022 bear", spot_pct: -18, vol_pts: 12, days: 5 },
    { name: "Apr 2025 sell-off", spot_pct: -12, vol_pts: 20, days: 3 },
    { name: "Custom", spot_pct: -10, vol_pts: 15, days: 1 },
  ],
  vxn_applies: true,
  implied_vol: null,
};

// Same meta with the two-leg short straddle as the default book, for tests built around two legs.
export const metaStraddleFixture: MetaResult = { ...metaFixture, default_preset: "short_straddle" };

export const metaPolygonFixture: MetaResult = {
  ...metaFixture, source: "polygon", ticker: "QQQ", first_date: "2024-11-26", last_date: "2026-11-25", underlying_kind: "stock",
  defaults: { ...defaultSettings, market: { ...defaultSettings.market, source: "polygon", ticker: "QQQ", q: 0.0055 },
    replay: { ...defaultSettings.replay, start: null, end: null, is_start: "2024-11-26",
              is_end: "2026-04-30", oos_start: "2026-05-01", oos_end: "2026-11-25" } },
};

/** A ticker whose option chain supplies an implied vol (§11.3, T58): `implied_vol` set. */
export const metaImpliedFixture: MetaResult = {
  ...metaFixture,
  implied_vol: 0.2834,
  defaults: { ...metaFixture.defaults, vol: { ...metaFixture.defaults.vol, implied: 0.2834 } },
};

/** `GET /tickers` hits in server order (02-pages §9.2): the two fixed rows first, then by dollar volume. */
export const tickerHits: TickerHit[] = [
  { symbol: "USATECH", name: "US Tech 100 (class data set)", asset_class: "index", exchange: "", currency: "USD", display: "USATECH", source: "class" },
  { symbol: "I:NDX", name: "Nasdaq-100 Index", asset_class: "index", exchange: "", currency: "USD", display: "NDX", source: "polygon" },
  { symbol: "AAPL", name: "Apple Inc.", asset_class: "equity", exchange: "XNAS", currency: "USD", display: "AAPL", source: "polygon" },
  { symbol: "SPY", name: "SPDR S&P 500 ETF Trust", asset_class: "etf", exchange: "ARCX", currency: "USD", display: "SPY", source: "polygon" },
];

export const polygonFetchFixture: PolygonFetchResult = {
  ticker: "QQQ", rows: 501, first_date: "2024-11-26", last_date: "2026-11-25", path: "data/polygon/QQQ_day.parquet",
};

const optLeg = (index: number, kind: "call" | "put", style: "european" | "american", over: Partial<LegGreeks> = {}): LegGreeks => ({
  index, kind, style, strike: S, moneyness_pct: 100, backtest_pct: 100, iv_today: 0.2308, vol_ratio: 1.18, vol_ratio_source: "chain", vol_ratio_reason: null, expiry: "2025-07-30", days_left: 30, price: 512.3,
  delta: kind === "call" ? 0.52 : -0.48, gamma: 0.00031, theta: -8.4, vega: 2589.1, rho: 949.2,
  european_price: null, early_exercise_premium: null,
  value_usd: -51230, delta_units: kind === "call" ? -52 : 48, delta_usd: kind === "call" ? -1_178_822 : 1_088_144,
  gamma_usd_1pct: -15931, theta_usd: 840, vega_usd_1pt: -2589.1, rho_usd_1pct: -949.2, ...over,
});

const grid = Array.from({ length: 101 }, (_, i) => S * (0.8 + 0.004 * i));
const zeros = (n: number) => Array.from({ length: n }, () => 0);

// Short straddle at K = S, premiums 541.26 (call) + 472.28 (put), multiplier 100: 5-point grid.
function strategyFixture(): StrategyProfile {
  const x = [S * 0.9, S * 0.95, S, S * 1.05, S * 1.1];
  const call = x.map((v) => -100 * (Math.max(v - S, 0) - 541.26));
  const put = x.map((v) => -100 * (Math.max(S - v, 0) - 472.28));
  const callPay = x.map((v) => -100 * Math.max(v - S, 0));
  const putPay = x.map((v) => -100 * Math.max(S - v, 0));
  const tot = call.map((v, i) => v + put[i]);
  const totPay = callPay.map((v, i) => v + putPay[i]);
  return {
    x, legs_profit: [call, put], legs_payoff: [callPay, putPay], cum_profit: [call, tot], cum_payoff: [callPay, totPay],
    net_premium: -101354, breakevens: [S - 1013.54, S + 1013.54], max_profit: 101354, max_loss: null,
    today: [-210000, -64000, 42000, -61000, -205000], later: [-150000, -20000, 78000, -18000, -146000],
    pop: 0.57, expected_move: 60.1, expected_low: S - 60.1, expected_high: S + 60.1, horizon_days: 30,
  };
}

export const greeksFixture: GreeksResult = {
  as_of: "2025-06-30", spot: S, sigma: 0.1956, rate: 0.0441, q: 0.007,
  legs: [optLeg(0, "call", "european"), optLeg(1, "put", "european")], vol_base: "VXN",
  net: { value_usd: -102460, delta_units: -4, delta_usd: -90678.66, gamma: -0.062, gamma_usd_1pct: -31862,
         theta_usd: 1680, vega_usd_1pt: -5178.2, rho_usd_1pct: -1898.4 },
  greek_vs_spot: { x: grid, series: { today: grid.map((_, i) => 50 - i), later: grid.map((_, i) => 45 - i) } },
  payoff: { x: grid, series: { expiry: grid.map(() => -1000), today: grid.map(() => -1200) } },
  greek_vs_days: { x: Array.from({ length: 30 }, (_, i) => i + 1), series: { value: zeros(30).map((_, i) => 0.5 + i * 0.001) } },
  strategy: strategyFixture(),
  warnings: [],
};

export const greeksAmericanFixture: GreeksResult = {
  ...greeksFixture,
  legs: [optLeg(0, "put", "american", { european_price: 498.1, early_exercise_premium: 14.2 })],
};

const stats = (over: Partial<RunStats> = {}): RunStats => ({
  total_pnl: 41250.5, pnl_std_ann: 61000.2, max_drawdown_usd: 88000.1, max_drawdown_pct: 8.4, sharpe: 0.68,
  hedge_error: 3842.6, n_hedge_trades: 1254, total_costs: 31200.4, turnover: 98_000_000, n_rolls: 60,
  n_early_exercises: 0, ...over,
});

const D = ["2020-07-01", "2020-07-02", "2020-07-06", "2020-07-07", "2020-07-08"];
export const replayFixture: ReplayResult = {
  effective_start: "2020-07-01", end: "2020-07-08", dates: D,
  spot: [10278, 10342, 10433, 10343, 10492], sigma: [0.31, 0.3, 0.29, 0.3, 0.29],
  equity_hedged: [999_000, 999_800, 1_000_400, 999_900, 1_000_900],
  equity_unhedged: [999_000, 997_000, 993_000, 996_500, 990_200],
  daily_pnl_hedged: [-1000, 800, 600, -500, 1000], daily_pnl_unhedged: [-1000, -2000, -4000, 3500, -6300],
  net_delta_before: [-3, 12, 8, -15, 9], net_delta_after: [0, 0, 0, 0, 0], hedge_units: [3, -9, -17, -2, -11],
  rebalanced: [true, true, true, true, true],
  attribution: {
    delta: [0, 100, 50, -80, 60], gamma: [0, -300, -500, -200, -900], theta: [0, 600, 1100, 500, 900],
    vega: [0, 200, 100, -150, 300], hedge: [0, 150, -80, 100, 500], carry: [0, 40, 40, 40, 40],
    costs: [-1000, -10, -20, -15, -20], residual: [0, 20, -90, -695, 120],
  },
  stats_hedged: stats(), stats_unhedged: stats({ hedge_error: 9120.3, n_hedge_trades: 0, total_pnl: -9800, sharpe: -0.12 }),
  events: [{ date: "2020-07-06", type: "roll", leg_index: 0, detail: "new strike 10425 (100.0% of 10433.00), expires 2020-08-21" }],
  band_units: 10, warnings: [],
  vol_note: "Backtest vol: VXN history (today's implied 22.4% is used for today only).",
  first_legs: [{ leg_index: 0, K: 10275, expiry: "2020-08-21", m_pct: 100, vol_ratio: 1.18 }],
  trades: [
    { date: "2023-12-15", action: "Buy option", leg_index: 0, kind: "put", strike: 10400, expiry: "2024-01-19", qty: 1, spot: 10433, price: 310.5, vol: 0.29, delta: -0.45, cash: -31050, fee: 0, shares_after: 0, net_delta_after: -45, label: null, cum_pnl: null },
    { date: "2023-12-15", action: "Buy underlying", leg_index: null, kind: "underlying", strike: null, expiry: null, qty: 45, spot: 10433, price: 10433, vol: null, delta: null, cash: -469485, fee: 46.95, shares_after: 45, net_delta_after: 0, label: "Buy", cum_pnl: null },
    { date: "2024-01-19", action: "Settle option", leg_index: 0, kind: "put", strike: 10400, expiry: "2024-01-19", qty: 1, spot: 10300, price: 100, vol: 0.27, delta: -1, cash: 10000, fee: 0, shares_after: 45, net_delta_after: 45, label: null, cum_pnl: 1234.56 },
    { date: "2024-01-19", action: "Buy option", leg_index: 0, kind: "put", strike: 10300, expiry: "2024-02-16", qty: 1, spot: 10300, price: 290.25, vol: 0.27, delta: -0.5, cash: -29025, fee: 0, shares_after: 45, net_delta_after: -5, label: null, cum_pnl: null },
    { date: "2024-01-19", action: "Sell underlying", leg_index: null, kind: "underlying", strike: null, expiry: null, qty: -5, spot: 10300, price: 10300, vol: null, delta: null, cash: 51500, fee: 5.15, shares_after: 40, net_delta_after: 0, label: "Sell", cum_pnl: null },
  ],
  trade_check: {
    cash_sum: -468060, fees_sum: 52.1, interest_sum: 1200.5, dividends_sum: 310.2, final_positions_value: 468602.3,
    capital: 1_000_000, final_equity: 1_002_000.9, engine_equity: 1_002_000.896, difference: 0.004,
  },
  stress: [
    { name: "2022 bear", spot_pct: -18, vol_pts: 12, days: 5, spot_after: 18900, pnl_unhedged: -1520.4, pnl_hedged: 310.2 },
    { name: "Apr 2025 sell-off", spot_pct: -12, vol_pts: 20, days: 3, spot_after: 20240, pnl_unhedged: 845.7, pnl_hedged: 120 },
    { name: "Custom", spot_pct: -10, vol_pts: 15, days: 1, spot_after: 20700, pnl_unhedged: -310, pnl_hedged: 0 },
  ],
  stress_position: {
    date: "2020-07-08", spot: 10492, sigma: 0.29, hedge_units: -11,
    legs: [
      { kind: "call", qty: 1, strike: 10300, expiry: "2020-07-31", days_left: 23, vol_ratio: 1.1 },
      { kind: "underlying", qty: 100, strike: null, expiry: null, days_left: null, vol_ratio: null },
    ],
  },
  hedge_profile: {
    x: [9500, 10000, 10492, 11000, 11500],
    option_expiry: [-3100, -3100, -1500, 2800, 7400],
    hedge: [10912, 5412, 0, -5588, -11088],
    hedged_expiry: [7812, 2312, -1500, -2788, -3688],
    hedged_today: [7500, 2100, 0, -2500, -3900],
    expiry: "2020-07-31", spot: 10492, hedge_units: -11, as_of: "2020-07-08",
  },
  monthly: {
    cycle_end: ["2023-12-15", "2024-01-19", "2024-02-16", "2024-03-15"],
    pnl_hedged: [900, 1200, -400, 1234], pnl_unhedged: [-2000, 3000, -1500, 2500],
    years: [2023, 2024],
    by_year: {
      "2023": {
        pnl_hedged: [null, null, null, null, null, null, null, null, null, null, null, 900],
        pnl_unhedged: [null, null, null, null, null, null, null, null, null, null, null, -2000],
      },
      "2024": {
        pnl_hedged: [1200, -400, 1234, null, null, null, null, null, null, null, null, null],
        pnl_unhedged: [3000, -1500, 2500, null, null, null, null, null, null, null, null, null],
      },
    },
  },
};

const methods: VarRowOut["method"][] = ["historical", "delta_normal"];
const rows: VarRowOut[] = methods.flatMap((method, m) => [0.95, 0.99].flatMap((level) =>
  (["unhedged", "hedged"] as const).map((book) => {
    const v = (level === 0.95 ? 12000 : 19000) * (book === "hedged" ? 0.6 : 1) * (1 + m * 0.05);
    return { method, level, book, var_usd: v, es_usd: v * 1.5, var_pct: v / 10_000, es_pct: (v * 1.5) / 10_000 };
  })));
const hist = { bin_edges: Array.from({ length: 51 }, (_, i) => -20000 + i * 1000), counts: zeros(50).map((_, i) => (i % 7) + 1) };

export const varFixture: VarResult = {
  as_of: "2025-06-30", rows,
  histograms: { historical_unhedged: hist, historical_hedged: hist },
  explain: {
    spot: 22669.665, sigma: 0.1956, capital: 1_000_000, horizon_days: 1, window_used: 500,
    window_first: "2023-06-28", window_last: "2025-06-30",
    net_delta_units: 15.03, net_gamma: 0.2, net_vega: 1234.5, net_vega_1pt: 12.345, net_theta: -310.4, hedge_units: -15.03,
    var_dS: 250_000, var_dsigma: 0.00004, cov_dS_dsigma: -0.5,
    z: { "0.95": 1.6449, "0.99": 2.3263 },
    pdf_z: { "0.95": 0.1031, "0.99": 0.0267 },
    tail_days: { unhedged: { "0.95": 25, "0.99": 5 }, hedged: { "0.95": 25, "0.99": 5 } },
    books: {
      unhedged: { delta_units: 15.03, mu_pnl: -17.4, sd_pnl: 20640.2 },
      hedged: { delta_units: 0, mu_pnl: -3.1, sd_pnl: 4100.6 },
    },
  },
  warnings: [],
};

/** Replay where the user exercised leg 1 (D44). */
export const replayUserExerciseFixture: ReplayResult = {
  ...replayFixture,
  events: [{ date: "2020-07-07", type: "user_exercise", leg_index: 1, detail: "exercised by user at intrinsic 812.40" }],
  exercise_compare: { total_pnl_user: -8400, total_pnl_model: -9800, difference: 1400 },
};

/** 2-step American put tree (D45); node (1,1) is an exercise node. */
export const treeFixture: TreeResult = {
  as_of: "2025-06-30", leg_index: 1, american: true, steps: 2, dt_days: 15, u: 1.05, d: 0.952, p: 0.49,
  price: 61.2, model_price: 60.8,
  nodes: [
    { step: 0, down: 0, t_days: 0, spot: 100, value: 61.2, intrinsic: 50, exercise: false },
    { step: 1, down: 0, t_days: 15, spot: 105, value: 45, intrinsic: 45, exercise: false },
    { step: 1, down: 1, t_days: 15, spot: 95.2, value: 54.8, intrinsic: 54.8, exercise: true },
    { step: 2, down: 0, t_days: 30, spot: 110.3, value: 39.7, intrinsic: 39.7, exercise: false },
    { step: 2, down: 1, t_days: 30, spot: 100, value: 50, intrinsic: 50, exercise: false },
    { step: 2, down: 2, t_days: 30, spot: 90.7, value: 59.3, intrinsic: 59.3, exercise: false },
  ],
};

type Entry = "buy_price" | "buy_source" | "sell_price" | "sell_source";
/** Fills the buy / sell price the way the backend does (D89): live ask and bid, else the last, else the model. */
const priced = (q: Omit<ChainQuote, Entry>): ChainQuote => {
  const live = (q.ask ?? 0) > 0;
  const last = (q.market ?? 0) > 0;
  if (live) return { ...q, buy_price: q.ask!, buy_source: "ask", sell_price: q.bid ?? 0, sell_source: "bid" };
  if (last) return { ...q, buy_price: q.market!, buy_source: "last", sell_price: q.market!, sell_source: "last" };
  return { ...q, buy_price: q.model, buy_source: "model", sell_price: q.model, sell_source: "model" };
};

const cq = (over: Partial<ChainQuote>): ChainQuote => priced({
  model: 0, delta: 0, gamma: 0, theta: 0, vega: 0, rho: 0,
  market: null, iv: null, volume: null, open_interest: null,
  bid: null, ask: null, change: null, change_pct: null, last_trade: null, contract: null, itm: false, ...over,
});

// Spot 650.99: a call is in the money below it, a put above it.
const chainRows: ChainRow[] = [
  { strike: 640, moneyness_pct: 98.31180202460868, atm: false,
    call: cq({ model: 32.4, delta: 0.589, gamma: 0.0064, theta: -0.62, vega: 61.4, rho: 20.4, market: 26.9, bid: 26.6, ask: 27.2, change: 1.45, change_pct: 5.7, iv: 0.3121, volume: 3120, open_interest: 14210, last_trade: "2026-11-27T20:58:00Z", contract: "QQQ261218C00640000", itm: true }),
    put: cq({ model: 17.9, delta: -0.413, gamma: 0.0065, theta: -0.52, vega: 61.3, rho: -13.6, market: 14.7, bid: 14.5, ask: 14.9, change: -0.8, change_pct: -5.2, iv: 0.3201, volume: 1543, open_interest: 30112, last_trade: "2026-11-27T20:57:00Z", contract: "QQQ261218P00640000" }) },
  { strike: 650, moneyness_pct: 99.84792393124318, atm: true,
    call: cq({ model: 25.17, delta: 0.534, gamma: 0.0066, theta: -0.609, vega: 61.97, rho: 18.57, market: 20.19, bid: 19.9, ask: 20.4, change: 0.95, change_pct: 4.9, iv: 0.3079, volume: 7639, open_interest: 28830, last_trade: "2026-11-27T20:59:00Z", contract: "QQQ261218C00650000", itm: true }),
    put: cq({ model: 22.83, delta: -0.468, gamma: 0.0067, theta: -0.546, vega: 61.96, rho: -16.09, market: 18.56, bid: 18.3, ask: 18.8, change: -0.62, change_pct: -3.2, iv: 0.3164, volume: 2190, open_interest: 55357, last_trade: "2026-11-27T20:59:00Z", contract: "QQQ261218P00650000" }) },
  { strike: 660, moneyness_pct: 101.38404583787769, atm: false,
    call: cq({ model: 19.2, delta: 0.478, gamma: 0.0066, theta: -0.59, vega: 61.5, rho: 16.7, market: 15.1, bid: 14.9, ask: 15.3, change: 0.5, change_pct: 3.4, iv: 0.3052, volume: 4310, open_interest: 19876, last_trade: "2026-11-27T20:55:00Z", contract: "QQQ261218C00660000" }),
    put: cq({ model: 28.4, delta: -0.523, gamma: 0.0066, theta: -0.51, vega: 61.4, rho: -18.4, itm: true }) },
];

/** Live Yahoo chain, market closed (so `refresh_seconds` is null). */
export const chainFixture: ChainResult = {
  as_of: "2026-11-27", spot: 650.99, sigma: 0.385, rate: 0.0434, q: 0.0049, american: true, source: "market",
  note: null, market_session: "2026-11-27",
  expiries: [
    { expiry: "2026-12-18", tenor_days: 21, atm_iv: null },
    { expiry: "2027-01-29", tenor_days: 63, atm_iv: null },
  ],
  expiry: "2026-12-18", tenor_days: 21, rows: chainRows, warnings: [],
  provider: "yahoo", provider_note: null,
  quote: {
    name: "Invesco QQQ Trust", price: 650.99, change: 4.12, change_pct: 0.64,
    time: "2026-11-27T21:00:00Z", market_state: "closed",
  },
  delayed_minutes: 15, fetched_at: "2026-11-28T19:32:05Z", refresh_seconds: null,
  range_usd: 78.12, range_pct: 12, capped: false,
};

/** The fields Yahoo adds on top of Polygon's end-of-day ones. */
const noLive = (q: ChainQuote): ChainQuote => priced({
  ...q, bid: null, ask: null, change: null, change_pct: null, last_trade: null, contract: null,
});

/** Yahoo failed: Polygon end-of-day chain, no quote. */
export const chainPolygonFixture: ChainResult = {
  ...chainFixture, provider: "polygon",
  provider_note: "Live quotes unavailable: Yahoo did not answer for QQQ. Showing end-of-day prices.",
  quote: null, delayed_minutes: null, fetched_at: null, refresh_seconds: null,
  rows: chainRows.map((r) => ({ ...r, call: noLive(r.call), put: noLive(r.put) })),
};

/** Model-only chain (class source): every market field is null. */
export const chainModelFixture: ChainResult = {
  ...chainFixture, source: "model", american: false, provider: null,
  note: "USATECH has no listed option chain. Prices come from the model.", market_session: null,
  quote: null, delayed_minutes: null, fetched_at: null, refresh_seconds: null,
  expiries: chainFixture.expiries.map((e) => ({ ...e, atm_iv: null })),
  rows: chainRows.map((r) => ({
    ...r,
    call: priced({ ...noLive(r.call), market: null, iv: null, volume: null, open_interest: null }),
    put: priced({ ...noLive(r.put), market: null, iv: null, volume: null, open_interest: null }),
  })),
};
