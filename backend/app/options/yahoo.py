"""Yahoo Finance option quotes, about 15 minutes delayed, for /chain (task T51, D67-D69).

The only module that imports yfinance; every library object comes from ``_ticker``. No FastAPI here.
"""
import time
from datetime import date, datetime, timezone
from typing import Callable

import pandas as pd

_STATE = {"REGULAR": "open", "PRE": "pre", "PREPRE": "pre", "POST": "post", "POSTPOST": "post"}
_BREAKER_S = 60.0

_cache: dict[tuple, tuple[float, object]] = {}
_failed: dict[str, tuple[float, str]] = {}


def _ticker(sym: str):
    """The yfinance Ticker for a Yahoo symbol (tests replace this)."""
    import yfinance as yf
    return yf.Ticker(sym)


def symbol(ticker: str) -> str:
    """Yahoo symbol: I:NDX -> ^NDX, BRK.B -> BRK-B, upper-cased."""
    t = ticker.strip().upper()
    return "^" + t[2:] if t.startswith("I:") else t.replace(".", "-")


def reset() -> None:
    """Clear the cache and the circuit breaker (tests)."""
    _cache.clear()
    _failed.clear()


def _num(v) -> float | None:
    """A float, or None for a missing value or NaN."""
    return None if v is None or pd.isna(v) else float(v)


def _pos(v) -> float | None:
    """A price above 0, else None (no quote)."""
    v = _num(v)
    return v if v is not None and v > 0 else None


def _utc(v) -> datetime | None:
    """A timestamp as an aware UTC datetime; naive values are taken as UTC."""
    if v is None or pd.isna(v):
        return None
    t = pd.Timestamp(v)
    return (t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")).to_pydatetime()


def _quote(und: dict) -> dict:
    """The underlying's quote from Yahoo's market fields."""
    t = _num(und.get("regularMarketTime"))
    return {"name": und.get("shortName") or und.get("longName"), "price": _num(und.get("regularMarketPrice")),
            "change": _num(und.get("regularMarketChange")), "change_pct": _num(und.get("regularMarketChangePercent")),
            "time": datetime.fromtimestamp(t, timezone.utc) if t is not None else None,
            "market_state": _STATE.get(und.get("marketState"), "closed")}


def _contracts(df: pd.DataFrame, right: str) -> list[dict]:
    """Cleaned contract dicts for one side (NaN and Yahoo's zero fillers become None)."""
    out = []
    for r in df.to_dict("records"):
        last, iv = _pos(r.get("lastPrice")), _num(r.get("impliedVolatility"))
        out.append({"right": right, "strike": float(r["strike"]), "contract": r.get("contractSymbol"), "last": last,
                    "bid": _pos(r.get("bid")), "ask": _pos(r.get("ask")),
                    "change": _num(r.get("change")) if last is not None else None,
                    "change_pct": _num(r.get("percentChange")) if last is not None else None,
                    "volume": _num(r.get("volume")), "open_interest": _num(r.get("openInterest")),
                    "iv": iv if iv is not None and iv >= 0.001 else None, "last_trade": _utc(r.get("lastTradeDate"))})
    return out


def _lib(ticker: str, read: Callable):
    """Run a library read on the Yahoo Ticker; any failure becomes the one 'did not answer' error."""
    try:
        return read(_ticker(symbol(ticker)))
    except Exception as e:
        raise RuntimeError(f"Yahoo did not answer for {ticker}") from e


def _cached(ticker: str, key: str | date, load: Callable[[], object], ttl: Callable[[object], float],
            refresh: bool, now: float | None, trip: bool = True):
    """Cache per (symbol, key) and a 60 s breaker per symbol; a `trip=False` failure is raised but not remembered."""
    now = time.monotonic() if now is None else now
    sym = symbol(ticker)
    if sym in _failed and now - _failed[sym][0] < _BREAKER_S:
        raise RuntimeError(_failed[sym][1])
    hit = _cache.get((sym, key))
    if hit and not refresh and now - hit[0] < ttl(hit[1]):
        return hit[1]
    try:
        value = load()
    except RuntimeError as e:
        if trip:
            _failed[sym] = (now, str(e))
        raise
    _failed.pop(sym, None)
    _cache[(sym, key)] = (now, value)
    return value


def fetch_expiries(ticker: str, *, refresh: bool = False, now: float | None = None, trip: bool = True) -> list[date]:
    """The listed expiries, ascending; none listed is a RuntimeError."""
    def load() -> list[date]:
        raw = _lib(ticker, lambda t: t.options)
        if not raw:
            raise RuntimeError(f"Yahoo has no listed options for {ticker}")
        return sorted(date.fromisoformat(d) for d in raw)

    return _cached(ticker, "expiries", load, lambda v: 300, refresh, now, trip)


def fetch_chain(ticker: str, expiry: date, *, refresh: bool = False, now: float | None = None,
                trip: bool = True) -> dict:
    """{"quote", "contracts" (calls then puts), "fetched_at"} for one expiry, cleaned (contract §10.1)."""
    def read(t) -> tuple[dict, list[dict]]:
        oc = t.option_chain(expiry.isoformat())
        return _quote(oc.underlying or {}), _contracts(oc.calls, "call") + _contracts(oc.puts, "put")

    def load() -> dict:
        quote, contracts = _lib(ticker, read)
        if quote["price"] is None or quote["price"] <= 0:
            raise RuntimeError(f"Yahoo has no price for {ticker}")
        return {"quote": quote, "contracts": contracts, "fetched_at": datetime.now(timezone.utc)}

    return _cached(ticker, expiry, load, lambda v: 10 if v["quote"]["market_state"] == "open" else 300, refresh, now,
                   trip)


def quote(ticker: str) -> dict | None:
    """The underlying's quote from the cached nearest-expiry chain (no new call inside the cache window), or None."""
    try:
        today = date.today()
        dates = fetch_expiries(ticker)
        return fetch_chain(ticker, next((e for e in dates if e >= today), dates[0]), trip=False)["quote"]
    except RuntimeError:
        return None


def atm_iv(ticker: str, *, today: date | None = None) -> float | None:
    """At-the-money implied vol of the expiry nearest 30 days out (at least 7), or None (contract §11.3)."""
    today = today or date.today()
    try:
        days = {e: (e - today).days for e in fetch_expiries(ticker)}
        days = {e: d for e, d in days.items() if d >= 7}
        if not days:
            return None
        expiry = min(days, key=lambda e: (abs(days[e] - 30), e))
        chain = fetch_chain(ticker, expiry, trip=False)
        spot = chain["quote"]["price"]
        rows = chain["contracts"]
        strike = min({r["strike"] for r in rows}, key=lambda k: (abs(k - spot), k))
        ivs = [r["iv"] for r in rows if r["strike"] == strike and r.get("iv") is not None]
        if not ivs:
            return None
        iv = sum(ivs) / len(ivs)
    except Exception:
        return None
    return iv if 0.01 <= iv <= 3.0 else None
