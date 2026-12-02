"""Option pricing engine (01-architecture §4, §5).

Vectorized Black-Scholes-Merton with continuous yield q. Units match Main
`backend/app/quant/pricing.py`: theta per calendar day, vega per 1.00 vol, rho per 1.00 rate.
CRR binomial (`crr_price`, `crr_greeks`) is filled in by task T01; until then they raise.
"""
from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.special import ndtr

Right = Literal["C", "P"]
DAYS_PER_YEAR = 365.0
SIGMA_FLOOR = 1e-4


@dataclass(frozen=True)
class GreeksArr:            # every field an np.ndarray of shape (m,)
    price: np.ndarray
    delta: np.ndarray
    gamma: np.ndarray
    theta: np.ndarray       # per calendar day
    vega: np.ndarray        # per 1.00 vol
    rho: np.ndarray         # per 1.00 rate


def _pdf(x: np.ndarray) -> np.ndarray:
    return np.exp(-0.5 * x * x) / np.sqrt(2.0 * np.pi)


def _sign(right) -> np.ndarray:
    """+1 for calls, -1 for puts; any other label raises."""
    right = np.atleast_1d(np.asarray(right))
    is_call, is_put = right == "C", right == "P"
    if not np.all(is_call | is_put):
        raise ValueError(f"right must be 'C' or 'P', got {sorted(set(right[~(is_call | is_put)].tolist()))}")
    return np.where(is_call, 1.0, -1.0)


def _inputs(S, K, T, r, sigma, q, right):
    w = _sign(right)
    S, K, T, r, sigma, q, w = np.broadcast_arrays(
        *(np.atleast_1d(np.asarray(a, dtype=float)) for a in (S, K, T, r, sigma, q)), w)
    return S, K, T, r, np.maximum(sigma, SIGMA_FLOOR), q, w


def intrinsic(S, K, right) -> np.ndarray:
    w = _sign(right)
    S, K, w = np.broadcast_arrays(np.atleast_1d(np.asarray(S, dtype=float)),
                                  np.atleast_1d(np.asarray(K, dtype=float)), w)
    return np.maximum(w * (S - K), 0.0)


def _bs(S, K, T, r, sigma, q, w, greeks: bool):
    expired = T <= 0
    Tl = np.where(expired, 1.0, T)                     # safe T for live math; expired rows overwritten below
    sqrtT = np.sqrt(Tl)
    d1 = (np.log(S / K) + (r - q + 0.5 * sigma**2) * Tl) / (sigma * sqrtT)
    d2 = d1 - sigma * sqrtT
    eq, er = np.exp(-q * Tl), np.exp(-r * Tl)
    Nd1, Nd2 = ndtr(w * d1), ndtr(w * d2)
    intr = np.maximum(w * (S - K), 0.0)
    price = np.where(expired, intr, w * (S * eq * Nd1 - K * er * Nd2))
    if not greeks:
        return price
    pdf = _pdf(d1)
    zero = np.zeros_like(S)
    delta = np.where(expired, np.where(intr > 0, w, 0.0), w * eq * Nd1)
    gamma = np.where(expired, zero, eq * pdf / (S * sigma * sqrtT))
    vega = np.where(expired, zero, S * eq * pdf * sqrtT)
    theta_annual = -S * eq * pdf * sigma / (2.0 * sqrtT) - w * r * K * er * Nd2 + w * q * S * eq * Nd1
    theta = np.where(expired, zero, theta_annual / DAYS_PER_YEAR)
    rho = np.where(expired, zero, w * K * Tl * er * Nd2)
    return GreeksArr(price=price, delta=delta, gamma=gamma, theta=theta, vega=vega, rho=rho)


def bs_price(S, K, T, r, sigma, q, right) -> np.ndarray:
    return _bs(*_inputs(S, K, T, r, sigma, q, right), greeks=False)


def bs_greeks(S, K, T, r, sigma, q, right) -> GreeksArr:
    return _bs(*_inputs(S, K, T, r, sigma, q, right), greeks=True)


def crr_price(S, K, T, r, sigma, q, right, *, steps: int, american: bool) -> np.ndarray:
    """Vectorized CRR binomial price (European or American); converges to `bs_price`.

    Rows with `T <= 0` return intrinsic value.
    """
    S, K, T, r, sigma, q, w = _inputs(S, K, T, r, sigma, q, right)
    Tl = np.where(T <= 0, 1.0, T)                      # safe T for live math
    price = _crr_tree(S, K, Tl, r, sigma, q, w, steps, american, keep_step2=False)
    return np.where(T <= 0, intrinsic(S, K, right), price)


def _crr_tree(S, K, T, r, sigma, q, w, steps, american, keep_step2):
    """CRR backward induction, vectorized over the m rows.

    One Python loop over ``steps``; every step operates on the full (m, i)
    column so there is never a loop over scenario rows. Returns the root price
    and, when ``keep_step2``, the three American values at step 2.
    """
    n = steps
    dt = np.where(T <= 0, 1.0, T) / n
    u = np.exp(sigma * np.sqrt(dt))
    d = 1.0 / u
    p = (np.exp((r - q) * dt) - d) / (u - d)
    if np.any((p < 0.0) | (p > 1.0)):
        raise ValueError("CRR probability outside [0, 1]; raise steps or sigma")
    disc = np.exp(-r * dt)

    u_col, d_col = u[:, None], d[:, None]
    j = np.arange(n + 1)
    spot = S[:, None] * u_col ** (n - 2 * j[None, :])                 # step n nodes
    V = np.maximum(w[:, None] * (spot - K[:, None]), 0.0)
    step2 = None
    for i in range(n, 0, -1):
        V = disc[:, None] * (p[:, None] * V[:, :i] + (1.0 - p[:, None]) * V[:, 1:i + 1])
        if american:
            spot = spot[:, :i] * d_col                 # step i-1 node j = (step i node j) * d
            exercise = np.maximum(w[:, None] * (spot - K[:, None]), 0.0)
            V = np.maximum(V, exercise)
        if keep_step2 and i == 3:
            step2 = V.copy()
    price = V[:, 0]
    return (price, step2) if keep_step2 else price


def crr_greeks(S, K, T, r, sigma, q, right, *, steps: int) -> GreeksArr:
    """American-tree Greeks, one 6m-row tree run, sliced per greek.

    vega, rho use central bumps; theta is one calendar day forward (intrinsic on
    the last day). Expired rows (`T <= 0`) return intrinsic price, delta `w` if
    in the money else 0, and zero gamma/vega/rho/theta.
    """
    S, K, T, r, sigma, q, w = _inputs(S, K, T, r, sigma, q, right)
    m = S.shape[0]
    intri = intrinsic(S, K, right)
    expired = T <= 0
    on_last = T <= 1.0 / DAYS_PER_YEAR

    Tl = np.where(expired, 1.0, T)
    dt = Tl / steps
    u = np.exp(sigma * np.sqrt(dt))
    d = 1.0 / u
    denom = S * u * u - S * d * d

    T_stack = np.tile(Tl, 6)
    r_stack = np.tile(r, 6)
    sigma_stack = np.tile(sigma, 6)
    T_stack[5 * m:6 * m] = Tl - 1.0 / DAYS_PER_YEAR   # theta bump
    r_stack[3 * m:4 * m] += 1e-4                       # rho+
    r_stack[4 * m:5 * m] -= 1e-4                       # rho-
    sigma_stack[m:2 * m] += 0.01                       # vega+
    sigma_stack[2 * m:3 * m] -= 0.01                   # vega-

    big, step2 = _crr_tree(np.tile(S, 6), np.tile(K, 6), T_stack, r_stack,
                           sigma_stack, np.tile(q, 6), np.tile(w, 6),
                           steps, True, True)
    base = big[:m]
    V20, V21, V22 = step2[:, 0][:m], step2[:, 1][:m], step2[:, 2][:m]
    delta = (V20 - V22) / denom
    gamma = ((V20 - V21) / (S * u * u - S) - (V21 - V22) / (S - S * d * d)) / (0.5 * denom)
    vega = (big[m:2 * m] - big[2 * m:3 * m]) / 0.02
    rho = (big[3 * m:4 * m] - big[4 * m:5 * m]) / 2e-4
    theta = big[5 * m:6 * m] - base

    price = np.where(expired, intri, base)
    delta = np.where(expired, np.where(intri > 0, w, 0.0), delta)
    gamma = np.where(expired, 0.0, gamma)
    vega = np.where(expired, 0.0, vega)
    rho = np.where(expired, 0.0, rho)
    theta = np.where(expired, 0.0, theta)
    theta = np.where(on_last, intri - price, theta)
    return GreeksArr(price=price, delta=delta, gamma=gamma, theta=theta, vega=vega, rho=rho)


def price_and_greeks(S, K, T, r, sigma, q, right, american, *, steps: int) -> GreeksArr:
    """Route each row to BSM (european) or the American tree; one call of each at most, input order kept."""
    S, K, T, r, sigma, q, w = _inputs(S, K, T, r, sigma, q, right)
    am = np.broadcast_to(np.atleast_1d(np.asarray(american, dtype=bool)), S.shape)
    fields = ("price", "delta", "gamma", "theta", "vega", "rho")
    out = {f: np.empty_like(S) for f in fields}
    eu = ~am
    if eu.any():
        g = _bs(S[eu], K[eu], T[eu], r[eu], sigma[eu], q[eu], w[eu], greeks=True)
        for f in fields:
            out[f][eu] = getattr(g, f)
    if am.any():
        g = crr_greeks(S[am], K[am], T[am], r[am], sigma[am], q[am], np.where(w[am] > 0, "C", "P"), steps=steps)
        for f in fields:
            out[f][am] = getattr(g, f)
    return GreeksArr(**out)


@dataclass(frozen=True)
class TreeNodes:
    spot: np.ndarray
    value: np.ndarray
    intrinsic: np.ndarray                       # (n+1, n+1); [i, j] = step i, j down-moves; NaN where j > i
    exercise: np.ndarray                        # (n+1, n+1) bool; False where j > i and on step n
    dt: float
    u: float
    d: float
    p: float


def crr_nodes(S, K, T, r, sigma, q, right, *, steps: int, american: bool) -> TreeNodes:
    """CRR binomial node grid: spot, value, intrinsic and early-exercise flag per node (task T25, D45)."""
    if T <= 0:
        raise ValueError("Leg has expired; no tree to draw")
    n = steps
    dt = T / n
    u = np.exp(sigma * np.sqrt(dt))
    d = 1.0 / u
    p = (np.exp((r - q) * dt) - d) / (u - d)
    if (p < 0.0) or (p > 1.0):
        raise ValueError("CRR probability outside [0, 1]; raise steps or sigma")
    disc = np.exp(-r * dt)
    is_call, is_put = right == "C", right == "P"
    if not (is_call or is_put):
        raise ValueError(f"right must be 'C' or 'P', got {right}")
    w = 1.0 if is_call else -1.0

    i_idx = np.arange(n + 1)[:, None]
    j_idx = np.arange(n + 1)[None, :]
    above = j_idx > i_idx
    spot = S * u ** np.where(above, np.nan, i_idx - 2 * j_idx)
    intrinsic = np.maximum(w * (spot - K), 0.0)
    value = np.full((n + 1, n + 1), np.nan)
    value[n, :] = intrinsic[n, :]
    exercise = np.zeros((n + 1, n + 1), dtype=bool)
    for i in range(n - 1, -1, -1):
        cont = disc * (p * value[i + 1, :i + 1] + (1.0 - p) * value[i + 1, 1:i + 2])
        if american:
            intr_i = intrinsic[i, :i + 1]
            value[i, :i + 1] = np.maximum(cont, intr_i)
            exercise[i, :i + 1] = intr_i > cont + 1e-12
        else:
            value[i, :i + 1] = cont
    return TreeNodes(spot=spot, value=value, intrinsic=intrinsic, exercise=exercise,
                     dt=float(dt), u=float(u), d=float(d), p=float(p))
