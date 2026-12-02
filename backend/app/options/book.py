"""Book resolution, presets and vectorized valuation (01-architecture §4, §7.1).

Turn leg specs into open legs (strike, expiry, style), value a book under one or
many scenarios with per-leg and net Greeks, and expose sixteen presets plus their
notes. No FastAPI or Pydantic imports.
"""
import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd

from backend.app.options.pricing import GreeksArr, bs_price, crr_price, price_and_greeks

UnderlyingKind = Literal["index", "stock"]
Style = Literal["auto", "european", "american"]
DEFAULT_STYLE: Style = "european"  # D91: a new leg is European; "auto" stays selectable

_FIELDS = ("price", "delta", "gamma", "theta", "vega", "rho")
_NET_KEYS = ("delta_units", "gamma", "theta", "vega", "rho")

PRESET_NAMES = ["short_straddle", "long_call", "long_put", "protective_put", "covered_call",
                "collar", "bull_call_spread", "short_strangle", "iron_condor",
                "long_straddle", "long_strangle", "bull_put_spread", "bear_call_spread",
                "bear_put_spread", "butterfly_call", "butterfly_put"]

PRESET_NOTES: dict[str, str] = {
    "protective_put": "Long stock + long put. The put sets a floor at its strike and keeps the upside. By put-call parity it has the same payoff as a long call plus a bond paying the strike at expiry.",
    "long_straddle": "Long call + long put, same strike. Profits from a big move either way. Max loss is the premium paid, only if the stock ends exactly at the strike.",
    "long_strangle": "Long lower-strike put + long higher-strike call. Cheaper than a straddle but needs a bigger move. Max loss over the whole range between the strikes.",
    "bull_put_spread": "Buy the lower-strike put, sell the higher-strike put. Net credit; keeps it if the stock ends above the higher strike.",
    "bear_call_spread": "Sell the lower-strike call, buy the higher-strike call. Net credit; payoff 0 below K1 and −(K2 − K1) above K2.",
    "bear_put_spread": "Buy the higher-strike put, sell the lower-strike put. Net debit; payoff K2 − K1 below K1 and 0 above K2.",
    "butterfly_call": "Long one K1 call, short two K2 calls, long one K3 call. Max profit if the stock ends at the middle strike; loss limited to the net cost.",
    "butterfly_put": "Long one K1 put, short two K2 puts, long one K3 put. Same shape as the call butterfly: bets the stock stays near the middle strike.",
}


@dataclass(frozen=True)
class LegSpec:
    kind: str                 # "call" | "put" | "underlying"
    qty: float                # contracts (options) or units (underlying); < 0 short
    strike_mode: str = "pct"  # "pct" | "abs"
    strike: float = 100.0
    tenor_days: int = 30
    style: str = DEFAULT_STYLE  # "auto" | "european" | "american"
    exercise_on: date | None = None  # user-chosen early exercise day (American legs only)
    entry_price: float | None = None  # per-unit fill price (D89); read by the strategy profile only
    entry_source: str | None = None
    vol_ratio_override: float | None = None  # the user's ratio for this leg (D104); overrides the automatic one in the replay
    vol_ratio: float = 1.0  # the leg's vol ÷ the base vol (D98); set by the replay only, so today's book and VaR use 1.0


@dataclass(frozen=True)
class OpenLeg:
    kind: str
    qty: float
    K: float | None           # None for underlying
    expiry: date | None       # None for underlying
    american: bool            # False for underlying
    spec: LegSpec


@dataclass
class BookEval:
    value: np.ndarray                 # (n,) book value in $
    legs: list[GreeksArr]             # one per leg, per-unit values, each field (n,)
    net: dict[str, np.ndarray]        # D39 keys below, each (n,)


_PRESETS: dict[str, tuple[tuple[str, float, float], ...]] = {
    "short_straddle": (("call", -1.0, 100.0), ("put", -1.0, 100.0)),
    "long_call": (("call", 1.0, 100.0),),
    "long_put": (("put", 1.0, 100.0),),
    "protective_put": (("underlying", 1.0, 100.0), ("put", 1.0, 95.0)),
    "covered_call": (("underlying", 1.0, 100.0), ("call", -1.0, 105.0)),
    "collar": (("underlying", 1.0, 100.0), ("put", 1.0, 95.0), ("call", -1.0, 105.0)),
    "bull_call_spread": (("call", 1.0, 100.0), ("call", -1.0, 105.0)),
    "short_strangle": (("call", -1.0, 105.0), ("put", -1.0, 95.0)),
    "iron_condor": (("put", -1.0, 95.0), ("put", 1.0, 90.0), ("call", -1.0, 105.0), ("call", 1.0, 110.0)),
    "long_straddle": (("call", 1.0, 100.0), ("put", 1.0, 100.0)),
    "long_strangle": (("put", 1.0, 95.0), ("call", 1.0, 105.0)),
    "bull_put_spread": (("put", 1.0, 95.0), ("put", -1.0, 105.0)),
    "bear_call_spread": (("call", -1.0, 95.0), ("call", 1.0, 105.0)),
    "bear_put_spread": (("put", 1.0, 105.0), ("put", -1.0, 95.0)),
    "butterfly_call": (("call", 1.0, 95.0), ("call", -2.0, 100.0), ("call", 1.0, 105.0)),
    "butterfly_put": (("put", 1.0, 95.0), ("put", -2.0, 100.0), ("put", 1.0, 105.0)),
}


def is_american(style: str, kind: UnderlyingKind) -> bool:
    """American for explicit "american"; "auto" defaults to American for a stock, European for an index."""
    if style == "american":
        return True
    if style == "european":
        return False
    if style == "auto":
        return kind == "stock"
    raise ValueError(f"Unknown style: {style}")


def strike_step(S: float) -> float:
    """Spacing of listed strikes at spot S (D93): 1 below 1,000; 5 below 10,000; 25 above."""
    return 1.0 if S < 1000 else 5.0 if S < 10000 else 25.0


def moneyness(spec: LegSpec, s_asof: float) -> float:
    """K ÷ spot a backtest purchase repeats (D93): pct strike ÷ 100, abs strike ÷ the as-of spot."""
    return spec.strike / 100.0 if spec.strike_mode == "pct" else spec.strike / s_asof


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def monthly_expiry(d: date, tenor_days: int, trading_days: pd.DatetimeIndex | None = None) -> date:
    """Third Friday nearest d + tenor among those at least 7 days after d (tie: later). A Friday that is not
    in `trading_days` settles on the last trading day before it (D93); past the data it stays the Friday."""
    target = d + timedelta(days=tenor_days)
    fridays = []
    for k in range((target.year - d.year) * 12 + target.month - d.month + 2):
        y, m0 = divmod(d.year * 12 + d.month - 1 + k, 12)
        if (f := third_friday(y, m0 + 1)) >= d + timedelta(days=7):
            fridays.append(f)
    f = min(fridays, key=lambda f: (abs((f - target).days), -f.toordinal()))
    if trading_days is not None:
        j = trading_days.searchsorted(pd.Timestamp(f), side="right")
        if j < len(trading_days):
            f = trading_days[j - 1].date()
    return f


def open_legs(specs: list[LegSpec], open_date: date, S: float, kind: UnderlyingKind, *,
              s_asof: float | None = None, trading_days: pd.DatetimeIndex | None = None) -> list[OpenLeg]:
    """Resolve each spec to an open leg: K by strike_mode, expiry by tenor, style by kind.

    With `s_asof` this is a backtest purchase (D93): K = moneyness × S rounded to the strike step and the expiry
    is the third-Friday monthly. Without it, today's book: K as given (pct × S unsnapped), expiry = open + tenor.
    """
    legs: list[OpenLeg] = []
    for s in specs:
        if s.kind not in ("call", "put", "underlying"):
            raise ValueError(f"Unknown leg kind: {s.kind}")
        if s.strike_mode not in ("pct", "abs"):
            raise ValueError(f"Unknown strike_mode: {s.strike_mode}")
        if s.kind == "underlying":
            legs.append(OpenLeg(kind="underlying", qty=s.qty, K=None, expiry=None, american=False, spec=s))
            continue
        if s_asof is None:
            K = s.strike / 100.0 * S if s.strike_mode == "pct" else s.strike
            expiry = open_date + timedelta(days=s.tenor_days)
        else:
            step = strike_step(S)
            K = max(step, math.floor(moneyness(s, s_asof) * S / step + 0.5) * step)
            expiry = monthly_expiry(open_date, s.tenor_days, trading_days)
        legs.append(OpenLeg(kind=s.kind, qty=s.qty, K=K, expiry=expiry,
                            american=is_american(s.style, kind), spec=s))
    return legs


def _empty_net(n: int, greeks: bool) -> dict[str, np.ndarray]:
    return {k: np.zeros(n, dtype=float) for k in _NET_KEYS} if greeks else {}


def value_book(legs: list[OpenLeg], S, sigma, r, q: float, on_date: date, *, mult: float, steps: int,
               decay_years: float = 0.0, greeks: bool = True) -> BookEval:
    """Value an open book over the scenarios with per-leg and net Greeks (D39)."""
    arrs = [np.atleast_1d(np.asarray(a, dtype=float)) for a in (S, sigma, r, q)]
    shape = np.broadcast(*arrs).shape
    S, sigma, r, q = (np.broadcast_to(a, shape) for a in arrs)
    n = shape[0]

    value = np.zeros(n, dtype=float)
    net = _empty_net(n, greeks)
    legs_out: list[GreeksArr] = [None] * len(legs)

    s_rows, k_rows, t_rows, r_rows, sig_rows, q_rows, right_rows, am_rows = [], [], [], [], [], [], [], []
    option_order: list[tuple[int, OpenLeg]] = []

    for i, leg in enumerate(legs):
        if leg.kind == "underlying":
            legs_out[i] = GreeksArr(price=S.copy(), delta=np.ones(n), gamma=np.zeros(n),
                                    theta=np.zeros(n), vega=np.zeros(n), rho=np.zeros(n))
            value += leg.qty * S
            if greeks:
                net["delta_units"] += leg.qty
            continue
        right = "C" if leg.kind == "call" else "P"
        exp = pd.Timestamp(leg.expiry)
        if isinstance(on_date, pd.DatetimeIndex):
            T = np.maximum((exp - on_date).days / 365.0 - decay_years, 0.0)
        else:
            T = max((exp - pd.Timestamp(on_date)).days / 365.0 - decay_years, 0.0)
        option_order.append((i, leg))
        s_rows.append(S)
        k_rows.append(np.full(n, leg.K, dtype=float))
        t_rows.append(np.broadcast_to(np.asarray(T, dtype=float), (n,)).copy())
        r_rows.append(r)
        sig_rows.append(sigma * leg.spec.vol_ratio)
        q_rows.append(np.full(n, q, dtype=float))
        right_rows.append(np.full(n, right))
        am_rows.append(np.full(n, leg.american, dtype=bool))

    if option_order:
        all_S = np.concatenate(s_rows)
        all_K = np.concatenate(k_rows)
        all_T = np.concatenate(t_rows)
        all_R = np.concatenate(r_rows)
        all_SIG = np.concatenate(sig_rows)
        all_Q = np.concatenate(q_rows)
        all_RIGHT = np.concatenate(right_rows)
        all_AM = np.concatenate(am_rows)
        if greeks:
            g = price_and_greeks(all_S, all_K, all_T, all_R, all_SIG, all_Q, all_RIGHT, all_AM, steps=steps)
            for block_i, (_pos, leg) in enumerate(option_order):
                block = slice(block_i * n, (block_i + 1) * n)
                ga = GreeksArr(**{f: getattr(g, f)[block] for f in _FIELDS})
                legs_out[_pos] = ga
                value += leg.qty * mult * ga.price
                net["delta_units"] += leg.qty * mult * ga.delta
                net["gamma"] += leg.qty * mult * ga.gamma
                net["theta"] += leg.qty * mult * ga.theta
                net["vega"] += leg.qty * mult * ga.vega * leg.spec.vol_ratio  # per point of the base vol
                net["rho"] += leg.qty * mult * ga.rho
        else:
            if all_AM.any():
                price_all = crr_price(all_S, all_K, all_T, all_R, all_SIG, all_Q, all_RIGHT,
                                      steps=steps, american=True)
            else:
                price_all = bs_price(all_S, all_K, all_T, all_R, all_SIG, all_Q, all_RIGHT)
            for block_i, (_pos, leg) in enumerate(option_order):
                block = slice(block_i * n, (block_i + 1) * n)
                value += leg.qty * mult * price_all[block]

    return BookEval(value=value, legs=legs_out if greeks else [], net=net)


def preset_legs(name: str, multiplier: float) -> list[LegSpec]:
    """The sixteen presets: all tenor 30 days, pct strikes, default style; "underlying" legs use `multiplier` units."""
    if name not in _PRESETS:
        raise KeyError(f"Unknown preset: {name}")
    legs: list[LegSpec] = []
    for kind, qty, strike in _PRESETS[name]:
        legs.append(LegSpec(kind=kind, qty=multiplier if kind == "underlying" else qty,
                            strike_mode="pct", strike=strike, tenor_days=30, style=DEFAULT_STYLE))
    return legs
