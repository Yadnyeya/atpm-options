"""Service layer for /meta and /greeks (brief p2-a §3.4).

Maps Pydantic schemas to the engine. No FastAPI here: the router owns HTTP.
Shared with task T18.
"""
from dataclasses import asdict, dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from dataclasses import replace

from backend.app.options import pricing, vol
from backend.app.options.pricing import GreeksArr
from backend.app.options.strategy import (
    lines, net_premium, breakevens, extremes, grid, expected_move, pop, hedge_profile,
)
from backend.app.options.book import moneyness, open_legs, preset_legs, value_book, PRESET_NAMES, PRESET_NOTES, LegSpec, OpenLeg
from backend.app.options import market
from backend.app.options import polygon, yahoo
from backend.app.options.polygon import cache_path
from backend.app.options.hedge import ReplayConfig, monthly_pnl, run_replay
from backend.app.options.var import VarConfig, run_stress, run_var
from backend.app.options.sweeps import validate_values, run_sweep
from src.config import ROOT
from backend.app.options.schemas import (
    GreeksRequest,
    GreeksResult,
    NetGreeks,
    StrategyProfile,
    LegGreeks,
    Leg,
    Book,
    MetaResult,
    Curve,
    Settings,
    RunRequest,
    ReplayResult,
    TradeCheck,
    TradeRow,
    MonthlyPnl,
    ReplayEvent,
    RunStats,
    VarResult,
    VarRowOut,
    Histogram,
    LimitCheck,
    StressLeg,
    VarExplain,
    StressPosition, HedgeProfile,
    StressRow,
    SweepRequest,
    SweepResult,
    SweepRow,
    PolygonFetchRequest,
    PolygonFetchResult,
    TreeRequest,
    TreeNode,
    TreeResult,
    ExerciseCompare,
    FirstLeg,
)


class DomainError(ValueError):
    """A user-facing problem → HTTP 400 with this message."""


@dataclass
class MarketInputs:
    frame: pd.DataFrame
    kind: str
    sigma: pd.Series
    as_of: date
    S: float
    vol: float
    r: float
    warnings: list[str] = field(default_factory=list)
    price_date: date | None = None
    spot_source: str = "close"

    def __post_init__(self):
        self.price_date = self.price_date or self.as_of


def resolve_as_of(frame: pd.DataFrame, as_of: date | None) -> tuple[date, list[str]]:
    """None → last date; outside range → DomainError; missing day → previous trading date."""
    index = frame.index
    first, last = index[0].date(), index[-1].date()
    if as_of is None:
        return last, []
    if as_of < first or as_of > last:
        raise DomainError(f"As-of date must be between {first} and {last}")
    idx_dates = [t.date() for t in index]
    if as_of in idx_dates:
        return as_of, []
    prev = max(d for d in idx_dates if d < as_of)
    return prev, [f"{as_of.isoformat()} is not a trading day; using {prev.isoformat()}"]


def _frame_kind_sigma(settings: Settings) -> tuple[pd.DataFrame, str, pd.Series]:
    """Frame, underlying kind and σ series for a settings object."""
    source, ticker = settings.market.source, settings.market.ticker
    frame = market.load_market(source, ticker)
    kind = market.underlying_kind(source, ticker)
    sigma = vol.vol_series(
        frame, settings.vol.source,
        realized_window=settings.vol.realized_window,
        ewma_lambda=settings.vol.ewma_lambda,
        manual=settings.vol.manual, shift_pts=settings.vol.shift_pts,
        implied=settings.vol.implied,
    )
    return frame, kind, sigma


def _base_source(settings: Settings) -> str:
    """The vol source the backtest really uses (D93): "implied" is today's number, so the past uses the VXN history
    when VXN is the ticker's own vol, else realized; every other source is as chosen."""
    if settings.vol.source != "implied":
        return settings.vol.source
    return "vxn" if market.vxn_applies(settings.market.source, settings.market.ticker.strip().upper()) else "realized"


def _replay_sigma(settings: Settings, frame: pd.DataFrame) -> tuple[pd.Series, str]:
    """Replay σ per day and its note (D93, 02-pages §14.3)."""
    v = settings.vol
    source = _base_source(settings)
    today = f" (today's implied {v.implied * 100:.1f}% is used for today only)" if v.source == "implied" else ""
    what = {"vxn": "VXN history", "realized": f"{v.realized_window}-day realized", "ewma": f"EWMA (λ {v.ewma_lambda:g})",
            "manual": f"manual {v.manual * 100:.1f}% (constant)"}[source]
    sigma = vol.vol_series(frame, source, realized_window=v.realized_window, ewma_lambda=v.ewma_lambda,
                           manual=v.manual, shift_pts=v.shift_pts)
    return sigma, f"Backtest vol: {what}{today}."


_NO_RATIO = (None, 1.0, "none", None)
_BASE_NAME = {"vxn": "VXN", "ewma": "EWMA"}   # how the Risk legs table names the base vol; others keep their source name


def _vol_ratios(settings: Settings, mi: MarketInputs, legs: list[OpenLeg],
                sigma: pd.Series | None = None) -> list[tuple[float | None, float, str, str | None]]:
    """Per leg (iv_today, vol_ratio, source, reason) (D98, 02-pages §14.7): the chain's iv for the leg's contract ÷ the
    replay's base vol on the as-of date, clamped to [0.5, 2]; a leg's user override is returned as given with source "user"
    (D104). Otherwise (None, 1.0, "none", why): "manual" vol,
    "past_as_of", "no_base" (no base vol that day) or "no_quote" (no two-sided quote within ±5% of spot of the strike, D103); an underlying leg has no ratio."""
    from backend.app.options import chain   # chain imports this module
    reason = "manual" if _base_source(settings) == "manual" else "past_as_of" if mi.as_of != mi.frame.index[-1].date() else None
    base = np.nan
    if reason is None:
        base = float((sigma if sigma is not None else _replay_sigma(settings, mi.frame)[0]).get(pd.Timestamp(mi.as_of), np.nan))
        reason = None if base > 0 else "no_base"
    symbol = market.market_symbol(settings.market.source, settings.market.ticker)
    out = []
    for leg in legs:
        if leg.kind == "underlying":
            out.append(_NO_RATIO)
            continue
        iv = chain.contract_iv(symbol, leg.kind, leg.expiry, leg.K, mi.S) if reason is None else None
        if leg.spec.vol_ratio_override is not None:   # D104: the user's ratio, as given (the iv is still shown)
            out.append((iv, leg.spec.vol_ratio_override, "user", None))
            continue
        out.append((iv, min(2.0, max(0.5, iv / base)), "chain", None) if iv else (None, 1.0, "none", reason or "no_quote"))
    return out


def _live_spot(settings: Settings, last_bar: date) -> tuple[float, date] | None:
    """The Yahoo quote price and its session date (never before the last bar), or None (D82)."""
    q = yahoo.quote(market.market_symbol(settings.market.source, settings.market.ticker))
    if q is None:
        return None
    session = pd.Timestamp(q["time"]).tz_convert("America/New_York").date() if q["time"] else last_bar
    return (q["price"], session) if session >= last_bar else None


def market_inputs(settings: Settings, as_of: date | None, live: bool = True) -> MarketInputs:
    """Frame, underlying kind, σ series and the as-of spot/vol/rate.

    D82: on the latest date `S` is the Yahoo quote and `price_date` its session (`spot_source` "live"); `as_of`
    stays the bar date for frame lookups. `live=False` (chain) keeps the bar close."""
    frame, kind, sigma = _frame_kind_sigma(settings)
    requested = as_of
    as_of, warnings = resolve_as_of(frame, as_of)
    ts = pd.Timestamp(as_of)
    sig = sigma.at[ts]
    if pd.isna(sig):
        first_valid = sigma.dropna().index[0].date()
        raise DomainError(f"No {settings.vol.source} vol on {as_of.isoformat()}; the first valid day is {first_valid}")
    r = float(frame.rate.at[ts]) if settings.market.rate_mode == "data" else settings.market.rate_manual
    mi = MarketInputs(frame=frame, kind=kind, sigma=sigma, as_of=as_of,
                      S=float(frame.close.at[ts]), vol=float(sig), r=r, warnings=warnings)
    if live and requested in (None, frame.index[-1].date()) and (quote := _live_spot(settings, as_of)):
        mi.S, mi.price_date, mi.spot_source = quote[0], quote[1], "live"
    return mi


def _price_strike(settings: Settings, spot: float, pct: float) -> float:
    """spot x pct/100 snapped to the nearest strike listed on the Yahoo expiry nearest 30 days, else 2 decimals (D85)."""
    k = spot * pct / 100
    symbol = market.market_symbol(settings.market.source, settings.market.ticker)
    try:
        today = date.today()
        expiry = min(yahoo.fetch_expiries(symbol), key=lambda e: (abs((e - today).days - 30), e))
        listed = {c["strike"] for c in yahoo.fetch_chain(symbol, expiry, trip=False)["contracts"]}
    except RuntimeError:
        listed = set()
    return min(listed, key=lambda s: (abs(s - k), s)) if listed else round(k, 2)


def _option_leg(leg, ga, *, leg_index, as_of, S, r, sigma, q, mult, steps, ratio=_NO_RATIO) -> LegGreeks:
    kind = leg.kind
    right = "C" if kind == "call" else "P"
    T = (leg.expiry - as_of).days / 365.0
    price = float(ga.price[0]); delta = float(ga.delta[0]); gamma = float(ga.gamma[0])
    theta = float(ga.theta[0]); vega = float(ga.vega[0]); rho = float(ga.rho[0])
    european_price = early = None
    if leg.american:
        european_price = float(pricing.crr_price(S, leg.K, T, r, sigma, q, right, steps=steps, american=False)[0])
        early = price - european_price
    pos = leg.qty * mult
    return LegGreeks(
        index=leg_index, kind=kind,
        style="american" if leg.american else "european",
        strike=leg.K, expiry=leg.expiry, days_left=(leg.expiry - as_of).days,
        price=price, delta=delta, gamma=gamma, theta=theta, vega=vega, rho=rho,
        european_price=european_price, early_exercise_premium=early,
        moneyness_pct=leg.K / S * 100, backtest_pct=moneyness(leg.spec, S) * 100,
        iv_today=ratio[0], vol_ratio=ratio[1], vol_ratio_source=ratio[2], vol_ratio_reason=ratio[3],
        value_usd=pos * price, delta_units=pos * delta, delta_usd=pos * delta * S,
        gamma_usd_1pct=pos * gamma * S**2 / 100, theta_usd=pos * theta,
        vega_usd_1pt=pos * vega / 100, rho_usd_1pct=pos * rho / 100,
    )


def _underlying_leg(leg, ga, *, leg_index, S) -> LegGreeks:
    return LegGreeks(index=leg_index, kind="underlying", style=None, strike=None,
                     expiry=None, days_left=None, price=float(ga.price[0]), delta=1.0,
                     gamma=0.0, theta=0.0, vega=0.0, rho=0.0, value_usd=leg.qty * S,
                     delta_units=leg.qty, delta_usd=0.0, gamma_usd_1pct=0.0,
                     theta_usd=0.0, vega_usd_1pt=0.0, rho_usd_1pct=0.0)


def _net(ev, S: float) -> NetGreeks:
    du = ev.net["delta_units"].item(); gm = ev.net["gamma"].item()
    return NetGreeks(value_usd=ev.value.item(), delta_units=du, delta_usd=du * S, gamma=gm,
                     gamma_usd_1pct=gm * S**2 / 100, theta_usd=ev.net["theta"].item(),
                     vega_usd_1pt=ev.net["vega"].item() / 100, rho_usd_1pct=ev.net["rho"].item() / 100)


def _net_value(net: dict, greek: str, grid: np.ndarray) -> np.ndarray:
    return {"delta": net["delta_units"], "gamma": net["gamma"] * grid**2 / 100,
            "theta": net["theta"], "vega": net["vega"] / 100,
            "rho": net["rho"] / 100}[greek]


def _unit_greek(ga, greek: str) -> np.ndarray:
    return {"delta": ga.delta, "gamma": ga.gamma, "theta": ga.theta,
            "vega": ga.vega, "rho": ga.rho}[greek]


def _build_strategy(legs: list[OpenLeg], legs_out: list[GreeksArr | None], S: float,
                    spot_range_pct: float, mult: float, *, v0: float, as_of, sigma: float, r: float, q: float,
                    steps: int, later_days: int, vol_pts: float) -> StrategyProfile:
    """Build the per-leg and build-up profit/payoff profile, P&L today/later and model odds for the strategy tab."""
    if not legs:
        return StrategyProfile(x=[], legs_profit=[], legs_payoff=[], cum_profit=[],
                               cum_payoff=[], net_premium=0.0, breakevens=[],
                               max_profit=0.0, max_loss=0.0)
    strikes: list[float] = []
    strat_legs: list[tuple[str, float, float | None, float]] = []
    for i, leg in enumerate(legs):
        if leg.kind == "underlying":
            strat_legs.append(("underlying", leg.qty, None, S))
        else:
            entry = leg.spec.entry_price
            model = float(legs_out[i].price)
            premium = model if entry is None else float(entry)
            strat_legs.append((leg.kind, leg.qty, leg.K, premium))
            v0 += leg.qty * mult * (premium - model)   # P&L base: entry cost (D89)
            strikes.append(leg.K)
    grid_arr = grid(S, spot_range_pct, strikes)
    payoff, profit = lines(strat_legs, grid_arr, mult)
    cum_profit = np.cumsum(profit, axis=0)
    cum_payoff = np.cumsum(payoff, axis=0)
    mx, mn = extremes(strat_legs, mult)
    sig_s = max(sigma + vol_pts / 100, vol.VOL_FLOOR)
    pnl = [value_book(legs, grid_arr, sig_s, r, q, as_of, mult=mult, steps=steps, decay_years=days / 365.0,
                      greeks=False).value - v0 for days in (0, later_days)]
    odds: dict = {}
    if strikes:
        horizon = min((pd.Timestamp(leg.expiry) - pd.Timestamp(as_of)).days for leg in legs if leg.kind != "underlying")
        T = horizon / 365.0
        move = expected_move(S, sigma, T)
        odds = dict(pop=pop(strat_legs, mult, S, sigma, r, q, T), expected_move=move,
                    expected_low=S - move, expected_high=S + move, horizon_days=horizon)
    return StrategyProfile(
        x=[float(v) for v in grid_arr],
        legs_profit=[[float(v) for v in row] for row in profit],
        legs_payoff=[[float(v) for v in row] for row in payoff],
        cum_profit=[[float(v) for v in row] for row in cum_profit],
        cum_payoff=[[float(v) for v in row] for row in cum_payoff],
        net_premium=float(net_premium(strat_legs, mult)),
        breakevens=[float(b) for b in breakevens(strat_legs, mult)],
        max_profit=None if mx is None else float(mx),
        max_loss=None if mn is None else float(mn),
        today=[float(v) for v in pnl[0]], later=[float(v) for v in pnl[1]], **odds,
    )


def greeks(req: GreeksRequest) -> GreeksResult:
    """Value a book on an as-of date and build the three Greeks-tab curves."""
    try:
        settings = req.settings
        mi = market_inputs(settings, req.book.as_of)
        as_of, S, sigma, r, q = mi.price_date, mi.S, mi.vol, mi.r, settings.market.q
        mult = settings.market.multiplier
        steps = settings.pricing.tree_steps
        p = req.spot_range_pct

        legs = open_legs([LegSpec(**leg.model_dump()) for leg in req.book.legs], as_of, S, mi.kind)
        ev = value_book(legs, S, sigma, r, q, as_of, mult=mult, steps=steps)

        ratios = _vol_ratios(settings, mi, legs)
        legs_out = []
        for i, leg in enumerate(legs):
            ga = ev.legs[i]
            legs_out.append(_underlying_leg(leg, ga, leg_index=i, S=S)
                            if leg.kind == "underlying"
                            else _option_leg(leg, ga, leg_index=i, as_of=as_of, S=S, r=r, sigma=sigma, q=q, mult=mult, steps=steps,
                                             ratio=ratios[i]))
        net = _net(ev, S)
        strat = _build_strategy(legs, legs_out, S, p, mult, v0=float(ev.value[0]), as_of=as_of, sigma=sigma, r=r, q=q,
                                steps=steps, later_days=req.later_days, vol_pts=req.scenario_vol_pts)
    except (ValueError, RuntimeError) as e:
        raise DomainError(str(e))

    grid = S * (1 + np.linspace(-p, p, 101) / 100)
    ev_today = value_book(legs, grid, sigma, r, q, as_of, mult=mult, steps=steps)
    ev_later = value_book(legs, grid, sigma, r, q, as_of, mult=mult, steps=steps,
                          decay_years=req.later_days / 365.0)

    greek_vs_spot = Curve(
        x=[float(v) for v in grid],
        series={"today": [float(v) for v in _net_value(ev_today.net, req.greek, grid)],
                "later": [float(v) for v in _net_value(ev_later.net, req.greek, grid)]})

    expiry = np.zeros(len(grid))
    for leg in legs:
        if leg.kind == "underlying":
            expiry += leg.qty * grid
        else:
            right = "C" if leg.kind == "call" else "P"
            expiry += leg.qty * mult * pricing.intrinsic(grid, leg.K, right)
    payoff = Curve(
        x=[float(v) for v in grid],
        series={"expiry": [float(v) for v in expiry], "today": [float(v) for v in ev_today.value]})

    warnings = list(mi.warnings)
    expiries = {leg.expiry for leg in legs if leg.kind != "underlying"}
    if len(expiries) > 1:
        warnings.append(
            "Legs expire on different dates; the expiry chart uses each leg's value at its own expiry")
        warnings.append("Odds use the nearest expiry")
    li = req.leg_index
    if len(legs) == 0:
        greek_vs_days = Curve(x=[], series={"value": []})
    elif 0 <= li < len(legs) and legs[li].kind != "underlying":
        leg = legs[li]
        right = "C" if leg.kind == "call" else "P"
        tenor = leg.spec.tenor_days
        ga = pricing.price_and_greeks(S, leg.K, np.arange(1, tenor + 1) / 365.0, r, sigma, q, right,
                                      leg.american, steps=steps)
        greek_vs_days = Curve(x=list(range(1, tenor + 1)),
                              series={"value": [float(v) for v in _unit_greek(ga, req.greek)]})
    else:
        greek_vs_days = Curve(x=[], series={"value": []})
        warnings.append(f"Leg {li} is not an option leg; no days curve")

    return GreeksResult(as_of=as_of, spot=S, spot_source=mi.spot_source, sigma=sigma, rate=r, q=q, legs=legs_out,
                        vol_base=_BASE_NAME.get(_base_source(settings), _base_source(settings)), net=net,
                        greek_vs_spot=greek_vs_spot, payoff=payoff, greek_vs_days=greek_vs_days, strategy=strat, warnings=warnings)


def tree(req: TreeRequest) -> TreeResult:
    """One option leg's CRR node grid for the tree view (task T25, D45)."""
    try:
        settings = req.settings
        mi = market_inputs(settings, req.book.as_of)
        as_of, S, sigma, r = mi.price_date, mi.S, mi.vol, mi.r
        q = settings.market.q
        mult = settings.market.multiplier
        steps = settings.pricing.tree_steps
        legs = open_legs([LegSpec(**leg.model_dump()) for leg in req.book.legs], as_of, S, mi.kind)
        li = req.leg_index
        if li >= len(legs):
            raise DomainError(f"No leg {li + 1} in the book")
        leg = legs[li]
        if leg.kind == "underlying":
            raise DomainError(f"Leg {li + 1} is the underlying; pick an option leg")
        right = "C" if leg.kind == "call" else "P"
        T = (leg.expiry - as_of).days / 365.0
        nd = pricing.crr_nodes(S, leg.K, T, r, sigma, q, right, steps=req.steps, american=leg.american)
        ev = value_book([leg], S, sigma, r, q, as_of, mult=mult, steps=steps)
        model_price = float(ev.legs[0].price[0])
        nodes_out = [TreeNode(step=i, down=j, t_days=i * nd.dt * 365.0,
                              spot=float(nd.spot[i, j]), value=float(nd.value[i, j]),
                              intrinsic=float(nd.intrinsic[i, j]),
                              exercise=bool(nd.exercise[i, j]))
                     for i in range(req.steps + 1) for j in range(i + 1)]
        return TreeResult(as_of=as_of, spot_source=mi.spot_source, leg_index=li, american=leg.american, steps=req.steps,
                          dt_days=nd.dt * 365.0, u=float(nd.u), d=float(nd.d), p=float(nd.p),
                          price=float(nd.value[0, 0]), model_price=model_price, nodes=nodes_out)
    except (ValueError, RuntimeError) as e:
        raise DomainError(str(e))


def replay_config(settings: Settings, book: Book, mi: MarketInputs, sigma: pd.Series) -> ReplayConfig:
    """Replay engine config from a book + settings; the book's as-of spot is the strike basis (D93) and each
    option leg carries its vol ratio (D98)."""
    specs = [LegSpec(**leg.model_dump()) for leg in book.legs]
    today = open_legs(specs, mi.price_date, mi.S, mi.kind)
    specs = [replace(sp, vol_ratio=ratio[1]) for sp, ratio in zip(specs, _vol_ratios(settings, mi, today, sigma))]
    return ReplayConfig(
        specs=specs, mult=settings.market.multiplier, capital=settings.market.capital,
        q=settings.market.q, rate_mode=settings.market.rate_mode,
        rate_manual=settings.market.rate_manual, steps=settings.pricing.tree_steps,
        hedge_mode=settings.hedge.mode, target=settings.hedge.target,
        trigger=settings.rebalance.trigger, every_n=settings.rebalance.every_n,
        unit=settings.rebalance.unit, band_units=settings.rebalance.band_units,
        hedge_bp=settings.costs.hedge_bp, option_pct=settings.costs.option_pct,
        at_expiry=settings.replay.at_expiry, after_exercise=settings.replay.after_exercise, start=settings.replay.start,
        end=settings.replay.end, s_asof=mi.S,
    )


def _to_run_stats(stats: dict) -> RunStats:
    return RunStats(**{k: float(v) for k, v in stats.items()})


def replay(req: RunRequest) -> ReplayResult:
    """Delta-hedge replay over the replay window: hedged vs unhedged series and stats."""
    try:
        settings = req.settings
        if settings.replay.start is None:
            raise DomainError("Pick a start date to run the backtest")
        mi = market_inputs(settings, req.book.as_of)
        if settings.replay.start > (settings.replay.end or mi.frame.index[-1].date()):
            raise DomainError("Start must be before End")
        sigma, vol_note = _replay_sigma(settings, mi.frame)
        out = run_replay(mi.frame, sigma, replay_config(settings, req.book, mi, sigma), mi.kind)
        hedged, unhedged = out.hedged, out.unhedged
        end_date = out.dates[-1].date()
        events = [ReplayEvent(date=e["date"], type=e["type"], leg_index=e["leg_index"],
                              detail=e.get("detail", "")) for e in hedged.events]
        stress_warnings: list[str] = []
        scenarios = ([s.model_dump() for s in settings.stress.scenarios]
                     if settings.stress.scenarios else market.stress_defaults(mi.frame, stress_warnings))
        S_end, sigma_end, h_end = float(out.spot[-1]), float(out.sigma[-1]), float(hedged.hedge_units[-1])
        stress = run_stress(hedged.end_legs, S_end, sigma_end, hedged.end_rate, h_end, scenarios,
                            settings.market.multiplier, settings.market.q, settings.pricing.tree_steps, out.dates[-1])
        position = StressPosition(date=end_date, spot=S_end, sigma=sigma_end, hedge_units=h_end, legs=[
            StressLeg(kind=l.kind, qty=l.qty) if l.kind == "underlying" else
            StressLeg(kind=l.kind, qty=l.qty, strike=l.K, expiry=l.expiry.date(),
                      days_left=(l.expiry - out.dates[-1]).days, vol_ratio=l.spec.vol_ratio)
            for l in hedged.end_legs])
        profile = hedge_profile(hedged.end_legs, S_end, sigma_end, hedged.end_rate, h_end, out.dates[-1],
                                mult=settings.market.multiplier, q=settings.market.q, steps=settings.pricing.tree_steps)
        return ReplayResult(
            effective_start=out.effective_start, end=end_date,
            dates=[t.date() for t in out.dates],
            spot=[float(v) for v in out.spot], sigma=[float(v) for v in out.sigma],
            equity_hedged=[float(v) for v in hedged.equity],
            equity_unhedged=[float(v) for v in unhedged.equity],
            daily_pnl_hedged=[float(v) for v in hedged.daily_pnl],
            daily_pnl_unhedged=[float(v) for v in unhedged.daily_pnl],
            net_delta_before=[float(v) for v in hedged.net_delta_before],
            net_delta_after=[float(v) for v in hedged.net_delta_after],
            hedge_units=[float(v) for v in hedged.hedge_units],
            rebalanced=[bool(v) for v in hedged.rebalanced],
            attribution={k: [float(v) for v in arr] for k, arr in hedged.attribution.items()},
            stats_hedged=_to_run_stats(hedged.stats),
            stats_unhedged=_to_run_stats(unhedged.stats),
            events=events, band_units=settings.rebalance.band_units,
            monthly=MonthlyPnl(**monthly_pnl(
                [t.date() for t in out.dates], hedged.equity, unhedged.equity,
                [e.date for e in events if e.type == "roll"])),
            exercise_compare=out.exercise_compare, vol_note=vol_note,
            first_legs=[FirstLeg(**fl) for fl in hedged.first_legs],
            trades=[TradeRow(**t) for t in hedged.trades], trade_check=TradeCheck(**hedged.trade_check),
            stress=[StressRow(**s) for s in stress], stress_position=position,
            hedge_profile=HedgeProfile(**profile, spot=S_end, hedge_units=h_end, as_of=end_date),
            warnings=list(out.warnings) + stress_warnings,
        )
    except (ValueError, RuntimeError) as e:
        raise DomainError(str(e))


def var_config(settings: Settings) -> VarConfig:
    """VaR engine config from the settings block."""
    methods = list(settings.var.methods)
    if not methods:
        raise DomainError("Pick at least one VaR method")
    for level in settings.var.levels:
        if not 0.0 < level < 1.0:
            raise DomainError("VaR levels must be between 0 and 1")
    return VarConfig(
        methods=methods, levels=list(settings.var.levels),
        horizon_days=settings.var.horizon_days, window=settings.var.window,
        mc_draws=settings.var.mc_draws, seed=settings.var.seed,
        vol_shocks=settings.var.vol_shocks, limit_pct=settings.var.limit_pct,
        limit_level=settings.var.limit_level, capital=settings.market.capital,
        mult=settings.market.multiplier, q=settings.market.q,
        steps=settings.pricing.tree_steps, hedge_mode=settings.hedge.mode,
    )


def var(req: RunRequest) -> VarResult:
    """Historical / parametric / Monte-Carlo VaR and a limit check."""
    try:
        settings = req.settings
        mi = market_inputs(settings, req.book.as_of)
        dsigma = vol.vol_change_series(mi.frame, settings.vol.source,
                                       realized_window=settings.vol.realized_window,
                                       ewma_lambda=settings.vol.ewma_lambda)
        legs = open_legs([LegSpec(**leg.model_dump()) for leg in req.book.legs],
                         mi.price_date, mi.S, mi.kind)
        cfg = var_config(settings)
        out = run_var(mi.frame, mi.sigma, dsigma, legs, mi.as_of, mi.r, cfg,
                      S=mi.S, price_date=mi.price_date)
        rows = [VarRowOut(method=r.method, level=r.level, book=r.book, var_usd=r.var_usd,
                          es_usd=r.es_usd, var_pct=r.var_pct, es_pct=r.es_pct)
                for r in out.rows]
        histograms = {key: Histogram(
            bin_edges=edges.tolist(), counts=counts.tolist())
            for key, losses in out.hist_losses.items()
            for counts, edges in [np.histogram(np.asarray(losses, dtype=float), bins=50)]}
        limit = LimitCheck(**{k: (bool(v) if k in ("breach",) else v)
                              for k, v in out.limit.items()})
        return VarResult(as_of=out.as_of, spot_source=mi.spot_source, window_used=out.window_used,
                         hedge_units=out.hedge_units, rows=rows, histograms=histograms,
                         limit=limit, explain=VarExplain(**out.explain), warnings=list(mi.warnings + out.warnings))
    except (ValueError, RuntimeError) as e:
        raise DomainError(str(e))


def sweep(req: SweepRequest) -> SweepResult:
    """Replay one setting over many values and pick the best by objective."""
    try:
        settings = req.run.settings
        mi = market_inputs(settings, req.run.book.as_of)
        sigma, _ = _replay_sigma(settings, mi.frame)
        base = replay_config(settings, req.run.book, mi, sigma)
        is_range = (settings.replay.is_start, settings.replay.is_end)
        oos_range = (settings.replay.oos_start, settings.replay.oos_end)
        report = run_sweep(mi.frame, sigma, base, mi.kind, req.param, req.values,
                           req.objective, req.window, is_range, oos_range)
        rows = [SweepRow(**r) for r in report["rows"]]
        return SweepResult(window=report["window"], start=report["start"],
                           end=report["end"], param=report["param"],
                           objective=report["objective"], rows=rows,
                           best_value=report["best_value"])
    except (ValueError, RuntimeError) as e:
        raise DomainError(str(e))


def polygon_fetch(req: PolygonFetchRequest) -> PolygonFetchResult:
    """Return cached Polygon bars: row count, date range and cached parquet path."""
    try:
        ticker = req.ticker.strip().upper()
        frame = polygon.load_or_fetch(ticker, refresh=req.refresh)
        if req.refresh:
            market.clear_cache("polygon", ticker)
        idx = frame.index
        return PolygonFetchResult(
            ticker=ticker, rows=len(frame),
            first_date=idx[0].date(), last_date=idx[-1].date(),
            path=str(cache_path(ticker).relative_to(ROOT)),
        )
    except (ValueError, RuntimeError) as e:
        raise DomainError(str(e))


def meta(source: str, ticker: str) -> MetaResult:
    """Defaults, presets, and frame boundaries for a data source.

    Every source starts the replay at the first bar on or after (last bar - 2 years), D101.
    Polygon tickers also seed the sweep windows from the bars: is_start = first bar,
    oos_end = last bar, is_end = 70% through, oos_start the day after; the dividend
    yield feeds market.q.
    """
    try:
        frame = market.load_market(source, ticker)
        kind = market.underlying_kind(source, ticker)
        defaults = Settings()
        defaults.market.source, defaults.market.ticker = source, ticker
        mult = defaults.market.multiplier
        spot = quote[0] if (quote := _live_spot(defaults, frame.index[-1].date())) else float(frame.close.iloc[-1])
        presets = {name: [Leg(**asdict(spec)) if spec.kind == "underlying" else
                          Leg(**asdict(spec) | {"strike_mode": "abs", "strike": _price_strike(defaults, spot, spec.strike)})
                          for spec in preset_legs(name, mult)]
                   for name in PRESET_NAMES}
        stress = market.stress_defaults(frame)
        applies = market.vxn_applies(source, ticker.strip().upper())
        result = MetaResult(source=source, ticker=ticker,
                          first_date=frame.index[0].date(), last_date=frame.index[-1].date(),
                          underlying_kind=kind, defaults=defaults, presets=presets,
                          atm_strike=_price_strike(defaults, spot, 100.0),
                          preset_notes=PRESET_NOTES, stress_defaults=stress, vxn_applies=applies)
        last = frame.index[-1].date()
        two_years_back = last.replace(year=last.year - 2, day=28) if (last.month, last.day) == (2, 29) else last.replace(year=last.year - 2)
        result.defaults.replay.start = frame.index[frame.index >= pd.Timestamp(two_years_back)][0].date()   # D101
        if source == "polygon":
            ticker = ticker.upper()
            defaults.market.ticker = ticker
            if not applies:
                defaults.vol.source = "realized"
            idx = frame.index
            n = len(frame)
            ri = result.defaults.replay
            ri.is_start = idx[0].date()
            ri.oos_end = idx[-1].date()
            ri.is_end = idx[int(0.7 * n)].date()
            ri.oos_start = idx[int(0.7 * n) + 1].date()
            close = float(frame.close.iloc[-1])
            q = 0.0
            try:
                yld = polygon.fetch_dividend_yield(ticker, idx[-1].date(), close)
            except RuntimeError:
                yld = None
            if yld is not None:
                q = yld
            result.defaults.market.q = q
        iv = yahoo.atm_iv(market.market_symbol(source, ticker))
        if iv is not None:
            result.implied_vol = defaults.vol.implied = round(iv, 4)
            defaults.vol.source = "implied"
        return result
    except (ValueError, RuntimeError) as e:
        raise DomainError(str(e))
