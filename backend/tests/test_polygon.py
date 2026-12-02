"""Polygon client tests. No network: every client uses httpx.MockTransport."""
import json
from datetime import date
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest

from backend.app.options import polygon as pg

FIX = Path(__file__).parent / "fixtures"
P1 = json.loads((FIX / "polygon_aggs_aapl.json").read_text())
P2 = json.loads((FIX / "polygon_aggs_aapl_page2.json").read_text())
DIV = json.loads((FIX / "polygon_dividends_aapl.json").read_text())


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("POLYGON_API_KEY", "test-key")
    monkeypatch.setattr(pg.time, "sleep", lambda s: None)


class Recorder:
    """MockTransport handler that records requests and serves (status, json, headers) replies in order or by rule."""

    def __init__(self, route):
        self.route = route
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status, body, headers = self.route(request, len(self.requests))
        return httpx.Response(status, json=body, headers=headers or {})


def client_for(route):
    rec = Recorder(route)
    return httpx.Client(base_url="https://api.massive.com", transport=httpx.MockTransport(rec)), rec


def aggs_route(request, n):
    return (200, P2, None) if "cursor-page-2" in str(request.url) else (200, P1, None)


def test_parse_aggregates_to_ny_dates():
    c, _ = client_for(aggs_route)
    f = pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 5), client=c)
    assert list(f.columns) == ["open", "high", "low", "close", "volume"]
    assert f.index.name == "date"
    assert list(f.index) == list(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]))
    assert f.close.iloc[0] == 185.64 and f.open.iloc[-1] == 181.99


def test_late_evening_utc_maps_to_new_york_date():
    body = {"results": [{"t": 1704250800000, "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}]}   # 2024-01-03 03:00 UTC
    c, _ = client_for(lambda r, n: (200, body, None))
    f = pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 3), client=c)
    assert f.index[0] == pd.Timestamp("2024-01-02")


def test_volume_nan_when_missing():
    c, _ = client_for(aggs_route)
    f = pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 5), client=c)
    assert np.isnan(f.volume.iloc[-1]) and f.volume.iloc[0] == 82488700


def test_pagination_follows_next_url():
    c, rec = client_for(aggs_route)
    f = pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 5), client=c)
    assert len(f) == 4 and len(rec.requests) == 2
    assert str(rec.requests[1].url).startswith("https://api.massive.com/v2/aggs/ticker/AAPL/range/1/day/cursor-page-2")
    assert all(r.headers["Authorization"] == "Bearer test-key" for r in rec.requests)


def test_fetch_daily_requests_day_timespan():
    c, rec = client_for(aggs_route)
    pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 5), client=c)
    first = rec.requests[0]
    assert first.url.path == "/v2/aggs/ticker/AAPL/range/1/day/2024-01-02/2024-01-05"
    assert first.url.params["adjusted"] == "true" and first.url.params["sort"] == "asc"
    assert first.url.params["limit"] == "50000"


def test_cache_written_and_reused(tmp_path):
    c, rec = client_for(aggs_route)
    f1 = pg.load_or_fetch("AAPL", client=c, cache_dir=tmp_path, today=date(2024, 1, 10))
    assert (tmp_path / "AAPL_day.parquet").exists()
    assert rec.requests[0].url.path == "/v2/aggs/ticker/AAPL/range/1/day/2015-01-01/2024-01-10"
    n = len(rec.requests)
    f2 = pg.load_or_fetch("AAPL", client=c, cache_dir=tmp_path, today=date(2024, 1, 10))
    assert len(rec.requests) == n
    pd.testing.assert_frame_equal(f1, f2, check_freq=False)


def test_refresh_refetches(tmp_path):
    c, rec = client_for(aggs_route)
    pg.load_or_fetch("AAPL", client=c, cache_dir=tmp_path, today=date(2024, 1, 10))
    n = len(rec.requests)
    pg.load_or_fetch("AAPL", refresh=True, client=c, cache_dir=tmp_path, today=date(2024, 1, 10))
    assert len(rec.requests) > n


def test_empty_result_raises(tmp_path):
    c, _ = client_for(lambda r, n: (200, {"results": []}, None))
    with pytest.raises(RuntimeError, match="No daily bars for ZZZZ"):
        pg.load_or_fetch("ZZZZ", client=c, cache_dir=tmp_path, today=date(2024, 1, 10))


def test_missing_key_message(monkeypatch):
    monkeypatch.setenv("POLYGON_API_KEY", "  ")
    with pytest.raises(RuntimeError, match="POLYGON_API_KEY is not set in Project New/.env"):
        pg.api_key()


@pytest.mark.parametrize("status", [401, 403])
def test_403_message(status):
    c, _ = client_for(lambda r, n: (status, {"status": "NOT_AUTHORIZED"}, None))
    with pytest.raises(RuntimeError, match=rf"Your Polygon plan does not cover AAPL \({status}\)"):
        pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 5), client=c)


def test_other_error_message():
    c, _ = client_for(lambda r, n: (500, {}, None))
    with pytest.raises(RuntimeError, match="Polygon error 500 for AAPL"):
        pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 5), client=c)


def test_429_waits_and_retries(monkeypatch):
    waits = []
    monkeypatch.setattr(pg.time, "sleep", lambda s: waits.append(s))
    c, rec = client_for(lambda r, n: (429, {}, {"Retry-After": "3"}) if n == 1 else (429, {}, None) if n == 2 else aggs_route(r, n))
    f = pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 5), client=c)
    assert len(f) == 4 and waits == [3.0, 12.0]


def test_429_gives_up_after_three_retries():
    c, rec = client_for(lambda r, n: (429, {}, None))
    with pytest.raises(RuntimeError, match="Polygon rate limit for AAPL"):
        pg.fetch_daily("AAPL", date(2024, 1, 2), date(2024, 1, 5), client=c)
    assert len(rec.requests) == 4


def test_index_ticker_cache_name(tmp_path):
    assert pg.cache_path("I:NDX", tmp_path) == tmp_path / "I_NDX_day.parquet"
    assert pg.cache_path("QQQ").name == "QQQ_day.parquet"
    assert pg.cache_path("QQQ").parent == pg.CACHE_DIR


def test_dividend_yield_trailing_year():
    c, rec = client_for(lambda r, n: (200, DIV, None))
    y = pg.fetch_dividend_yield("AAPL", date(2024, 8, 20), 225.0, client=c)
    assert y == pytest.approx(0.98 / 225.0)
    assert rec.requests[0].url.path == "/stocks/v1/dividends"
    assert rec.requests[0].url.params["ticker"] == "AAPL"


def test_dividend_yield_window_edges():
    c, _ = client_for(lambda r, n: (200, DIV, None))
    assert pg.fetch_dividend_yield("AAPL", date(2024, 8, 11), 100.0, client=c) == pytest.approx(0.73 / 100.0)


def test_dividend_yield_none_cases():
    c, rec = client_for(lambda r, n: (200, {"results": []}, None))
    assert pg.fetch_dividend_yield("I:NDX", date(2024, 8, 20), 100.0, client=c) is None
    assert rec.requests == []
    assert pg.fetch_dividend_yield("QQQ", date(2024, 8, 20), 100.0, client=c) is None


def test_no_print_of_key():
    import inspect
    src = inspect.getsource(pg)
    assert "print(" not in src
    assert "fastapi" not in src and "pydantic" not in src


def _raising_client(errors):
    """Client whose handler raises errors[n-1] on request n (200 {"ok": 1} beyond the list)."""
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        if len(seen) <= len(errors):
            raise errors[len(seen) - 1]
        return httpx.Response(200, json={"ok": 1})

    return httpx.Client(base_url="https://api.massive.com", transport=httpx.MockTransport(handler)), seen


def test_transport_error_retried_once(monkeypatch):
    waits = []
    monkeypatch.setattr(pg.time, "sleep", lambda s: waits.append(s))
    c, seen = _raising_client([httpx.RemoteProtocolError("Server disconnected without sending a response")])
    assert pg._get_json(c, "/x", None, "AAPL") == {"ok": 1}
    assert len(seen) == 2 and waits == [1]


def test_transport_error_twice_raises_runtime_error():
    c, seen = _raising_client([httpx.ReadTimeout("slow"), httpx.ReadTimeout("slow")])
    with pytest.raises(RuntimeError, match="Polygon did not answer for AAPL"):
        pg._get_json(c, "/x", None, "AAPL")
    assert len(seen) == 2
