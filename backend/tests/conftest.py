"""Shared test helpers: synthetic MarketFrames on business days."""
from datetime import date

import numpy as np
import pandas as pd
import pytest


def make_gbm_frame(n: int, sigma: float = 0.2, r: float = 0.03, seed: int = 0, q: float = 0.0,
                   s0: float = 100.0, start: str = "2021-01-04", vxn: float | None = None) -> pd.DataFrame:
    """MarketFrame with n business days of GBM closes, constant vxn (default = sigma) and rate r."""
    dates = pd.bdate_range(start, periods=n, name="date")
    rng = np.random.default_rng(seed)
    dt = 1 / 252
    shocks = rng.standard_normal(n - 1) * sigma * np.sqrt(dt) + (r - q - 0.5 * sigma**2) * dt
    lr = np.concatenate([[np.nan], shocks])
    close = s0 * np.exp(np.nancumsum(np.nan_to_num(lr)))
    return pd.DataFrame(
        {"close": close, "log_return": lr, "vxn": sigma if vxn is None else vxn, "rate": r},
        index=dates,
    )


def flat_frame(n: int, s: float = 100.0, r: float = 0.05, vxn: float = 0.2, start: str = "2021-01-04") -> pd.DataFrame:
    """MarketFrame whose close never moves (log_return 0 after the first row)."""
    dates = pd.bdate_range(start, periods=n, name="date")
    lr = np.zeros(n)
    lr[0] = np.nan
    return pd.DataFrame({"close": s, "log_return": lr, "vxn": vxn, "rate": r}, index=dates)


def pin_today(monkeypatch, day: date, *modules) -> None:
    """Make ``date.today()`` return `day` inside each app module, so fixed fixture expiries never go stale."""
    class PinnedDate(date):
        @classmethod
        def today(cls):
            return day

    for m in modules:
        monkeypatch.setattr(m, "date", PinnedDate)


@pytest.fixture(autouse=True)
def _yahoo_off(monkeypatch):
    """No test reaches Yahoo: ``yahoo._ticker`` raises unless a test replaces it (skipped while yahoo.py is missing)."""
    try:
        from backend.app.options import yahoo
    except ImportError:
        return

    def off(symbol):
        raise RuntimeError("Yahoo is off in tests")

    yahoo.reset()
    monkeypatch.setattr(yahoo, "_ticker", off)


@pytest.fixture(autouse=True)
def _ndx_off(monkeypatch):
    """No test reaches Polygon for the USATECH splice: ``market._ndx_bars`` raises unless a test replaces it."""
    from backend.app.options import market

    def off():
        raise RuntimeError("NDX bars are off in tests")

    monkeypatch.setattr(market, "_ndx_bars", off, raising=False)


@pytest.fixture(autouse=True)
def _reload_memory_clear():
    """Every test starts with no stale-bar reload remembered (``chain._reloaded``, D82)."""
    from backend.app.options import chain
    chain._reloaded.clear()
