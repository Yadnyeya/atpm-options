"""T66 (D82, D81): the book is priced on the live Yahoo quote on the latest date; stale bars reload once per session.

No network: Yahoo is a FakeTicker (quote 254.12, session 2026-11-27 unless moved), Polygon bars are fakes.
"""
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.tests.test_chain_live import (  # noqa: F401  (fixtures and helpers shared with the chain tests)
    CLOSE, SPOT, _bar_feed, _bars, _chain, _dec1_session, _fail_yahoo, _yahoo_present, live, mk, yahoo)

client = TestClient(app)


def _post(path, live, *, as_of=None, **body):
    """POST a one-leg ATM call book (100%, 30 days) on the AMZN settings."""
    body["book"] = {"legs": [{"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100, "tenor_days": 30}],
                    "as_of": as_of}
    return client.post(f"/api/v1/options/{path}", json=dict(body, settings=live.settings.model_dump(mode="json")))


def test_book_uses_live_quote_price_on_latest_date(live):
    for path in ("greeks", "scenarios"):
        j = _post(path, live).json()
        assert j["spot"] == SPOT and j["spot_source"] == "live", path
    g = _post("greeks", live).json()
    assert g["legs"][0]["strike"] == SPOT
    assert g["spot"] != CLOSE
    v = _post("var", live)
    assert v.status_code == 200 and v.json()["spot_source"] == "live"


def test_book_days_count_from_quote_session(live):
    _dec1_session(live.ticker)
    j = _post("greeks", live).json()
    assert j["as_of"] == "2026-12-01"
    assert j["legs"][0]["expiry"] == "2026-12-31" and j["legs"][0]["days_left"] == 30
    assert j["spot_source"] == "live"


def test_book_uses_close_for_an_earlier_as_of(live):
    day = live.bars.index[-3]
    j = _post("greeks", live, as_of=day.date().isoformat()).json()
    assert j["as_of"] == day.date().isoformat()
    assert j["spot"] == live.bars.close.loc[day] and j["spot_source"] == "close"
    assert live.ticker.chain_reads == 0


def test_book_falls_back_to_close_without_quote(live, monkeypatch):
    _fail_yahoo(monkeypatch)
    r = _post("greeks", live)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["spot"] == CLOSE and j["spot_source"] == "close" and j["as_of"] == "2026-11-27"


def test_stale_bars_reloaded_once_per_session(live, monkeypatch):
    _dec1_session(live.ticker)
    seen = _bar_feed(monkeypatch, live.bars, live.bars)
    for _ in range(2):
        r = _chain(live.settings)
        assert r.status_code == 200, r.text
        assert "Price bars end 2026-11-27; the chain is from 2026-12-01" in r.json()["warnings"]
    assert seen.count(True) == 1
