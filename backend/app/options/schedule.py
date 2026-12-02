"""Hedge rebalance logic (brief p3 §3.1): which replay days rebalance, the delta
band test, and how much to trade.

rebalance_calendar marks rebalance days out of a replay's trading dates
(d_0 … d_m, ascending); band_breached flags a delta band breach; hedge_trade
picks the units to buy (+) or sell (-); should_rebalance ORs the calendar and
band triggers.
"""
from typing import Literal

import numpy as np
import pandas as pd

Unit = Literal["rolls", "days", "weeks", "months", "years"]
Trigger = Literal["schedule", "band", "either"]
Target = Literal["zero", "band_edge"]

_BASE_WEEK = np.datetime64("1970-01-05")  # a Monday


def _first_of_period(key: np.ndarray) -> np.ndarray:
    """Where each date is the first of its period within `dates`; index 0 True."""
    is_first = np.ones(len(key), dtype=bool)
    is_first[1:] = key[1:] != key[:-1]
    return is_first


def rebalance_calendar(dates: pd.DatetimeIndex, every_n: int, unit: Unit) -> np.ndarray:
    """Bool array, length len(dates), of rebalance days.

    Index 0 is always True; "rolls" marks day 0 only (the replay adds the roll days). For weeks/months/years a day qualifies when it is
    the first date of its week/month/year within `dates` AND the period index
    advances by a multiple of `every_n` from the first day.
    """
    if every_n < 1:
        raise ValueError("every_n must be at least 1")
    if unit not in ("rolls", "days", "weeks", "months", "years"):
        raise ValueError(f"Unknown unit: {unit}")

    dates = pd.DatetimeIndex(dates)
    if len(dates) == 0:
        return np.zeros(0, dtype=bool)

    if unit == "rolls":
        return np.arange(len(dates)) == 0
    if unit == "days":
        return (np.arange(len(dates)) % every_n == 0)

    as_day = dates.to_numpy(dtype="datetime64[D]").astype(np.int64)
    if unit == "weeks":
        key = (as_day - _BASE_WEEK.astype("datetime64[D]").astype(np.int64)) // 7
    elif unit == "months":
        key = 12 * dates.year.to_numpy() + dates.month.to_numpy()
    else:  # years
        key = dates.year.to_numpy()

    is_first = _first_of_period(key)
    advance = (key - key[0]) % every_n
    return is_first & (advance == 0)


def band_breached(net_delta_units: float, band_units: float) -> bool:
    """True when |net delta| is strictly above the band width."""
    return abs(net_delta_units) > band_units


def hedge_trade(net_delta_units: float, target: Target, band_units: float) -> float:
    """Units of underlying to buy (+) or sell (-) to move net delta to `target`.

    zero: cancel the whole net delta. band_edge: bring net to the near band edge,
    returning 0 when already inside the band.
    """
    if target == "zero":
        return -net_delta_units
    if abs(net_delta_units) <= band_units:
        return 0.0
    sign = 1.0 if net_delta_units > 0 else -1.0
    return sign * band_units - net_delta_units


def should_rebalance(
    i: int,
    on_calendar: bool,
    net_delta_units: float,
    trigger: Trigger,
    band_units: float,
) -> bool:
    """Whether to rebalance at replay step i given the calendar and band states.

    Index 0 always rebalances. Otherwise the trigger picks between the calendar,
    the band, or either.
    """
    if i == 0:
        return True
    if trigger == "schedule":
        return on_calendar
    if trigger == "band":
        return band_breached(net_delta_units, band_units)
    if trigger == "either":
        return on_calendar or band_breached(net_delta_units, band_units)
    raise ValueError(f"Unknown trigger: {trigger}")
