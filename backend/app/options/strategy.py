"""Strategy profile: per-leg and build-up profit/payoff lines, breakevens, max
profit/loss, and the grid. HW4 presets and notes live in book.py (T31, D49-D50).

Pure numpy, no FastAPI. A leg is ``(kind, qty, K, premium)`` where ``K`` is
``None`` for an ``underlying`` leg and ``premium`` is the per-unit cost (an
option's price, or the stock's entry spot). Options scale by the multiplier; the
underlying scales by 1 (its ``qty`` is already in units).
"""
from typing import Literal, Sequence, Tuple

import numpy as np
from scipy.special import ndtr

from backend.app.options.book import OpenLeg, value_book
from backend.app.options.pricing import intrinsic

Kind = Literal["call", "put", "underlying"]
Leg = Tuple[Kind, float, float | None, float]


def _strikes(legs: Sequence[Leg]) -> list[float]:
    return sorted({K for kind, _q, K, _p in legs if kind != "underlying"})


def net_premium(legs: Sequence[Leg], mult: float) -> float:
    """Net debit (>0) or credit (<0): sum of per-leg option cost, underlying excluded."""
    return float(sum(qty * mult * prem for kind, qty, _K, prem in legs if kind != "underlying"))


def lines(legs: Sequence[Leg], grid: np.ndarray, mult: float) -> Tuple[np.ndarray, np.ndarray]:
    """Per-leg payoff and profit on ``grid``; each is ``(len(legs), len(grid))``."""
    grid = np.asarray(grid, dtype=float)
    payoff = np.empty((len(legs), len(grid)), dtype=float)
    profit = np.empty((len(legs), len(grid)), dtype=float)
    for i, (kind, qty, K, prem) in enumerate(legs):
        if kind == "underlying":
            payoff[i] = qty * grid
            profit[i] = qty * (grid - prem)
        else:
            right = "C" if kind == "call" else "P"
            ins = intrinsic(grid, K, right)
            payoff[i] = qty * mult * ins
            profit[i] = qty * mult * (ins - prem)
    return payoff, profit


def _tail_slope(legs: Sequence[Leg], mult: float) -> float:
    """Slope of the total profit for S -> infinity."""
    call = sum(qty * mult for kind, qty, _K, prem in legs if kind == "call")
    underlying = sum(qty for kind, qty, _K, prem in legs if kind == "underlying")
    return call + underlying


def breakevens(legs: Sequence[Leg], mult: float) -> list[float]:
    """Exact roots of total profit on [0, inf): interpolate the piecewise-linear curve."""
    strikes = _strikes(legs)
    points = np.array([0.0, *strikes], dtype=float)
    _, profit = lines(legs, points, mult)
    f = profit.sum(axis=0)
    roots: list[float] = []
    for i in range(len(points) - 1):
        a, b, fa, fb = float(points[i]), float(points[i + 1]), float(f[i]), float(f[i + 1])
        if abs(fa) < 1e-9:
            roots.append(a)
        if fa * fb < 0:
            roots.append(a - fa * (b - a) / (fb - fa))
    if legs:
        last, fl = float(points[-1]), float(f[-1])
        slope = _tail_slope(legs, mult)
        if fl * slope < 0:
            roots.append(last - fl / slope)
        elif abs(fl) < 1e-9:
            roots.append(last)
    roots.sort()
    deduped: list[float] = []
    for r in roots:
        if not deduped or abs(r - deduped[-1]) > 1e-9:
            deduped.append(r)
    return deduped


def expected_move(S: float, sigma: float, T: float) -> float:
    """One-sigma move of the underlying over T years: S * sigma * sqrt(T)."""
    return float(S * sigma * np.sqrt(T))


def pop(legs: Sequence[Leg], mult: float, S: float, sigma: float, r: float, q: float, T: float) -> float:
    """Model probability of profit at expiry: lognormal mass of the intervals between breakevens where profit > 0."""
    b = np.array(breakevens(legs, mult))
    edges = np.concatenate([[0.0], b, [np.inf]])
    tests = np.concatenate([[b[0] / 2], (b[:-1] + b[1:]) / 2, [2 * b[-1]]]) if len(b) else np.array([S])
    wins = lines(legs, tests, mult)[1].sum(axis=0) > 0
    with np.errstate(divide="ignore"):
        d = (np.log(edges / S) - (r - q - sigma ** 2 / 2) * T) / (sigma * np.sqrt(T))
    return float(np.diff(ndtr(d))[wins].sum())


def extremes(legs: Sequence[Leg], mult: float) -> Tuple[float | None, float | None]:
    """Max/min of total profit at 0 and the strikes; None on a side with open tail."""
    strikes = _strikes(legs)
    _, profit = lines(legs, np.array([0.0, *strikes], dtype=float), mult)
    f = profit.sum(axis=0)
    slope = _tail_slope(legs, mult)
    max_profit = None if slope > 0 else float(np.max(f))
    max_loss = None if slope < 0 else float(np.min(f))
    return max_profit, max_loss


def grid(S: float, spot_range_pct: float, strikes: Sequence[float], n: int = 201) -> np.ndarray:
    """linspace across the spot range plus every strike and the spot, strictly increasing."""
    strikes = np.asarray(strikes, dtype=float)
    if len(strikes):
        lo = min(S * (1 - spot_range_pct / 100), 0.9 * strikes.min())
        hi = max(S * (1 + spot_range_pct / 100), 1.1 * strikes.max())
    else:
        lo = S * (1 - spot_range_pct / 100)
        hi = S * (1 + spot_range_pct / 100)
    base = np.linspace(lo, hi, n)
    pts = np.unique(np.concatenate([base, strikes, [S]]))
    return pts


def hedge_profile(legs: Sequence[OpenLeg], S: float, sigma: float, r: float, h: float, on_date, *,
                  mult: float, q: float, steps: int, spot_range_pct: float = 20.0) -> dict:
    """Profit lines of the backtest's last-day position over spot (D113), valued like the stress table (`value_book`).

    Profit is measured from the position's value on `on_date` at `S`: `option_expiry` at the nearest open option expiry
    (later legs keep their remaining time), `hedge` = h x (x - S), `hedged_today` on `on_date` itself. Empty lists when
    no option leg is open; interest and dividends are ignored."""
    opts = [l for l in legs if l.kind != "underlying"]
    if not opts:
        return {"x": [], "option_expiry": [], "hedge": [], "hedged_expiry": [], "hedged_today": [], "expiry": None}
    x = grid(S, spot_range_pct, [l.K for l in opts])
    kw = dict(mult=mult, steps=steps, greeks=False)
    base = value_book(list(legs), S, sigma, r, q, on_date, **kw).value[0]
    expiry = min(l.expiry for l in opts)
    at_expiry = value_book(list(legs), x, sigma, r, q, on_date, decay_years=(expiry - on_date).days / 365.0, **kw).value - base
    today = value_book(list(legs), x, sigma, r, q, on_date, **kw).value - base
    hedge = h * (x - S)
    return {"x": x.tolist(), "option_expiry": at_expiry.tolist(), "hedge": hedge.tolist(),
            "hedged_expiry": (at_expiry + hedge).tolist(), "hedged_today": (today + hedge).tolist(),
            "expiry": expiry.date()}
