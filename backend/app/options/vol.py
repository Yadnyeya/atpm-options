"""Volatility sources and daily vol-change series for the VaR engine."""
from typing import Literal

import numpy as np
import pandas as pd

VolSource = Literal["vxn", "realized", "ewma", "manual", "implied"]
TRADING_DAYS = 252
VOL_FLOOR = 0.01


def _raw(frame: pd.DataFrame, source: str, *, realized_window: int, ewma_lambda: float) -> pd.Series:
    """Raw σ series per source before shift/floor, excluding the manual source."""
    if source not in ("vxn", "realized", "ewma", "manual", "implied"):
        raise ValueError(f"Unknown vol source: {source}")
    if realized_window < 2:
        raise ValueError("realized_window must be at least 2")
    if not 0 < ewma_lambda < 1:
        raise ValueError("ewma_lambda must be between 0 and 1")

    r = frame.log_return
    if source == "vxn":
        return frame.vxn.rename("sigma")
    if source in ("manual", "implied"):
        return pd.Series(frame.vxn.to_numpy(), index=frame.index, name="sigma")
    if source == "realized":
        return (r.rolling(realized_window, min_periods=realized_window).std(ddof=1)
                * np.sqrt(TRADING_DAYS)).rename("sigma")
    # ewma
    v = np.full(len(frame), np.nan)
    v[realized_window] = np.var(r.to_numpy()[1:realized_window + 1], ddof=1)
    for t in range(realized_window + 1, len(frame)):
        v[t] = ewma_lambda * v[t - 1] + (1 - ewma_lambda) * r.to_numpy()[t] ** 2
    return pd.Series(np.sqrt(TRADING_DAYS * v), index=frame.index, name="sigma")


def vol_series(frame: pd.DataFrame, source: str, *, realized_window: int, ewma_lambda: float,
               manual: float, shift_pts: float, implied: float | None = None) -> pd.Series:
    """σ per day for a vol source: raw + shift_pts/100, floored at VOL_FLOOR (NaN rows stay NaN)."""
    raw: pd.Series
    if source == "implied" and implied is None:
        raise ValueError("No implied vol from the option chain; pick another vol source")
    if source in ("manual", "implied"):
        raw = pd.Series(manual if source == "manual" else implied, index=frame.index, name="sigma")
    else:
        raw = _raw(frame, source, realized_window=realized_window, ewma_lambda=ewma_lambda)
    shifted = raw + shift_pts / 100.0
    return shifted.clip(lower=VOL_FLOOR)


def vol_change_series(frame: pd.DataFrame, source: str, *, realized_window: int,
                      ewma_lambda: float) -> pd.Series:
    """Daily Δσ = raw σ diff (no shift, no floor); manual and implied reuse the vxn raw series."""
    raw = _raw(frame, source, realized_window=realized_window, ewma_lambda=ewma_lambda)
    return raw.diff().rename("dsigma")
