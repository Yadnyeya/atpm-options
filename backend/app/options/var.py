"""VaR, expected shortfall and stress testing (01-architecture §7.5–§7.7).

Historical, delta-normal, delta-gamma and Monte-Carlo N-day VaR and ES for a book,
unhedged and delta-hedged, plus a limit check and an instant-stress table. No
FastAPI or Pydantic imports; all math lives here.
"""
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from scipy.stats import norm

from backend.app.options.book import value_book
from backend.app.options.vol import VOL_FLOOR

Method = Literal["historical", "parametric", "monte_carlo"]
HedgeMode = Literal["none", "delta"]


@dataclass(frozen=True)
class VarConfig:
    methods: list[str]
    levels: list[float]
    horizon_days: int
    window: int
    mc_draws: int
    seed: int
    vol_shocks: bool
    limit_pct: float
    limit_level: float
    capital: float
    mult: float
    steps: int
    q: float
    hedge_mode: HedgeMode


@dataclass
class VarRow:
    method: str
    level: float
    book: str
    var_usd: float
    es_usd: float
    var_pct: float
    es_pct: float


@dataclass
class VarOutput:
    as_of: date
    window_used: int
    rows: list[VarRow]
    hist_losses: dict[str, np.ndarray]
    limit: dict
    hedge_units: float
    explain: dict
    warnings: list[str]


def window_changes(frame: pd.DataFrame, dsigma: pd.Series, as_of: date, window: int, horizon: int
                   ) -> tuple[np.ndarray, np.ndarray, list[str], tuple[date, date]]:
    """Last `window` valid N-day overlapping returns and vol changes up to `as_of`, and the dates of the first and last daily return kept.

    Valid = rows where both log_return and dsigma exist and date <= as_of. Horizon N
    uses overlapping N-row sums. Raises ValueError when fewer than 2 remain.
    """
    df = pd.concat({"lr": frame["log_return"], "dsigma": dsigma}, axis=1)
    df = df[df.index <= pd.Timestamp(as_of)]
    df = df[df["lr"].notna() & df["dsigma"].notna()]
    avail = len(df)
    if avail < window:
        warnings = [f"VaR window has {avail} days, fewer than the {window} asked for"]
        kept = df
    else:
        warnings = []
        kept = df.tail(window)
    lr = kept["lr"].to_numpy(dtype=float)
    ds = kept["dsigma"].to_numpy(dtype=float)

    def windowed_sum(a: np.ndarray) -> np.ndarray:
        cs = np.concatenate(([0.0], np.cumsum(a)))
        return cs[horizon:] - cs[:-horizon]

    x = windowed_sum(lr)
    y = windowed_sum(ds)
    if len(x) < 2:
        raise ValueError("VaR window has fewer than 2 observations")
    return x, y, warnings, (kept.index[0].date(), kept.index[-1].date())


def _book_pnl(legs, S: float, sigma: float, r: float, x: np.ndarray, y: np.ndarray,
              cfg: VarConfig, on_date: date, base: float) -> np.ndarray:
    """Re-mark the book under each (S', σ') scenario; return unhedged book P&L vector.

    `base` is the current-state book value (decay 0), computed once and shared by every
    revaluation so the American tree is walked only once per scenario array, never again
    to derive the hedged book (hedged P&L = unhedged P&L + hedge_units*(S' - S))."""
    sp = S * np.exp(x)
    yp = y if cfg.vol_shocks else 0.0
    sigp = np.maximum(sigma + yp, VOL_FLOOR)
    reval = value_book(legs, sp, sigp, r, cfg.q, on_date, mult=cfg.mult, steps=cfg.steps,
                       decay_years=cfg.horizon_days / 252, greeks=False).value
    return reval - base


def full_reval_pnl(legs, S: float, sigma: float, r: float, x: np.ndarray, y: np.ndarray,
                   hedge_units: float, cfg: VarConfig, on_date: date) -> np.ndarray:
    """Re-mark the book under each (S', σ') scenario and return book + hedge P&L."""
    sp = S * np.exp(x)
    yp = y if cfg.vol_shocks else 0.0
    sigp = np.maximum(sigma + yp, VOL_FLOOR)
    base = value_book(legs, S, sigma, r, cfg.q, on_date, mult=cfg.mult, steps=cfg.steps,
                      decay_years=0.0, greeks=False).value[0]
    return _book_pnl(legs, S, sigma, r, x, y, cfg, on_date, base) + hedge_units * (sp - S)


def var_es(losses: np.ndarray, level: float) -> tuple[float, float]:
    """Value-at-risk quantile and conditional expected shortfall at `level`."""
    var = float(np.quantile(losses, level))
    tail = losses[losses >= var]
    es = float(tail.mean()) if len(tail) else var
    return var, es


def parametric(net: dict[str, float], S: float, x: np.ndarray, y: np.ndarray, level: float,
               horizon: int, vol_shocks: bool) -> dict[str, tuple[float, ...]]:
    """Delta-normal and delta-gamma parametric (VaR, ES) from net Greeks and shocks.

    Delta-normal uses delta and theta only (D111); delta-gamma adds gamma and, with `vol_shocks`, vega.
    Also "moments": the delta-normal (mean P&L μ_P, sd σ_P) behind the delta-normal row (VaR = z·σ_P − μ_P), and
    "terms": (Var(ΔS), Var(Δσ), Cov(ΔS, Δσ)) of the window (D109)."""
    dS = S * (np.exp(x) - 1.0)
    dσ = y
    μx = np.mean(dS)
    μy = np.mean(dσ)
    cov = np.cov(dS, dσ, ddof=1)
    σx2 = cov[0, 0]
    σxy = cov[0, 1]
    σy2 = cov[1, 1]
    a = net["delta_units"]
    b = net["vega"] if vol_shocks else 0.0
    c = 0.5 * net["gamma"]
    θ = net["theta"] * 365 * horizon / 252

    z = norm.ppf(level)
    sqrt_pdf = lambda v: (float(np.sqrt(v)), float(np.sqrt(v) * norm.pdf(z) / (1 - level)))

    m_dn = θ + a * μx                   # delta-normal is delta-only: no vega, Var(Δσ) or Cov term (D111)
    v_dn = a * a * σx2
    sqrt_dn, es_factor_dn = sqrt_pdf(v_dn)
    var_dn = float(z * sqrt_dn - m_dn)
    es_dn = float(es_factor_dn - m_dn)

    m_dg = θ + a * μx + b * μy + c * (σx2 + μx ** 2)
    v_dg = a * a * σx2 + b * b * σy2 + 2 * a * b * σxy + c * c * (2 * σx2 ** 2 + 4 * μx ** 2 * σx2) + 4 * a * c * μx * σx2 + 4 * b * c * μx * σxy
    sqrt_dg, es_factor_dg = sqrt_pdf(v_dg)
    var_dg = float(z * sqrt_dg - m_dg)
    es_dg = float(es_factor_dg - m_dg)

    return {"delta_normal": (var_dn, es_dn), "delta_gamma": (var_dg, es_dg),
            "moments": (float(m_dn), sqrt_dn), "terms": (float(σx2), float(σy2), float(σxy))}


def run_stress(legs, S: float, sigma: float, r: float, hedge_units: float, scenarios: list[dict],
               mult: float, q: float, steps: int, on_date: date, base: float | None = None) -> list[dict]:
    """Instant spot/vol shocks: unhedged and static-hedge P&L per scenario.

    `sigma` is the base vol; each option leg is priced at its own ratio x sigma, and a shock adds the vol points to that
    (ratio x sigma + points, floored), so a leg with a ratio moves by the same points as the base vol (D107)."""
    kw = dict(mult=mult, steps=steps)
    base = value_book(legs, S, sigma, r, q, on_date, decay_years=0.0, **kw).value[0] if base is None else base
    out: list[dict] = []
    for sc in scenarios:
        sp = S * (1 + sc["spot_pct"] / 100.0)
        shocked = [l if l.kind == "underlying" else
                   replace(l, spec=replace(l.spec, vol_ratio=max(sigma * l.spec.vol_ratio + sc["vol_pts"] / 100.0, VOL_FLOOR)))
                   for l in legs]
        # each leg now carries its absolute shocked vol as its ratio, so the base vol passed is 1
        reval = value_book(shocked, sp, 1.0, r, q, on_date, decay_years=sc["days"] / 365.0, **kw).value[0]
        pnl_u = reval - base
        out.append({"name": sc["name"], "spot_pct": sc["spot_pct"], "vol_pts": sc["vol_pts"],
                    "days": sc["days"], "spot_after": sp, "pnl_unhedged": pnl_u,
                    "pnl_hedged": pnl_u + hedge_units * (sp - S)})
    return out


def run_var(frame: pd.DataFrame, sigma: pd.Series, dsigma: pd.Series, legs, as_of: date, r: float,
            cfg: VarConfig, *, S: float | None = None,
            price_date: date | None = None) -> VarOutput:
    """Full VaR/ES run: rows, historical losses and the limit check (stress runs on the backtest, `run_stress`).

    `as_of` is the bar date (frame lookups, history window); `S` and `price_date` override the close and the
    valuation date for a live quote (D82)."""
    σ = float(sigma[pd.Timestamp(as_of)])
    S = float(frame.close[pd.Timestamp(as_of)]) if S is None else S
    bar_date, as_of = as_of, price_date or as_of

    net_greeks = value_book(legs, S, σ, r, cfg.q, as_of, mult=cfg.mult, steps=cfg.steps,
                            decay_years=0.0, greeks=True)
    net = net_greeks.net
    net_delta = float(net["delta_units"][0])
    net_gamma = float(net["gamma"][0])
    net_theta = float(net["theta"][0])
    net_vega = float(net["vega"][0])
    hedge_units = -net_delta if cfg.hedge_mode == "delta" else 0.0

    x, y, warnings, (win_first, win_last) = window_changes(frame, dsigma, bar_date, cfg.window, cfg.horizon_days)

    base = value_book(legs, S, σ, r, cfg.q, as_of, mult=cfg.mult, steps=cfg.steps,
                      decay_years=0.0, greeks=False).value[0]

    def losses_for(x: np.ndarray, y: np.ndarray, kind: str) -> None:
        """One revaluation over the scenario array feeds both unhedged and hedged losses."""
        pnl = _book_pnl(legs, S, σ, r, x, y, cfg, as_of, base)
        sp = S * np.exp(x)
        hist_losses[f"{kind}_unhedged"] = -pnl
        hist_losses[f"{kind}_hedged"] = -pnl - hedge_units * (sp - S)

    hist_losses: dict[str, np.ndarray] = {}
    if "historical" in cfg.methods:
        losses_for(x, y, "historical")

    if "monte_carlo" in cfg.methods:
        mean_xy = [float(np.mean(x)), float(np.mean(y))]
        covmat = np.cov(x, y, ddof=1)
        rng = np.random.default_rng(cfg.seed)
        draws = rng.multivariate_normal(mean_xy, covmat, size=cfg.mc_draws)
        xd, yd = draws[:, 0], draws[:, 1]
        losses_for(xd, yd, "monte_carlo")

    rows: list[VarRow] = []
    for method in cfg.methods:
        if method == "parametric":
            for sm in ("delta_normal", "delta_gamma"):
                for level in cfg.levels:
                    for book, units in (("unhedged", 0.0), ("hedged", hedge_units)):
                        pnet = {"delta_units": net_delta + units, "gamma": net_gamma,
                                "theta": net_theta, "vega": net_vega}
                        var, es = parametric(pnet, S, x, y, level, cfg.horizon_days, cfg.vol_shocks)[sm]
                        rows.append(VarRow(sm, level, book, var, es, var / cfg.capital * 100, es / cfg.capital * 100))
        elif method in ("historical", "monte_carlo"):
            for level in cfg.levels:
                for book in ("unhedged", "hedged"):
                    var, es = var_es(hist_losses[f"{method}_{book}"], level)
                    rows.append(VarRow(method, level, book, var, es, var / cfg.capital * 100, es / cfg.capital * 100))

    lim_unh = hist_losses.get("historical_unhedged")
    if lim_unh is None:
        lim_unh = -full_reval_pnl(legs, S, σ, r, x, y, 0.0, cfg, as_of)
    lim_var, _ = var_es(lim_unh, cfg.limit_level)
    var_pct = lim_var / cfg.capital * 100
    breach = var_pct > cfg.limit_pct
    lvl = round(cfg.limit_level * 100)
    text = (f"VaR{lvl} {var_pct:.1f}% of capital > {cfg.limit_pct:.1f}% limit"
            if breach else f"VaR{lvl} {var_pct:.1f}% of capital, within {cfg.limit_pct:.1f}% limit")
    limit = {"var_usd": lim_var, "var_pct": var_pct, "limit_pct": cfg.limit_pct,
             "level": cfg.limit_level, "breach": breach, "text": text}

    books = {}
    for book, units in (("unhedged", 0.0), ("hedged", hedge_units)):
        pnet = {"delta_units": net_delta + units, "gamma": net_gamma, "theta": net_theta, "vega": net_vega}
        p = parametric(pnet, S, x, y, cfg.levels[0], cfg.horizon_days, cfg.vol_shocks)
        books[book] = {"delta_units": pnet["delta_units"], "mu_pnl": p["moments"][0], "sd_pnl": p["moments"][1]}
    var_dS, var_dsigma, cov = p["terms"]
    tail_days = {book: {str(lv): int((hist_losses[f"historical_{book}"] >= var_es(hist_losses[f"historical_{book}"], lv)[0]).sum())
                        for lv in cfg.levels} for book in ("unhedged", "hedged")} if "historical" in cfg.methods else {}
    explain = {"spot": S, "sigma": σ, "capital": cfg.capital, "horizon_days": cfg.horizon_days, "window_used": len(x),
               "window_first": win_first, "window_last": win_last, "net_delta_units": net_delta, "net_gamma": net_gamma,
               "net_vega": net_vega, "net_vega_1pt": net_vega / 100, "net_theta": net_theta, "hedge_units": hedge_units, "var_dS": var_dS,
               "var_dsigma": var_dsigma, "cov_dS_dsigma": cov, "z": {str(lv): float(norm.ppf(lv)) for lv in cfg.levels},
               "pdf_z": {str(lv): float(norm.pdf(norm.ppf(lv))) for lv in cfg.levels}, "tail_days": tail_days, "books": books}
    return VarOutput(as_of=as_of, window_used=len(x), rows=rows, hist_losses=hist_losses,
                     limit=limit, hedge_units=hedge_units, explain=explain, warnings=warnings)
