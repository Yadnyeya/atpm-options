"""Ticker catalogue for /tickers: built from Polygon into one JSON file, searched from memory (D61, D62).

The key is read only by polygon._get_json; it is never written to the file.
"""
import json
import re
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

from backend.app.options import polygon
from backend.app.options.schemas import TickerHit, TickerSearchResult

KEEP_TYPES = {"CS", "ADRC", "ETF", "ETN", "ETV", "ETS", "OS"}
ETF_TYPES = {"ETF", "ETN", "ETV", "ETS"}
MAX_AGE_DAYS = 30
COOLDOWN_S = 300
BUILDING_NOTE = "Building the ticker list (about 4 minutes, first time only). Type a symbol and press Enter to load it now."

_state: dict = {"running": False, "error": None, "failed_at": None}
_lock = threading.Lock()
_loaded: dict[Path, tuple[int, date, list]] = {}   # file -> (mtime_ns, built, prepared rows)


def build_catalogue(
    *, client: httpx.Client | None = None, cache_dir: Path | None = None,
    today: date | None = None, pause: float = 13.0,
) -> Path:
    """Fetch the latest session and the ticker names from Polygon and write tickers.json."""
    polygon.api_key()
    today = today or date.today()
    own = client is None
    client = client or httpx.Client(base_url=polygon.BASE_URL, timeout=20)
    sent = 0

    def get(url: str, params) -> dict:
        nonlocal sent
        if sent:
            time.sleep(pause)
        sent += 1
        return polygon._get_json(client, url, params, "tickers")

    try:
        error = None
        for back in range(7):
            day = today - timedelta(days=back)
            try:
                results = get(f"/v2/aggs/grouped/locale/us/market/stocks/{day}", {"adjusted": "true"}).get("results")
            except RuntimeError as e:
                error = e
                continue
            if results:
                break
        else:
            raise error or RuntimeError("No recent trading session found")
        volume = {r["T"]: float(r.get("v", 0) * r.get("c", 0)) for r in results}
        rows: list[list] = []
        url, params = "/v3/reference/tickers", {"market": "stocks", "active": "true", "limit": 1000,
                                                 "sort": "ticker", "order": "asc"}
        for _ in range(30):
            body = get(url, params)
            rows += [[t["ticker"], t.get("name", ""), t["type"], t.get("primary_exchange") or "",
                      volume.get(t["ticker"], 0.0)]
                     for t in body.get("results", []) if t.get("type") in KEEP_TYPES]
            url, params = body.get("next_url"), None
            if not url:
                break
    finally:
        if own:
            client.close()
    folder = cache_dir or polygon.CACHE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path, tmp = folder / "tickers.json", folder / "tickers.json.tmp"
    try:
        tmp.write_text(json.dumps({"built": str(today), "session": str(day), "rows": rows}))
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def _prepare(symbol: str, name: str, asset_class: str, exchange: str, source: str, volume: float) -> tuple:
    """(hit, lower-cased key, lower-cased name, name words, dollar volume) for one row."""
    display = symbol.removeprefix("I:")
    hit = TickerHit(symbol=symbol, name=name, asset_class=asset_class, exchange=exchange,
                    currency="USD", display=display, source=source)
    lower = name.lower()
    return hit, display.lower(), lower, tuple(re.findall(r"[^\W_]+", lower)), volume


_FIXED = [_prepare("USATECH", "US Tech 100", "index", "", "class", 0.0)]
_NDX = _prepare("I:NDX", "Nasdaq-100 Index", "index", "", "polygon", 0.0)


def _load(folder: Path) -> tuple[date, list] | None:
    """Built date and prepared rows (fixed rows first) of tickers.json, re-read when its mtime changes."""
    path = folder / "tickers.json"
    try:
        mtime = path.stat().st_mtime_ns
        cached = _loaded.get(path)
        if cached and cached[0] == mtime:
            return cached[1], cached[2]
        body = json.loads(path.read_text())
        file_rows = sorted(body["rows"], key=lambda r: (-r[4], r[0]))
        rows = _FIXED + [_prepare(s, n, "etf" if t in ETF_TYPES else "equity", x, "polygon", v)
                         for s, n, t, x, v in file_rows] + [_NDX]
        built = date.fromisoformat(body["built"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    _loaded[path] = (mtime, built, rows)
    return built, rows


def _failed(now: float) -> bool:
    """True when a build failed in the last 300 seconds."""
    return _state["failed_at"] is not None and now - _state["failed_at"] < COOLDOWN_S


def search(
    q: str = "", limit: int = 20, *, cache_dir: Path | None = None,
    today: date | None = None, now: float | None = None,
) -> TickerSearchResult:
    """Fixed rows and catalogue rows matching q, best tier first, with the build status."""
    folder = cache_dir or polygon.CACHE_DIR
    today = today or date.today()
    now = time.monotonic() if now is None else now
    loaded = _load(folder)
    idle = not _state["running"] and not _failed(now)
    if loaded is None:
        rows = _FIXED + [_NDX]
        if _failed(now):
            status, note = "unavailable", f"Ticker list unavailable: {_state['error']}. Type a symbol and press Enter to load it."
        else:
            status, note = "building", BUILDING_NOTE
    else:
        (built, rows), status, note = loaded, "ready", None
        idle = idle and (today - built).days > MAX_AGE_DAYS
    if idle:
        _start_build(folder)
    q = q.strip().lower().removeprefix("i:")
    tiers: list[list[TickerHit]] = [[], [], [], []]
    for hit, key, name, words, _ in rows:
        if key == q:
            tiers[0].append(hit)
        elif key.startswith(q):
            tiers[1].append(hit)
        elif any(w.startswith(q) for w in words):
            tiers[2].append(hit)
        elif q in name:
            tiers[3].append(hit)
    return TickerSearchResult(status=status, hits=[h for t in tiers for h in t][:limit], note=note)


def _record_failure(message: str, now: float | None = None) -> None:
    """Remember a failed build so no new one starts for 300 seconds."""
    _state["error"] = message
    _state["failed_at"] = time.monotonic() if now is None else now


def reset_state() -> None:
    """Clear the running flag, the failure and the parsed-file cache (tests)."""
    _state.update(running=False, error=None, failed_at=None)
    _loaded.clear()


def _run_build(cache_dir: Path | None = None, *, build=build_catalogue, now: float | None = None) -> None:
    """Run one build; record a failure or clear the old one, then release the running flag."""
    try:
        build(cache_dir=cache_dir)
        _state["error"] = _state["failed_at"] = None
    except Exception as e:
        _record_failure(str(e), now)
    finally:
        _state["running"] = False


def _start_build(cache_dir: Path | None = None) -> None:
    """Start a daemon thread running _run_build unless one is running."""
    with _lock:
        if _state["running"]:
            return
        _state["running"] = True
    threading.Thread(target=_run_build, args=(cache_dir,), daemon=True).start()
