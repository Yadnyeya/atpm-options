"""Polygon (Massive) client: daily bars, dividend yield, parquet cache.

No FastAPI/Pydantic imports. Tests inject an httpx.Client with MockTransport, so
this module never touches the network under test.
"""
import hashlib
import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import pandas as pd
from dotenv import load_dotenv

from src.config import ROOT

BASE_URL = os.getenv("POLYGON_BASE_URL", "https://api.massive.com")
CACHE_DIR = ROOT / "data" / "polygon"
HISTORY_START = date(2015, 1, 1)


def api_key() -> str:
    """Return the trimmed POLYGON_API_KEY or raise if unset."""
    load_dotenv(ROOT / ".env")
    key = os.environ.get("POLYGON_API_KEY", "").strip()
    if not key:
        raise RuntimeError("POLYGON_API_KEY is not set in Project New/.env")
    return key


def cache_path(ticker: str, cache_dir: Path | None = None) -> Path:
    """Parquet path for a ticker, ':' replaced by '_' in the filename."""
    folder = cache_dir or CACHE_DIR
    return folder / f"{ticker.replace(':', '_')}_day.parquet"


def _get_json(client: httpx.Client, url: str, params, ticker: str):
    """GET url with auth; retry 429 up to 3 times and a transport error once, raise on other non-200."""
    key = api_key()
    headers = {"Authorization": f"Bearer {key}"}
    retries = 0
    dropped = False
    while True:
        try:
            resp = client.request("GET", url, params=params, headers=headers)
        except httpx.HTTPError:
            if dropped:
                raise RuntimeError(f"Polygon did not answer for {ticker}")
            dropped = True
            time.sleep(1)
            continue
        status = resp.status_code
        if status == 429:
            if retries >= 3:
                raise RuntimeError(f"Polygon rate limit for {ticker}")
            retries += 1
            time.sleep(float(resp.headers.get("Retry-After", 12)))
            continue
        if status == 200:
            return resp.json()
        if status in (401, 403):
            raise RuntimeError(f"Your Polygon plan does not cover {ticker} ({status})")
        raise RuntimeError(f"Polygon error {status} for {ticker}")


def fetch_daily(
    ticker: str, start: date, end: date, *, client: httpx.Client | None = None
) -> pd.DataFrame:
    """Daily adjusted bars for ticker in [start, end], indexed by NY date."""
    own = client is None
    client = client or httpx.Client(base_url=BASE_URL, timeout=20)
    try:
        url = f"/v2/aggs/ticker/{ticker}/range/1/day/{start}/{end}"
        params = {"adjusted": "true", "sort": "asc", "limit": 50000}
        pages = []
        nxt = url
        while nxt is not None:
            body = _get_json(client, nxt, params, ticker)
            pages.extend(body.get("results", []))
            nxt = body.get("next_url")
            params = None
        times = pd.to_datetime([p["t"] for p in pages], unit="ms", utc=True)
        ny = times.tz_convert("America/New_York").tz_localize(None).normalize()
        df = pd.DataFrame(
            {
                "open": [p["o"] for p in pages],
                "high": [p["h"] for p in pages],
                "low": [p["l"] for p in pages],
                "close": [p["c"] for p in pages],
                "volume": [p.get("v") for p in pages],
            },
            index=ny,
        )
        df.index.name = "date"
        return df.drop_duplicates(keep="last").sort_index()
    finally:
        if own:
            client.close()


def load_or_fetch(
    ticker: str,
    refresh: bool = False,
    *,
    client: httpx.Client | None = None,
    cache_dir: Path | None = None,
    today: date | None = None,
) -> pd.DataFrame:
    """Return cached bars, else fetch HISTORY_START..today and cache."""
    path = cache_path(ticker, cache_dir)
    if not refresh and path.exists():
        return pd.read_parquet(path)
    fetch_client = client or httpx.Client(base_url=BASE_URL, timeout=20)
    try:
        df = fetch_daily(ticker, HISTORY_START, today or date.today(), client=fetch_client)
    finally:
        if client is None:
            fetch_client.close()
    if df.empty:
        raise RuntimeError(f"No daily bars for {ticker}")
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)
    return df


def fetch_dividend_yield(
    ticker: str, as_of: date, close: float, *, client: httpx.Client | None = None
) -> float | None:
    """Trailing-365-day sum of cash dividends over the share price."""
    if ticker.startswith("I:"):
        return None
    fetch_client = client or httpx.Client(base_url=BASE_URL, timeout=20)
    try:
        amounts: list[float] = []
        ex_dates: list[date] = []
        url = "/stocks/v1/dividends"
        params = {"ticker": ticker, "limit": 1000}
        nxt = url
        while nxt is not None:
            body = _get_json(fetch_client, nxt, params, ticker)
            for d in body.get("results", []):
                amounts.append(float(d["cash_amount"]))
                ex_dates.append(date.fromisoformat(d["ex_dividend_date"]))
            nxt = body.get("next_url")
            params = None
    finally:
        if client is None:
            fetch_client.close()
    window_start = as_of - timedelta(days=365)
    total = sum(a for a, d in zip(amounts, ex_dates) if window_start < d <= as_of)
    if not total:
        return None
    return total / close


def _chain_pages(client: httpx.Client, url: str, params, sym: str, pages: int = 4) -> list[dict]:
    """Contracts of up to `pages` snapshot pages, following next_url."""
    out: list[dict] = []
    for _ in range(pages):
        body = _get_json(client, url, params, sym)
        out += body.get("results", [])
        url, params = body.get("next_url"), None
        if not url:
            break
    return out


def _chain_cached(sym: str, key: dict, fetch, client, cache_dir, refresh, today) -> list[dict]:
    """fetch(client) once per (symbol, key, NY day); same-day repeats read the JSON file, never the key."""
    day = today or pd.Timestamp.now(tz="America/New_York").date()
    digest = hashlib.sha1(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()[:16]
    path = (cache_dir or CACHE_DIR) / "chain" / f"{sym}_{day}_{digest}.json"
    if not refresh and path.exists():
        return json.loads(path.read_text())
    own = client is None
    client = client or httpx.Client(base_url=BASE_URL, timeout=20)
    try:
        out = fetch(client)
    finally:
        if own:
            client.close()
    if out:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out))
    return out


def fetch_chain_strip(
    symbol: str, spot: float, start: date, end: date, *,
    client: httpx.Client | None = None, cache_dir: Path | None = None,
    refresh: bool = False, today: date | None = None,
) -> list[dict]:
    """Option snapshots within +/-1% of spot (+/-3% if none) expiring in [start, end]."""
    def params(w: float) -> dict:
        return {"strike_price.gte": round(spot * (1 - w), 2), "strike_price.lte": round(spot * (1 + w), 2),
                "expiration_date.gte": str(start), "expiration_date.lte": str(end),
                "sort": "expiration_date", "order": "asc", "limit": 250}

    def fetch(c: httpx.Client) -> list[dict]:
        for w in (0.01, 0.03):
            out = _chain_pages(c, f"/v3/snapshot/options/{symbol}", params(w), symbol)
            if out:
                return out
        return []

    return _chain_cached(symbol, params(0.01), fetch, client, cache_dir, refresh, today)


def fetch_chain_expiry(
    symbol: str, expiry: date, lo: float, hi: float, *,
    client: httpx.Client | None = None, cache_dir: Path | None = None,
    refresh: bool = False, today: date | None = None,
) -> list[dict]:
    """Option snapshots of one expiry with strikes in [lo, hi]."""
    params = {"expiration_date": str(expiry), "strike_price.gte": round(lo, 2),
              "strike_price.lte": round(hi, 2), "limit": 250}
    return _chain_cached(symbol, params, lambda c: _chain_pages(c, f"/v3/snapshot/options/{symbol}", params, symbol),
                         client, cache_dir, refresh, today)
