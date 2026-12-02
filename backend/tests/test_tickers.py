"""Ticker catalogue and /tickers tests (D61, D62, D64). No network: every client uses httpx.MockTransport."""
import json
import os
from datetime import date

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options import market as mk
from backend.app.options import polygon
from backend.app.options import polygon as pg

try:
    from backend.app.options import tickers
    _IMPORT_ERROR = None
except ImportError as exc:   # feature not built yet: every test errors at setup instead of the file at collection
    tickers = None
    _IMPORT_ERROR = exc

client = TestClient(app)
TODAY = date(2026, 11, 28)
NEXT_URL = "https://api.massive.com/v3/reference/tickers?cursor=page-2"
BUILDING_NOTE = "Building the ticker list (about 4 minutes, first time only). Type a symbol and press Enter to load it now."

ROWS = [
    ["AAPL", "Apple Inc.", "CS", "XNAS", 9e9],
    ["AAPLX", "Aaplx Test Fund", "ETF", "BATS", 5e10],
    ["APP", "AppLovin Corporation", "CS", "XNAS", 4e9],
    ["APPF", "AppFolio, Inc.", "CS", "XNAS", 2e8],
    ["MLP", "Maui Land & Pineapple Co.", "CS", "XNYS", 8e10],
    ["NVDA", "NVIDIA Corporation", "CS", "XNAS", 3e10],
    ["SPY", "SPDR S&P 500 ETF Trust", "ETF", "ARCX", 6e10],
    ["QQQ", "Invesco QQQ Trust", "ETF", "XNAS", 2.5e10],
]


@pytest.fixture(autouse=True)
def feature(monkeypatch):
    """Key set, build thread replaced by a recorder, build state reset before and after."""
    assert tickers is not None, f"backend.app.options.tickers is not importable: {_IMPORT_ERROR!r}"
    monkeypatch.setenv("POLYGON_API_KEY", "test-key")
    started: list = []
    monkeypatch.setattr(tickers, "_start_build", lambda cache_dir: started.append(cache_dir))
    tickers.reset_state()
    yield started
    tickers.reset_state()


@pytest.fixture
def started(feature):
    return feature


def _grouped(rows):
    """Grouped-bars body for rows of (T, v, c)."""
    return {"resultsCount": len(rows), "results": [{"T": t, "v": v, "c": c} for t, v, c in rows]}


EMPTY_DAY = {"resultsCount": 0}


def _ref(rows, next_url=None):
    """Reference body for rows of (ticker, name, type, primary_exchange); a None exchange is left out."""
    results = []
    for t, name, typ, exch in rows:
        r = {"ticker": t, "name": name, "type": typ}
        if exch is not None:
            r["primary_exchange"] = exch
        results.append(r)
    body = {"results": results}
    if next_url is not None:
        body["next_url"] = next_url
    return body


def _write(tmp_path, rows, built):
    """Write tmp_path/tickers.json in the section 9.1 file format."""
    path = tmp_path / "tickers.json"
    path.write_text(json.dumps({"built": built, "session": "2026-11-27", "rows": rows}))
    return path


def _router(days, pages):
    """MockTransport client: grouped days by date (default empty), reference pages in order (last one repeats)."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path.startswith("/v2/aggs/grouped/"):
            status, body = days.get(path.rsplit("/", 1)[1], (200, EMPTY_DAY))
            return httpx.Response(status, json=body)
        n = sum(1 for r in requests if r.url.path == "/v3/reference/tickers")
        return httpx.Response(200, json=pages[min(n - 1, len(pages) - 1)])

    c = httpx.Client(base_url="https://api.massive.com", transport=httpx.MockTransport(handler))
    return c, requests


def _build(tmp_path, days, pages, pause=0):
    c, requests = _router(days, pages)
    path = tickers.build_catalogue(client=c, cache_dir=tmp_path, today=TODAY, pause=pause)
    return path, requests


def _file(tmp_path):
    return json.loads((tmp_path / "tickers.json").read_text())


def _syms(result):
    return [h.symbol for h in result.hits]


def _search(tmp_path, q="", **kw):
    kw.setdefault("now", 1000.0)
    return tickers.search(q, cache_dir=tmp_path, today=TODAY, **kw)


# ---------------------------------------------------------------- build level

def test_build_requests(tmp_path):
    days = {"2026-11-27": (200, _grouped([("AAPL", 10, 2.0)]))}
    pages = [_ref([("AAPL", "Apple Inc.", "CS", "XNAS")], next_url=NEXT_URL), _ref([("SPY", "SPDR", "ETF", "ARCX")])]
    _, reqs = _build(tmp_path, days, pages)
    assert len(reqs) == 4
    assert reqs[0].url.path == "/v2/aggs/grouped/locale/us/market/stocks/2026-11-28"
    assert reqs[0].url.params["adjusted"] == "true"
    assert reqs[1].url.path == "/v2/aggs/grouped/locale/us/market/stocks/2026-11-27"
    assert reqs[2].url.path == "/v3/reference/tickers"
    p = reqs[2].url.params
    assert p["market"] == "stocks" and p["active"] == "true" and p["limit"] == "1000"
    assert p["sort"] == "ticker" and p["order"] == "asc"
    assert str(reqs[3].url) == NEXT_URL
    assert all(r.headers["Authorization"] == "Bearer test-key" for r in reqs)


def test_build_rows(tmp_path):
    days = {"2026-11-27": (200, _grouped([("AAPL", 1000, 2.5), ("SPY", 10, 100.0)]))}
    ref = [
        ("AAPL", "Apple Inc.", "CS", "XNAS"),
        ("AAPL.WS", "Apple Warrants", "WARRANT", "XNAS"),
        ("SPY", "SPDR S&P 500 ETF Trust", "ETF", "ARCX"),
        ("AAPL.PR", "Apple Pref", "PFD", "XNYS"),
        ("BABA", "Alibaba ADR", "ADRC", None),
        ("AAPL.U", "Apple Unit", "UNIT", "XNAS"),
        ("AAPL.RT", "Apple Right", "RIGHT", "XNAS"),
        ("AAPL.SP", "Apple Structured", "SP", "XNAS"),
    ]
    _build(tmp_path, days, [_ref(ref)])
    assert _file(tmp_path)["rows"] == [
        ["AAPL", "Apple Inc.", "CS", "XNAS", 2500.0],
        ["SPY", "SPDR S&P 500 ETF Trust", "ETF", "ARCX", 1000.0],
        ["BABA", "Alibaba ADR", "ADRC", "", 0.0],
    ]


def test_build_file(tmp_path):
    days = {"2026-11-27": (200, _grouped([("AAPL", 10, 2.0)]))}
    path, _ = _build(tmp_path, days, [_ref([("AAPL", "Apple Inc.", "CS", "XNAS")])])
    assert path == tmp_path / "tickers.json"
    body = _file(tmp_path)
    assert body["built"] == "2026-11-28" and body["session"] == "2026-11-27"
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert all("test-key" not in p.read_text() for p in files)
    assert list(tmp_path.iterdir()) == [tmp_path / "tickers.json"]


def test_build_no_session_raises(tmp_path):
    c, reqs = _router({}, [_ref([])])
    with pytest.raises(RuntimeError, match="No recent trading session found"):
        tickers.build_catalogue(client=c, cache_dir=tmp_path, today=TODAY, pause=0)
    assert [r.url.path for r in reqs] == [f"/v2/aggs/grouped/locale/us/market/stocks/2026-11-{d}" for d in range(28, 21, -1)]
    assert list(tmp_path.iterdir()) == []


def test_build_day_error_counts_as_empty(tmp_path):
    days = {"2026-11-28": (403, {"status": "NOT_AUTHORIZED"}), "2026-11-27": (200, _grouped([("AAPL", 10, 2.0)]))}
    _build(tmp_path, days, [_ref([("AAPL", "Apple Inc.", "CS", "XNAS")])])
    assert _file(tmp_path)["session"] == "2026-11-27"


def test_build_all_days_error_reports_cause(tmp_path):
    days = {f"2026-11-{d}": (403, {"status": "NOT_AUTHORIZED"}) for d in range(22, 29)}
    c, reqs = _router(days, [_ref([])])
    with pytest.raises(RuntimeError, match="does not cover"):
        tickers.build_catalogue(client=c, cache_dir=tmp_path, today=TODAY, pause=0)
    assert len(reqs) == 7 and all(r.url.path.startswith("/v2/aggs/grouped/") for r in reqs)
    assert list(tmp_path.iterdir()) == []


def test_build_fund_types(tmp_path):
    days = {"2026-11-27": (200, _grouped([("AAA", 10, 2.0)]))}
    ref = [("AAA", "Note One", "ETN", "XNAS"), ("BBB", "Vehicle Two", "ETV", "XNAS"),
           ("CCC", "Share Three", "ETS", "XNAS"), ("DDD", "Other Four", "OS", "XNAS")]
    _build(tmp_path, days, [_ref(ref)])
    assert [r[2] for r in _file(tmp_path)["rows"]] == ["ETN", "ETV", "ETS", "OS"]
    classes = {h.symbol: h.asset_class for h in _search(tmp_path).hits}
    assert classes["AAA"] == classes["BBB"] == classes["CCC"] == "etf"
    assert classes["DDD"] == "equity"


def test_build_missing_key_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("POLYGON_API_KEY", "  ")
    c, reqs = _router({"2026-11-28": (200, _grouped([("AAPL", 10, 2.0)]))}, [_ref([])])
    with pytest.raises(RuntimeError, match="POLYGON_API_KEY"):
        tickers.build_catalogue(client=c, cache_dir=tmp_path, today=TODAY, pause=0)
    assert reqs == []


def test_build_page_cap(tmp_path):
    days = {"2026-11-28": (200, _grouped([("AAPL", 10, 2.0)]))}
    _, reqs = _build(tmp_path, days, [_ref([("AAPL", "Apple Inc.", "CS", "XNAS")], next_url=NEXT_URL)])
    assert sum(1 for r in reqs if r.url.path == "/v3/reference/tickers") == 30
    assert (tmp_path / "tickers.json").is_file()


def test_build_pauses_between_requests(tmp_path, monkeypatch):
    sleeps: list = []
    monkeypatch.setattr(tickers.time, "sleep", lambda s: sleeps.append(s))
    days = {"2026-11-28": (200, _grouped([("AAPL", 10, 2.0)]))}
    pages = [_ref([("AAPL", "Apple Inc.", "CS", "XNAS")], next_url=NEXT_URL), _ref([("SPY", "SPDR", "ETF", "ARCX")])]
    _, reqs = _build(tmp_path, days, pages, pause=13)
    assert len(reqs) == 3
    assert sleeps == [13, 13]


# ---------------------------------------------------------------- search level

def test_empty_query_fixed_then_volume(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    r = _search(tmp_path)
    assert _syms(r) == ["USATECH", "MLP", "SPY", "AAPLX", "NVDA", "QQQ", "AAPL", "APP", "APPF", "I:NDX"]
    assert r.status == "ready" and r.note is None


def test_exact_symbol_first(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    assert _syms(_search(tmp_path, "aapl")) == ["AAPL", "AAPLX"]


def test_symbol_prefix_before_name(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    assert _syms(_search(tmp_path, "app")) == ["APP", "APPF", "AAPL", "MLP"]


def test_name_word_before_name_contains(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    assert _syms(_search(tmp_path, "apple")) == ["AAPL", "MLP"]


def test_index_prefix_ignored(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    first = _search(tmp_path, "ndx").hits[0]
    assert first.symbol == "I:NDX" and first.display == "NDX"
    assert first.asset_class == "index" and first.source == "polygon"
    assert _search(tmp_path, "i:ndx").hits[0] == first


def test_class_row(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    first = _search(tmp_path, "usa").hits[0]
    assert first.symbol == "USATECH" and first.source == "class" and first.asset_class == "index"
    assert first.name == "US Tech 100"
    assert "USATECH" in _syms(_search(tmp_path, "tech"))


def test_case_and_spaces(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    spaced = _search(tmp_path, "  NvDa ")
    assert spaced.hits == _search(tmp_path, "nvda").hits
    assert spaced.hits[0].symbol == "NVDA"


def test_no_match(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    r = _search(tmp_path, "zzzzqq")
    assert r.hits == [] and r.status == "ready"


def test_hit_fields(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    h = _search(tmp_path, "aapl").hits[0]
    assert h.name == "Apple Inc." and h.asset_class == "equity" and h.exchange == "XNAS"
    assert h.currency == "USD" and h.display == "AAPL" and h.source == "polygon"
    assert _search(tmp_path, "spy").hits[0].asset_class == "etf"


def test_limit(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    assert _syms(_search(tmp_path, "", limit=3)) == ["USATECH", "MLP", "SPY"]


def test_building_when_no_file(tmp_path, started):
    r = _search(tmp_path)
    assert r.status == "building" and r.note == BUILDING_NOTE
    assert _syms(r) == ["USATECH", "I:NDX"]
    assert started == [tmp_path]


def test_no_second_build_while_running(tmp_path, started):
    tickers._state["running"] = True
    r = _search(tmp_path)
    assert r.status == "building"
    assert started == []


def test_stale_file_rebuilt(tmp_path, started):
    old, edge = tmp_path / "old", tmp_path / "edge"
    old.mkdir()
    edge.mkdir()
    _write(old, ROWS, "2026-10-28")      # 31 days before today
    _write(edge, ROWS, "2026-10-29")     # 30 days before today
    r = _search(old, "aapl")
    assert r.status == "ready" and _syms(r) == ["AAPL", "AAPLX"]
    assert started == [old]
    _search(edge, "aapl")
    assert started == [old]


def test_failure_unavailable_and_cooldown(tmp_path, started):
    tickers._record_failure("Polygon rate limit for tickers", now=1000.0)
    r = _search(tmp_path, now=1100.0)
    assert r.status == "unavailable"
    assert r.note == "Ticker list unavailable: Polygon rate limit for tickers. Type a symbol and press Enter to load it."
    assert _syms(r) == ["USATECH", "I:NDX"]
    assert started == []
    r = _search(tmp_path, now=1301.0)
    assert r.status == "building"
    assert started == [tmp_path]


def test_run_build_records_failure(tmp_path):
    def boom(*, cache_dir=None):
        raise RuntimeError("boom")

    def good(*, cache_dir=None):
        return _write(cache_dir, ROWS, "2026-11-28")

    tickers._run_build(tmp_path, build=boom, now=50.0)
    assert "boom" in _search(tmp_path, now=60.0).note
    tickers._run_build(tmp_path, build=good, now=70.0)
    assert _search(tmp_path, now=80.0).status == "ready"


def test_file_reread_on_change(tmp_path):
    path = _write(tmp_path, ROWS, "2026-11-28")
    assert _search(tmp_path, "zzz").hits == []
    before = path.stat().st_mtime
    _write(tmp_path, ROWS + [["ZZZ", "Zzz Corp", "CS", "XNAS", 1e6]], "2026-11-28")
    os.utime(path, (before + 10, before + 10))
    assert _syms(_search(tmp_path, "zzz")) == ["ZZZ"]


# ---------------------------------------------------------------- API level

def test_api_search(tmp_path, monkeypatch):
    monkeypatch.setattr(polygon, "CACHE_DIR", tmp_path)
    _write(tmp_path, ROWS, date.today().isoformat())
    r = client.get("/api/v1/options/tickers", params={"q": "aapl"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "ready" and j["hits"][0]["symbol"] == "AAPL"
    r = client.get("/api/v1/options/tickers")
    assert r.status_code == 200 and r.json()["hits"][0]["symbol"] == "USATECH"


def test_api_validation(tmp_path, monkeypatch):
    monkeypatch.setattr(polygon, "CACHE_DIR", tmp_path)
    _write(tmp_path, ROWS, date.today().isoformat())
    assert client.get("/api/v1/options/tickers", params={"limit": 0}).status_code == 422
    assert client.get("/api/v1/options/tickers", params={"limit": 51}).status_code == 422
    assert client.get("/api/v1/options/tickers", params={"q": "a" * 41}).status_code == 422


def test_meta_vxn_applies():
    assert mk.vxn_applies("class", "USATECH") is True
    assert mk.vxn_applies("polygon", "QQQ") is True
    assert mk.vxn_applies("polygon", "I:NDX") is True
    assert mk.vxn_applies("polygon", "AAPL") is False
    assert mk.vxn_applies("polygon", "SPY") is False
    r = client.get("/api/v1/options/meta", params={"source": "class", "ticker": "USATECH"})
    assert r.status_code == 200
    j = r.json()
    assert j["vxn_applies"] is True and j["defaults"]["vol"]["source"] == "vxn"


def test_meta_other_ticker_defaults_to_realized(monkeypatch):
    n = 100
    idx = pd.bdate_range("2024-11-26", periods=n, name="date")
    c = 500 + np.arange(n, dtype=float)
    bars = pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=idx)
    monkeypatch.setattr(mk.polygon, "load_or_fetch", lambda t, refresh=False, **kw: bars)
    fred = pd.Series(20.0, index=pd.bdate_range("2024-11-01", "2025-12-31"))
    monkeypatch.setattr(mk.fred, "load", lambda s: fred.rename(s))
    monkeypatch.setattr(pg, "fetch_dividend_yield", lambda t, as_of, close, **kw: 0.0123)
    out = {}
    for tk in ("aapl", "qqq"):
        mk.clear_cache()
        try:
            r = client.get("/api/v1/options/meta", params={"source": "polygon", "ticker": tk})
        finally:
            mk.clear_cache()
        assert r.status_code == 200
        out[tk] = r.json()
    assert out["aapl"]["vxn_applies"] is False and out["aapl"]["defaults"]["vol"]["source"] == "realized"
    assert out["qqq"]["vxn_applies"] is True and out["qqq"]["defaults"]["vol"]["source"] == "vxn"


def test_meta_survives_dividend_transport_error(monkeypatch):
    n = 100
    idx = pd.bdate_range("2024-11-26", periods=n, name="date")
    c = 500 + np.arange(n, dtype=float)
    bars = pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=idx)
    monkeypatch.setattr(mk.polygon, "load_or_fetch", lambda t, refresh=False, **kw: bars)
    fred = pd.Series(20.0, index=pd.bdate_range("2024-11-01", "2025-12-31"))
    monkeypatch.setattr(mk.fred, "load", lambda s: fred.rename(s))

    def no_answer(t, as_of, close, **kw):
        raise RuntimeError("Polygon did not answer for AAPL")

    monkeypatch.setattr(pg, "fetch_dividend_yield", no_answer)
    mk.clear_cache()
    try:
        r = client.get("/api/v1/options/meta", params={"source": "polygon", "ticker": "aapl"})
    finally:
        mk.clear_cache()
    assert r.status_code == 200
    assert r.json()["defaults"]["market"]["q"] == 0.0


# ---------------------------------------------------------------- USATECH and I:NDX rows (T56t, contract 11.4)

def test_usatech_only_fixed_row(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    hits = _search(tmp_path).hits
    assert hits[0].symbol == "USATECH" and hits[0].name == "US Tech 100"
    assert hits[1].symbol != "I:NDX"


def test_indx_is_an_ordinary_row(tmp_path):
    _write(tmp_path, ROWS, "2026-11-28")
    assert "I:NDX" in _syms(_search(tmp_path, "ndx"))
    assert _search(tmp_path, "i:ndx").hits[0].symbol == "I:NDX"
    assert _syms(_search(tmp_path, "n"))[:2] == ["NVDA", "I:NDX"]    # same tier: dollar volume decides, no pin
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _syms(_search(empty, "")) == ["USATECH", "I:NDX"]
