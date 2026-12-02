from datetime import date, datetime
from typing import Annotated, Literal
from pydantic import BaseModel, Field, field_validator, model_validator

Kind = Literal["call", "put", "underlying"]
Style = Literal["auto", "european", "american"]
GreekName = Literal["delta", "gamma", "theta", "vega", "rho"]
SweepParam = Literal["rebalance.every_n", "rebalance.band_units", "costs.hedge_bp", "rebalance.trigger"]
Objective = Literal["hedge_error", "total_pnl", "sharpe"]
Window = Literal["in_sample", "out_of_sample"]
SpotSource = Literal["live", "close"]

# ---- settings and book (01-architecture §6) ----
class Leg(BaseModel):
    kind: Kind
    qty: float
    strike_mode: Literal["pct", "abs"] = "pct"
    strike: float = 100.0
    tenor_days: int = Field(30, ge=1)
    style: Style = "european"  # = book.DEFAULT_STYLE (schemas imports no engine module)
    exercise_on: date | None = None
    entry_price: float | None = Field(None, ge=0)
    entry_source: Literal["ask", "bid", "last", "model"] | None = None
    vol_ratio_override: float | None = Field(None, ge=0.1, le=5.0)   # the user's backtest vol ratio for this leg; None = automatic (D104)

class Book(BaseModel):
    legs: list[Leg]
    as_of: date | None = None

class MarketSettings(BaseModel):
    source: Literal["class", "polygon"] = "class"
    ticker: str = "USATECH"
    multiplier: float = Field(100.0, gt=0)
    capital: float = Field(1_000_000.0, gt=0)
    rate_mode: Literal["data", "manual"] = "data"
    rate_manual: float = 0.04
    q: float = 0.007

    @model_validator(mode="after")
    def _class_ticker(self):
        if self.source == "class" and self.ticker != "USATECH":
            raise ValueError("the class source has only USATECH")
        return self

class PricingSettings(BaseModel):
    tree_steps: int = Field(200, ge=50, le=2000)

class VolSettings(BaseModel):
    source: Literal["vxn", "realized", "ewma", "manual", "implied"] = "vxn"
    realized_window: int = Field(20, ge=2)
    ewma_lambda: float = Field(0.94, gt=0, lt=1)
    manual: float = Field(0.20, gt=0)
    implied: float | None = Field(None, gt=0)
    shift_pts: float = 0.0

class CostSettings(BaseModel):
    hedge_bp: float = Field(1.0, ge=0)
    option_pct: float = Field(2.0, ge=0)

class HedgeSettings(BaseModel):
    mode: Literal["none", "delta"] = "delta"
    target: Literal["zero", "band_edge"] = "zero"

class RebalanceSettings(BaseModel):
    trigger: Literal["schedule", "band", "either"] = "schedule"
    every_n: int = Field(1, ge=1)
    unit: Literal["rolls", "days", "weeks", "months", "years"] = "rolls"
    band_units: float = Field(10.0, ge=0)

class ReplaySettings(BaseModel):
    start: date | None = None   # None until the user picks a date; nothing runs without it (D100)
    end: date | None = None   # None: the last date of the ticker's data (D95)
    at_expiry: Literal["stop", "roll"] = "roll"
    after_exercise: Literal["wait", "same_day"] = "wait"
    is_start: date = date(2020, 7, 1)
    is_end: date = date(2023, 12, 31)
    oos_start: date = date(2024, 1, 1)
    oos_end: date = date(2025, 6, 30)

class VarSettings(BaseModel):
    methods: list[Literal["historical", "parametric", "monte_carlo"]] = Field(default_factory=lambda: ["historical", "parametric", "monte_carlo"])
    levels: list[float] = Field(default_factory=lambda: [0.95, 0.99])
    horizon_days: int = Field(1, ge=1)
    window: int = Field(500, ge=50, le=5000)
    mc_draws: int = Field(10_000, ge=1_000, le=200_000)
    seed: int = 42
    vol_shocks: bool = True
    limit_pct: float = Field(2.0, gt=0)
    limit_level: float = Field(0.99, gt=0, lt=1)

class StressScenario(BaseModel):
    name: str
    spot_pct: float
    vol_pts: float
    days: int = Field(1, ge=0)

class StressSettings(BaseModel):
    scenarios: list[StressScenario] | None = None

class Settings(BaseModel):
    market: MarketSettings = Field(default_factory=MarketSettings)
    pricing: PricingSettings = Field(default_factory=PricingSettings)
    vol: VolSettings = Field(default_factory=VolSettings)
    costs: CostSettings = Field(default_factory=CostSettings)
    hedge: HedgeSettings = Field(default_factory=HedgeSettings)
    rebalance: RebalanceSettings = Field(default_factory=RebalanceSettings)
    replay: ReplaySettings = Field(default_factory=ReplaySettings)
    var: VarSettings = Field(default_factory=VarSettings)
    stress: StressSettings = Field(default_factory=StressSettings)

class RunRequest(BaseModel):
    settings: Settings = Field(default_factory=Settings)
    book: Book

# ---- /meta and /greeks (brief p2-a §3.4, D38) ----
class MetaResult(BaseModel):
    source: str
    ticker: str
    first_date: date
    last_date: date
    underlying_kind: Literal["index", "stock"]
    defaults: Settings
    presets: dict[str, list[Leg]]
    atm_strike: float
    default_preset: str = "long_call"
    preset_notes: dict[str, str]
    stress_defaults: list[StressScenario]
    vxn_applies: bool
    implied_vol: float | None = None

class TickerHit(BaseModel):
    symbol: str
    name: str
    asset_class: Literal["equity", "etf", "index"]
    exchange: str
    currency: str
    display: str
    source: Literal["class", "polygon"]

class TickerSearchResult(BaseModel):
    status: Literal["ready", "building", "unavailable"]
    hits: list[TickerHit]
    note: str | None

class GreeksRequest(RunRequest):
    greek: GreekName = "delta"
    spot_range_pct: float = Field(20.0, gt=0, le=90)
    later_days: int = Field(0, ge=0)
    leg_index: int = Field(0, ge=0)
    scenario_vol_pts: float = Field(0.0, ge=-50, le=100)

class LegGreeks(BaseModel):
    index: int
    kind: Kind
    style: Literal["european", "american"] | None      # None for an underlying leg
    strike: float | None
    expiry: date | None
    days_left: int | None
    price: float
    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float
    european_price: float | None = None
    early_exercise_premium: float | None = None
    value_usd: float
    delta_units: float
    delta_usd: float
    gamma_usd_1pct: float
    theta_usd: float
    vega_usd_1pt: float
    rho_usd_1pct: float
    moneyness_pct: float | None = None   # today's K / spot x 100 (D93); None for an underlying leg
    backtest_pct: float | None = None    # the moneyness the backtest buys each cycle x 100
    iv_today: float | None = None        # the chain's implied vol for this contract today (D98)
    vol_ratio: float = 1.0               # iv_today / base vol today, clamped; the backtest prices the leg at ratio x base vol
    vol_ratio_source: Literal["chain", "none", "user"] = "none"
    vol_ratio_reason: Literal["no_quote", "past_as_of", "manual", "no_base"] | None = None   # why the ratio is 1.0

class NetGreeks(BaseModel):
    value_usd: float
    delta_units: float
    delta_usd: float
    gamma: float
    gamma_usd_1pct: float
    theta_usd: float
    vega_usd_1pt: float
    rho_usd_1pct: float

class Curve(BaseModel):
    x: list[float]
    series: dict[str, list[float]]

class StrategyProfile(BaseModel):
    x: list[float]
    legs_profit: list[list[float]]
    legs_payoff: list[list[float]]
    cum_profit: list[list[float]]
    cum_payoff: list[list[float]]
    net_premium: float
    breakevens: list[float]
    max_profit: float | None
    max_loss: float | None
    today: list[float] = Field(default_factory=list)
    later: list[float] = Field(default_factory=list)
    pop: float | None = None
    expected_move: float | None = None
    expected_low: float | None = None
    expected_high: float | None = None
    horizon_days: int | None = None


class GreeksResult(BaseModel):
    as_of: date
    spot: float
    spot_source: SpotSource = "close"
    sigma: float
    rate: float
    q: float
    legs: list[LegGreeks]
    vol_base: str = "VXN"                # name of the backtest base vol: VXN, realized, EWMA or manual (D98)
    net: NetGreeks
    greek_vs_spot: Curve
    payoff: Curve
    greek_vs_days: Curve
    strategy: StrategyProfile
    warnings: list[str] = Field(default_factory=list)


# ---- /replay (brief p3 §3.3) ----
class RunStats(BaseModel):
    total_pnl: float
    pnl_std_ann: float
    max_drawdown_usd: float
    max_drawdown_pct: float
    sharpe: float
    hedge_error: float
    n_hedge_trades: int
    total_costs: float
    turnover: float
    n_rolls: int
    n_early_exercises: int

class ReplayEvent(BaseModel):
    date: date
    type: Literal["roll", "expiry", "early_exercise", "user_exercise"]
    leg_index: int
    detail: str


class ExerciseCompare(BaseModel):
    total_pnl_user: float
    total_pnl_model: float
    difference: float

class MonthlyYear(BaseModel):
    pnl_hedged: list[float | None]
    pnl_unhedged: list[float | None]

class MonthlyPnl(BaseModel):
    cycle_end: list[date]
    pnl_hedged: list[float]
    pnl_unhedged: list[float]
    years: list[int]
    by_year: dict[str, MonthlyYear]

class FirstLeg(BaseModel):
    leg_index: int
    K: float
    expiry: date
    m_pct: float
    vol_ratio: float = 1.0

class StressLeg(BaseModel):
    kind: Kind
    qty: float
    strike: float | None = None     # None for the underlying
    expiry: date | None = None
    days_left: int | None = None
    vol_ratio: float | None = None

class StressPosition(BaseModel):
    """What the backtest holds after its last day, and what the stress table shocks (D107)."""
    date: date
    spot: float
    sigma: float
    hedge_units: float
    legs: list[StressLeg]

class HedgeProfile(BaseModel):
    """Profit lines over spot for the backtest's last-day position and the hedge it held (D113); lists are empty with no open option."""
    x: list[float]
    option_expiry: list[float]
    hedge: list[float]
    hedged_expiry: list[float]
    hedged_today: list[float]
    expiry: date | None
    spot: float
    hedge_units: float
    as_of: date

class TradeRow(BaseModel):
    date: date
    action: Literal["Buy option", "Sell option", "Settle option", "Exercise option", "Buy underlying", "Sell underlying"]
    leg_index: int | None
    kind: Literal["call", "put", "underlying"]
    strike: float | None
    expiry: date | None
    qty: float
    spot: float
    price: float
    vol: float | None
    delta: float | None
    cash: float
    fee: float
    shares_after: float
    net_delta_after: float
    label: str | None = None        # D114: what an underlying row does to the short or long ("Sell short", "Buy to cover", ...)
    cum_pnl: float | None = None    # D97: over-cash P&L at that day's close, on settle/exercise rows only

class TradeCheck(BaseModel):
    cash_sum: float
    fees_sum: float
    interest_sum: float
    dividends_sum: float
    final_positions_value: float
    capital: float
    final_equity: float
    engine_equity: float        # the engine's last raw equity (before the cash benchmark, D95)
    difference: float

class ReplayResult(BaseModel):
    effective_start: date
    end: date
    dates: list[date]
    spot: list[float]
    sigma: list[float]
    equity_hedged: list[float]
    equity_unhedged: list[float]
    daily_pnl_hedged: list[float]
    daily_pnl_unhedged: list[float]
    net_delta_before: list[float]
    net_delta_after: list[float]
    hedge_units: list[float]
    rebalanced: list[bool]
    attribution: dict[str, list[float]]
    stats_hedged: RunStats
    stats_unhedged: RunStats
    events: list[ReplayEvent]
    band_units: float
    monthly: MonthlyPnl
    exercise_compare: ExerciseCompare | None = None
    vol_note: str = ""
    first_legs: list[FirstLeg] = Field(default_factory=list)
    trades: list[TradeRow] = Field(default_factory=list)
    trade_check: TradeCheck
    stress: list["StressRow"] = Field(default_factory=list)
    stress_position: StressPosition
    hedge_profile: HedgeProfile
    warnings: list[str] = Field(default_factory=list)

# ---- /var (brief p4 §3.2) ----
class VarRowOut(BaseModel):
    method: Literal["historical", "delta_normal", "delta_gamma", "monte_carlo"]
    level: float
    book: Literal["unhedged", "hedged"]
    var_usd: float
    es_usd: float
    var_pct: float
    es_pct: float

class Histogram(BaseModel):
    bin_edges: list[float]
    counts: list[int]

class LimitCheck(BaseModel):
    var_usd: float
    var_pct: float
    limit_pct: float
    level: float
    breach: bool
    text: str

class StressRow(BaseModel):
    name: str
    spot_pct: float
    vol_pts: float
    days: int
    spot_after: float                    # S x (1 + spot_pct / 100): the shocked spot, so the page does no maths
    pnl_unhedged: float
    pnl_hedged: float

class VarExplainBook(BaseModel):
    delta_units: float      # net delta + hedge units (hedged), the net delta (unhedged)
    mu_pnl: float           # delta-normal mean P&L over the horizon
    sd_pnl: float           # delta-normal sd of the P&L

class VarExplain(BaseModel):
    """The numbers behind the VaR table, for the "How it's calculated" box (D109). mu_pnl / sd_pnl are the delta-normal rows' own."""
    spot: float
    sigma: float
    capital: float
    horizon_days: int
    window_used: int
    window_first: date
    window_last: date
    net_delta_units: float
    net_gamma: float
    net_vega: float
    net_vega_1pt: float     # $ per 1 vol point (net_vega / 100, as greeks.net.vega_usd_1pt)
    net_theta: float
    hedge_units: float
    var_dS: float
    var_dsigma: float
    cov_dS_dsigma: float
    z: dict[str, float]     # by level, "0.95"
    pdf_z: dict[str, float]     # normal density at z, by level (D110)
    tail_days: dict[str, dict[str, int]] = Field(default_factory=dict)  # book -> level -> historical losses >= VaR (D110)
    books: dict[Literal["unhedged", "hedged"], VarExplainBook]

class VarResult(BaseModel):
    as_of: date
    spot_source: SpotSource = "close"
    window_used: int
    hedge_units: float
    rows: list[VarRowOut]
    histograms: dict[str, Histogram]
    limit: LimitCheck
    explain: VarExplain | None = None
    warnings: list[str] = Field(default_factory=list)

# ---- /scenarios (task T38, D55c) ----
class ScenarioRequest(RunRequest):
    spot_range_pct: float = Field(20.0, ge=1, le=90)
    spot_steps: int = Field(9, ge=3, le=21)
    vol_range_pts: float = Field(10.0, ge=0, le=100)
    vol_steps: int = Field(5, ge=1, le=11)
    days: int = Field(0, ge=0, le=365)

    @field_validator("spot_steps", "vol_steps")
    @classmethod
    def _odd(cls, v: int) -> int:
        if v % 2 == 0:
            raise ValueError("step counts must be odd")
        return v

class ScenarioResult(BaseModel):
    as_of: date
    spot: float
    spot_source: SpotSource = "close"
    sigma: float
    hedge_units: float
    days: int
    spot_moves_pct: list[float]
    spot_levels: list[float]
    vol_moves_pts: list[float]
    pnl_unhedged: list[list[float]]
    pnl_hedged: list[list[float]]
    warnings: list[str] = Field(default_factory=list)

# ---- /sweep (brief p5 §3.2) ----
class SweepRequest(BaseModel):
    run: RunRequest
    param: SweepParam
    values: list[float | int | str] = Field(min_length=1, max_length=12)
    objective: Objective = "hedge_error"
    window: Window = "in_sample"

class SweepRow(BaseModel):
    value: float | int | str
    hedge_error: float
    total_pnl: float
    sharpe: float
    total_costs: float
    n_hedge_trades: int

class SweepResult(BaseModel):
    window: Window
    start: date
    end: date
    param: SweepParam
    objective: Objective
    rows: list[SweepRow]
    best_value: float | int | str

# ---- /polygon/fetch (brief p6 §3.3) ----
class PolygonFetchRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    refresh: bool = False

class PolygonFetchResult(BaseModel):
    ticker: str
    rows: int
    first_date: date
    last_date: date
    path: str

# ---- /vol (task T38, D55b) ----
class VolRequest(BaseModel):
    settings: Settings = Field(default_factory=Settings)
    as_of: date | None = None

class VolHistory(BaseModel):
    as_of: date
    dates: list[date]
    implied: list[float | None]
    realized: list[float | None]
    used: list[float | None]
    implied_now: float | None
    realized_now: float | None
    used_now: float | None
    implied_rank_pct: float | None
    lookback_days: int

# ---- /tree (task T25, D45) ----
class TreeRequest(RunRequest):
    leg_index: int = Field(0, ge=0)
    steps: int = Field(10, ge=1, le=50)

class TreeNode(BaseModel):
    step: int
    down: int
    t_days: float
    spot: float
    value: float
    intrinsic: float
    exercise: bool

class TreeResult(BaseModel):
    as_of: date
    spot_source: SpotSource = "close"
    leg_index: int
    american: bool
    steps: int
    dt_days: float
    u: float
    d: float
    p: float
    price: float
    model_price: float
    nodes: list[TreeNode]


# ---- /chain (task T36, D54, D57) ----
class ChainRequest(BaseModel):
    settings: Settings = Field(default_factory=Settings)
    as_of: date | None = None
    expiry: date | None = None
    tenors: list[Annotated[int, Field(ge=1, le=730)]] = Field(default_factory=lambda: [7, 30, 60, 90],
                                                              min_length=1, max_length=6)
    max_strikes: int = Field(21, ge=5, le=201)
    width_pct: float = Field(12, ge=1, le=50)
    width_usd: float | None = Field(None, gt=0)
    with_term: bool = False
    refresh: bool = False

class ChainExpiry(BaseModel):
    expiry: date
    tenor_days: int
    atm_iv: float | None = None

class ChainQuote(BaseModel):
    model: float
    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float
    market: float | None = None
    iv: float | None = None
    volume: float | None = None
    open_interest: float | None = None
    bid: float | None = None
    ask: float | None = None
    change: float | None = None
    change_pct: float | None = None
    last_trade: datetime | None = None
    contract: str | None = None
    itm: bool
    buy_price: float | None = None
    buy_source: Literal["ask", "bid", "last", "model"] | None = None
    sell_price: float | None = None
    sell_source: Literal["ask", "bid", "last", "model"] | None = None

class ChainUnderlying(BaseModel):
    name: str | None
    price: float
    change: float | None
    change_pct: float | None
    time: datetime | None
    market_state: Literal["open", "pre", "post", "closed"]

class ChainRow(BaseModel):
    strike: float
    moneyness_pct: float
    atm: bool
    call: ChainQuote
    put: ChainQuote

class ChainResult(BaseModel):
    as_of: date
    spot: float
    sigma: float
    rate: float
    q: float
    american: bool
    source: Literal["model", "market"]
    note: str | None
    market_session: date | None
    expiries: list[ChainExpiry]
    term_structure: list[ChainExpiry]
    expiry: date
    tenor_days: int
    rows: list[ChainRow]
    warnings: list[str]
    range_usd: float
    range_pct: float
    provider: Literal["yahoo", "polygon"] | None = None
    provider_note: str | None = None
    quote: ChainUnderlying | None = None
    delayed_minutes: int | None = None
    fetched_at: datetime | None = None
    refresh_seconds: int | None = None
    capped: bool = False
