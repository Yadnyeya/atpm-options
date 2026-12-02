"""Market frame loader, underlying kind, default stress scenarios."""

from functools import lru_cache

import numpy as np
import pandas as pd
from typing import Literal

from backend.app.options import polygon
from src import fred
from src.config import PROCESSED, load_config

CLASS_TICKER = "USATECH"
CLASS_NAME = "US Tech 100"
MARKET_SYMBOL: dict[str, str] = {CLASS_TICKER: "I:NDX"}

UnderlyingKind = Literal["index", "stock"]


@lru_cache(maxsize=None)
def _cached_frame(source: str, ticker: str) -> dict:
    """Build one market frame per (source, ticker) per process; dict of columns.

    A single module cache so `clear_cache` wipes every source at once. Callers
    build a fresh `pd.DataFrame` from the dict, so the cache never shares memory
    with the returned frame (T02 rule 1).
    """
    if source == "class":
        if ticker != CLASS_TICKER:
            raise ValueError("The class file holds USATECH only")
        return _build_class_frame()
    if source == "polygon":
        if not ticker:
            raise ValueError("Ticker is required for the Polygon source")
        return _build_polygon_frame(ticker)
    raise ValueError(f"Unknown data source: {source}")


def _ndx_bars() -> pd.DataFrame:
    """Polygon I:NDX daily bars: the only place the class frame reaches Polygon."""
    return polygon.load_or_fetch(MARKET_SYMBOL[CLASS_TICKER])


def _build_class_frame() -> dict:
    """Class rows, then every I:NDX bar after the last class date; class rows only if Polygon fails."""
    base = _read_class_frame()
    out = {"close": base["close"], "log_return": base["log_return"],
           "vxn": base["vxn_decimal"], "rate": base["rate"]}
    try:
        close = _ndx_bars().close
        close = close[close.index > base.index[-1]].sort_index()
        close = close[~close.index.duplicated()]
        if close.empty:
            return out
        log_return = np.log(pd.concat([base["close"].iloc[[-1]], close])).diff().iloc[1:]
        stale = load_config()["data"]["fred_max_stale_days"]
        new = {"close": close, "log_return": log_return, "vxn": _fred("VXNCLS", close.index, stale),
               "rate": _fred("DGS3MO", close.index, stale)}
        return {k: pd.concat([out[k], v]) for k, v in new.items()}
    except Exception:
        return out  # NDX bars unavailable: the class rows only (as before P14)


def _read_class_frame() -> pd.DataFrame:
    """Read the class parquet into a `date`-indexed frame."""
    frame = pd.read_parquet(PROCESSED / "daily.parquet").sort_index()
    frame.index.name = "date"
    return frame


def _fred(name: str, index: pd.DatetimeIndex, stale: int) -> pd.Series:
    """Load FRED series /100, refresh once if older than the bars, reindex ffill.

    `method="ffill"` with `tolerance` keeps days past the staleness limit as NaN
    instead of guessing.
    """
    series = fred.load(name).dropna() / 100
    if index[-1] > series.index[-1]:
        try:
            fred.download(name)
            series = fred.load(name).dropna() / 100
        except Exception:
            pass  # stale download failed: keep what we loaded (no error)
    return series.reindex(index, method="ffill", tolerance=pd.Timedelta(days=stale))


def _build_polygon_frame(ticker: str) -> dict:
    """Build the Polygon frame: close, log_return from bars; vxn, rate from FRED."""
    bars = polygon.load_or_fetch(ticker)
    index = bars.index
    close = bars.close
    log_return = np.log(close).diff()
    stale = load_config()["data"]["fred_max_stale_days"]
    return {
        "close": close,
        "log_return": log_return,
        "vxn": _fred("VXNCLS", index, stale),
        "rate": _fred("DGS3MO", index, stale),
    }


def market_symbol(source: str, ticker: str) -> str:
    """Symbol Yahoo and Polygon know: the class ticker maps to I:NDX, any other is upper-cased."""
    return MARKET_SYMBOL[ticker] if source == "class" else ticker.strip().upper()


def load_market(source: Literal["class", "polygon"], ticker: str) -> pd.DataFrame:
    """Return the market frame with columns close, log_return, vxn, rate."""
    if source == "polygon":
        ticker = ticker.strip().upper()
    base = _cached_frame(source, ticker)
    return pd.DataFrame({
        "close": base["close"],
        "log_return": base["log_return"],
        "vxn": base["vxn"],
        "rate": base["rate"],
    })


def underlying_kind(source: str, ticker: str) -> UnderlyingKind:
    """Class holds the index ticker; Polygon I: tickers are indices, else stocks."""
    if source == "class":
        return "index"
    return "index" if ticker.startswith("I:") else "stock"


def vxn_applies(source: str, ticker: str) -> bool:
    """True when VXN is the ticker's own vol: the class set, QQQ and I:NDX."""
    return source == "class" or (source == "polygon" and ticker in {"QQQ", "I:NDX"})


def _crash_series(name: str, need: pd.Timestamp) -> pd.Series | None:
    """A FRED series (points) from the cache, downloaded once if there is no file or it ends before `need`; None if unavailable."""
    try:
        series = fred.load(name).dropna()
    except (IndexError, FileNotFoundError):
        series = None
    if series is None or series.index[-1] < need:
        try:
            fred.download(name)
            series = fred.load(name).dropna()
        except Exception:
            pass  # no network: keep what is cached (or None)
    return series


def _last_on_or_before(series: pd.Series, day: str) -> float | None:
    """The last value on or before `day`; None before the series starts."""
    s = series.loc[:day]
    return float(s.iloc[-1]) if len(s) else None


def _crash_rows() -> list[dict] | None:
    """The crash windows measured from FRED: NDX spot move, VXN (VIX before VXN starts) vol move, days 1. None if a series is missing."""
    crashes = load_config()["stress"]["crashes"]
    need = pd.Timestamp(max(c["end"] for c in crashes))
    ndx, vxn, vix = (_crash_series(n, need) for n in ("NASDAQ100", "VXNCLS", "VIXCLS"))
    if ndx is None or vxn is None or vix is None:
        return None
    out: list[dict] = []
    for c in crashes:
        use_vix = pd.Timestamp(c["start"]) < vxn.index[0]
        vol = vix if use_vix else vxn
        n0, n1, v0, v1 = (_last_on_or_before(s, d) for s, d in ((ndx, c["start"]), (ndx, c["end"]), (vol, c["start"]), (vol, c["end"])))
        if None in (n0, n1, v0, v1):
            continue
        out.append({"name": c["name"] + (" (VIX)" if use_vix else ""), "spot_pct": round(100 * (n1 / n0 - 1), 1),
                    "vol_pts": round(v1 - v0, 1), "days": 1})
    return out


def stress_defaults(frame: pd.DataFrame, warnings: list[str] | None = None) -> list[dict]:
    """Default stress scenarios: the crashes since 2000 from FRED (D106), then Custom.

    Without the FRED history it falls back to the 2022 bear and Apr 2025 windows this frame covers and adds a warning."""
    out = _crash_rows()
    if out is None:
        if warnings is not None:
            warnings.append("Crash history unavailable; showing only windows in this ticker's data")
        out = []
        for name, start, end in (("2022 bear", "2022-01-03", "2022-12-28"), ("Apr 2025 sell-off", "2025-04-02", "2025-04-08")):
            if start in frame.index and end in frame.index:
                s, e = frame.index.get_loc(start), frame.index.get_loc(end)
                out.append({"name": name, "spot_pct": float((frame.close.iloc[e] / frame.close.iloc[s] - 1) * 100),
                            "vol_pts": float((frame.vxn.iloc[e] - frame.vxn.iloc[s]) * 100), "days": 1})
    out.append({"name": "Custom", "spot_pct": -10.0, "vol_pts": 15.0, "days": 1})
    return out


def clear_cache(source: str | None = None, ticker: str | None = None) -> None:
    """Drop cached market frames; both None clears all. `/polygon/fetch` uses it."""
    _cached_frame.cache_clear()
