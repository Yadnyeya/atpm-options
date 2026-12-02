"""Tests for the Polygon chain feed and the market merge in ``/chain`` (task T37t).

Contract: docs/plans/options-lab/02-pages.md §5.1 and §7. The feature
(``fetch_chain_strip`` / ``fetch_chain_expiry`` in ``backend/app/options/polygon.py``
and the market merge in ``POST /api/v1/options/chain``) does not exist yet, so every
test in this file fails. No test reaches the network.

Fixtures are real Polygon responses for QQQ saved 2026-11-28 (session 2026-11-27,
spot 650.99).
"""
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options import market as mk
from backend.app.options import polygon as pg
from backend.app.options.schemas import Settings

client = TestClient(app)

FIX = Path(__file__).parent / "fixtures"
KEY = "test-key"
SPOT = 650.99


def _load(name):
    """Read a fixture JSON from backend/tests/fixtures."""
    return json.loads((FIX / name).read_text())


STRIP = _load("polygon_chain_strip_qqq.json")
P1 = _load("polygon_chain_expiry_qqq_p1.json")
P2 = _load("polygon_chain_expiry_qqq_p2.json")


def _chain(settings=None, **body):
    """POST /chain with the given settings plus any body overrides."""
    body.setdefault("settings", (settings or Settings()).model_dump(mode="json"))
    return client.post("/api/v1/options/chain", json=body)


# ---- Polygon level: MockTransport client, no network ----
@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setenv("POLYGON_API_KEY", KEY)
    monkeypatch.setattr(pg.time, "sleep", lambda s: None)


class Recorder:
    """MockTransport handler: records requests and serves ``route(request, n)`` replies."""

    def __init__(self, route):
        self.route = route
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json=self.route(request, len(self.requests)))


def _client_for(route):
    rec = Recorder(route)
    return httpx.Client(base_url="https://api.massive.com", transport=httpx.MockTransport(rec)), rec


def _strip_call(c, tmp_path, **kw):
    kw.setdefault("today", date(2026, 11, 28))
    return pg.fetch_chain_strip("QQQ", SPOT, date(2026, 11, 27), date(2027, 3, 12),
                                client=c, cache_dir=tmp_path, **kw)


def test_strip_request_params(tmp_path):
    c, rec = _client_for(lambda r, n: STRIP)
    out = _strip_call(c, tmp_path)
    first = rec.requests[0]
    assert first.url.path == "/v3/snapshot/options/QQQ"
    p = first.url.params
    assert float(p["strike_price.gte"]) == pytest.approx(SPOT * 0.99, abs=0.01)
    assert float(p["strike_price.lte"]) == pytest.approx(SPOT * 1.01, abs=0.01)
    assert p["expiration_date.gte"] == "2026-11-27"
    assert p["expiration_date.lte"] == "2027-03-12"
    assert p["sort"] == "expiration_date"
    assert p["order"] == "asc"
    assert p["limit"] == "250"
    assert len(out) == 412 == len(STRIP["results"])


def test_strip_retries_wider_when_empty(tmp_path):
    c, rec = _client_for(lambda r, n: {"status": "OK", "results": []} if n == 1 else STRIP)
    _strip_call(c, tmp_path)
    assert len(rec.requests) == 2
    p = rec.requests[1].url.params
    assert float(p["strike_price.gte"]) == pytest.approx(SPOT * 0.97, abs=0.01)
    assert float(p["strike_price.lte"]) == pytest.approx(SPOT * 1.03, abs=0.01)


def test_expiry_follows_next_url(tmp_path):
    c, rec = _client_for(lambda r, n: P1 if n == 1 else P2)
    out = pg.fetch_chain_expiry("QQQ", date(2026, 12, 18), 580.0, 720.0,
                                client=c, cache_dir=tmp_path, today=date(2026, 11, 28))
    assert len(out) == 252
    assert len(rec.requests) == 2
    assert str(rec.requests[1].url).startswith(P1["next_url"])
    p = rec.requests[0].url.params
    assert p["expiration_date"] == "2026-12-18"
    assert float(p["strike_price.gte"]) == pytest.approx(580, abs=1e-6)
    assert float(p["strike_price.lte"]) == pytest.approx(720, abs=1e-6)


def test_page_cap(tmp_path):
    c, rec = _client_for(lambda r, n: P1)       # every page carries a next_url
    pg.fetch_chain_expiry("QQQ", date(2026, 12, 18), 580.0, 720.0,
                          client=c, cache_dir=tmp_path, today=date(2026, 11, 28))
    assert len(rec.requests) == 4


def test_cache_same_day_no_http(tmp_path):
    c, rec = _client_for(lambda r, n: STRIP)
    _strip_call(c, tmp_path)
    n1 = len(rec.requests)
    assert n1 >= 1
    _strip_call(c, tmp_path)                                  # same call, same day
    assert len(rec.requests) == n1
    _strip_call(c, tmp_path, refresh=True)                    # refresh skips the cache
    n2 = len(rec.requests)
    assert n2 > n1
    _strip_call(c, tmp_path, today=date(2026, 11, 30))        # a later day
    assert len(rec.requests) > n2


def test_auth_header_and_no_key_on_disk(tmp_path):
    c, rec = _client_for(lambda r, n: STRIP)
    _strip_call(c, tmp_path)
    assert rec.requests
    assert all(r.headers["Authorization"] == f"Bearer {KEY}" for r in rec.requests)
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert KEY.encode() not in f.read_bytes(), f


# ---- chain level: fetch functions are monkeypatched ----
def _bars(end: str, last_close: float, n: int = 300) -> pd.DataFrame:
    """Fake Polygon daily bars: n business days ending ``end`` at ``last_close``."""
    idx = pd.bdate_range(end=end, periods=n, name="date")
    rng = np.random.default_rng(1)
    step = rng.standard_normal(n)
    step[0] = 0.0
    close = np.exp(np.cumsum(0.005 * step))
    close = close * (last_close / close[-1])
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": 1.0}, index=idx)


@pytest.fixture
def calls():
    """Recorders: one dict of arguments per fetch call, and every ``load_or_fetch`` refresh flag."""
    return SimpleNamespace(strip=[], expiry=[], load=[])


@pytest.fixture
def qqq(monkeypatch, calls):
    """QQQ on the Polygon source: fake bars ending 2026-11-27 at 650.99, fixture-backed fetch functions."""
    bars = _bars("2026-11-27", SPOT)

    def strip(symbol, spot, start, end, *, client=None, cache_dir=None, refresh=False, today=None):
        calls.strip.append(dict(symbol=symbol, spot=spot, start=start, end=end, refresh=refresh))
        return list(STRIP["results"])

    def expiry(symbol, expiry, lo, hi, *, client=None, cache_dir=None, refresh=False, today=None):
        calls.expiry.append(dict(symbol=symbol, expiry=expiry, lo=lo, hi=hi, refresh=refresh))
        return list(P1["results"]) + list(P2["results"])

    def load_or_fetch(ticker, refresh=False, **kw):
        calls.load.append(refresh)
        return bars

    monkeypatch.setattr(pg, "fetch_chain_strip", strip, raising=False)
    monkeypatch.setattr(pg, "fetch_chain_expiry", expiry, raising=False)
    monkeypatch.setattr(mk.polygon, "load_or_fetch", load_or_fetch)
    monkeypatch.setattr(mk.fred, "load",
                        lambda name: pd.Series(4.34 if name == "DGS3MO" else 38.5,
                                               index=pd.bdate_range("2026-06-01", "2026-12-31")))
    mk.clear_cache()
    try:
        settings = Settings()
        settings.market.source = "polygon"
        settings.market.ticker = "QQQ"
        yield settings
    finally:
        mk.clear_cache()


def _row(j, strike):
    return next(r for r in j["rows"] if r["strike"] == strike)


def test_market_merge_qqq(qqq):
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    j = r.json()
    assert j["source"] == "market"
    assert j["market_session"] == "2026-11-27"
    assert j["expiry"] == "2026-12-18"
    assert j["tenor_days"] == 21
    assert j["american"] is False
    assert j["note"] is None
    c, p = _row(j, 650)["call"], _row(j, 650)["put"]
    assert c["market"] == 20.19
    assert c["iv"] == pytest.approx(0.307857, abs=1e-6)
    assert c["volume"] == 7639 and c["open_interest"] == 28830
    assert p["market"] == 18.56
    assert p["iv"] == pytest.approx(0.31639, abs=1e-6)
    assert p["volume"] == 2190 and p["open_interest"] == 55357
    assert _row(j, 580)["call"]["market"] == 66.91
    assert _row(j, 580)["call"]["open_interest"] == 1446
    assert _row(j, 720)["put"]["market"] == 69.28
    for row in j["rows"]:
        for side in ("call", "put"):
            assert isinstance(row[side]["model"], float) and row[side]["model"] > 0


def test_tabs_nearest_listed(qqq):
    r = _chain(qqq, tenors=[7, 30, 60, 90])
    assert r.status_code == 200
    j = r.json()
    assert [e["expiry"] for e in j["expiries"]] == ["2026-12-04", "2026-12-24", "2027-01-29", "2027-02-26"]
    assert [e["tenor_days"] for e in j["expiries"]] == [7, 27, 63, 91]
    assert j["expiry"] == "2026-12-24"


def test_term_structure_atm_iv(qqq):
    r = _chain(qqq, tenors=[7, 30, 60, 90])
    assert r.status_code == 200
    j = r.json()
    ts = j["term_structure"]
    assert len(ts) == 18
    assert [t["expiry"] for t in ts] == sorted(t["expiry"] for t in ts)
    by = {t["expiry"]: t["atm_iv"] for t in ts}
    assert by["2026-12-18"] == pytest.approx(0.310798, abs=1e-6)
    assert by["2027-02-26"] == pytest.approx(0.274961, abs=1e-6)
    assert by["2026-12-04"] == pytest.approx(0.333298, abs=1e-6)
    for tab in j["expiries"]:
        assert tab["atm_iv"] == by[tab["expiry"]]


def test_expiry_call_uses_ladder_bounds(qqq, calls):
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    assert len(calls.expiry) == 1
    c = calls.expiry[0]
    assert c["symbol"] == "QQQ"
    assert c["expiry"] == date(2026, 12, 18)
    assert c["lo"] == pytest.approx(580, abs=1e-6)
    assert c["hi"] == pytest.approx(720, abs=1e-6)


def test_unlisted_strike_gives_none(qqq, monkeypatch):
    base = P1["results"] + P2["results"]
    listed = [c for c in base
              if not (c["details"]["contract_type"] == "call" and c["details"]["strike_price"] == 650)]
    assert len(listed) < len(base)
    monkeypatch.setattr(pg, "fetch_chain_expiry", lambda *a, **k: list(listed), raising=False)
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    row = _row(r.json(), 650)
    for f in ("market", "iv", "volume", "open_interest"):
        assert row["call"][f] is None, f
    assert isinstance(row["call"]["model"], float)
    assert row["put"]["market"] == 18.56
    assert row["put"]["iv"] == pytest.approx(0.31639, abs=1e-6)
    assert row["put"]["volume"] == 2190 and row["put"]["open_interest"] == 55357


def test_adjusted_contracts_ignored(qqq, monkeypatch):
    base = P1["results"] + P2["results"]
    for listed in (list(base), list(reversed(base))):       # the result cannot depend on list order
        monkeypatch.setattr(pg, "fetch_chain_expiry", lambda *a, _l=listed, **k: list(_l), raising=False)
        r = _chain(qqq, tenors=[21])
        assert r.status_code == 200
        row = _row(r.json(), 610)
        assert row["call"]["market"] == 48.69 and row["call"]["open_interest"] == 10793
        assert row["put"]["market"] == 7.4 and row["put"]["open_interest"] == 52735


def _stale_loader(monkeypatch, calls, stale, fresh):
    """Patch load_or_fetch to serve ``stale`` bars until a refresh=True call switches to ``fresh``."""
    state = {"bars": stale}

    def load_or_fetch(ticker, refresh=False, **kw):
        calls.load.append(refresh)
        if refresh:
            state["bars"] = fresh
        return state["bars"]

    monkeypatch.setattr(mk.polygon, "load_or_fetch", load_or_fetch)
    mk.clear_cache()


def test_stale_bars_refreshed_once(qqq, calls, monkeypatch):
    _stale_loader(monkeypatch, calls, _bars("2026-11-25", 633.93), _bars("2026-11-27", SPOT))
    calls.load.clear()
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    j = r.json()
    assert j["as_of"] == "2026-11-27"
    assert j["spot"] == pytest.approx(SPOT, abs=1e-6)
    assert calls.load.count(True) == 1
    assert j["warnings"] == []


def test_strip_refetched_around_new_spot_after_refresh(qqq, calls, monkeypatch):
    _stale_loader(monkeypatch, calls, _bars("2026-11-25", 633.93), _bars("2026-11-27", SPOT))
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    assert [c["spot"] for c in calls.strip] == [pytest.approx(633.93, abs=1e-9), pytest.approx(SPOT, abs=1e-9)]
    j = r.json()
    assert j["spot"] == pytest.approx(SPOT, abs=1e-9)
    by = {t["expiry"]: t["atm_iv"] for t in j["term_structure"]}
    assert by["2026-12-18"] == pytest.approx(0.310798, abs=1e-6)


def test_stale_bars_warning_when_refresh_does_not_help(qqq, calls, monkeypatch):
    stale = _bars("2026-11-25", 633.93)
    _stale_loader(monkeypatch, calls, stale, stale)
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    j = r.json()
    assert j["source"] == "market"
    assert any("Price bars end 2026-11-25; the chain is from 2026-11-27" in w for w in j["warnings"])


def _assert_no_market_fields(j):
    for row in j["rows"]:
        for side in ("call", "put"):
            for f in ("market", "iv", "volume", "open_interest"):
                assert row[side][f] is None, (row["strike"], side, f)


def test_polygon_error_falls_back(qqq, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("Your Polygon plan does not cover QQQ (403)")

    monkeypatch.setattr(pg, "fetch_chain_strip", boom, raising=False)
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    j = r.json()
    assert j["source"] == "model"
    assert j["note"].startswith("Market chain unavailable: Your Polygon plan does not cover QQQ (403)")
    _assert_no_market_fields(j)
    assert j["term_structure"] == []


def test_empty_strip_falls_back(qqq, monkeypatch):
    monkeypatch.setattr(pg, "fetch_chain_strip", lambda *a, **k: [], raising=False)
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    j = r.json()
    assert j["source"] == "model"
    assert j["note"].startswith("Market chain unavailable")


def test_past_as_of_makes_no_call(qqq, calls):
    past = str(_bars("2026-11-27", SPOT).index[-31].date())
    r = _chain(qqq, tenors=[21], as_of=past)
    assert r.status_code == 200
    assert calls.strip == [] and calls.expiry == []
    assert "latest session only" in r.json()["note"]


def test_class_source_past_date_makes_no_call(qqq, calls):
    r = _chain(Settings(), as_of="2024-06-03")
    assert r.status_code == 200
    j = r.json()
    assert calls.strip == [] and calls.expiry == []
    assert j["provider"] is None and j["source"] == "model"
    assert j["note"] == "Market prices exist for the latest session only. Prices come from the model."


def test_class_source_latest_date_calls_indx(qqq, calls):
    """02-pages.md 11.2: the class source on its latest date asks the Polygon chain for NDX (no ``I:``)."""
    r = _chain(Settings())                                   # Yahoo is off (conftest): the Polygon strip is tried
    assert r.status_code == 200
    assert len(calls.strip) == 1
    assert calls.strip[0]["symbol"] == "NDX"


def test_index_ticker_symbol(qqq, calls):
    qqq.market.ticker = "I:NDX"
    r = _chain(qqq, tenors=[21])
    assert r.status_code == 200
    assert len(calls.strip) == 1
    assert calls.strip[0]["symbol"] == "NDX"


def test_refresh_flag_passed(qqq, calls):
    r = _chain(qqq, tenors=[21], refresh=True)
    assert r.status_code == 200
    assert calls.strip and calls.expiry
    assert all(c["refresh"] is True for c in calls.strip + calls.expiry)
