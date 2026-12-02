"""Tests for ``yahoo.atm_iv`` (task T57t, D76).

Fakes ``yahoo.fetch_expiries`` and ``yahoo.fetch_chain`` with monkeypatch (recording
the ticker and expiry they are called with). The real ``atm_iv`` is under test; it
does not exist yet, so these tests fail to run until it is built.

A fake chain is ``{"quote": {"price": spot, ...}, "contracts": [{"right": "call"|"put",
"strike": k, "iv": v}, ...]}``.
"""
from datetime import date

import pytest

from backend.app.options import yahoo
from backend.tests.conftest import pin_today


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    pin_today(monkeypatch, date(2026, 12, 1), yahoo)    # the fixture expiries below are dated around it


def _install(monkeypatch, expiries, quote_price, rows):
    """Patch fetch_expiries / fetch_chain; record the (ticker, expiry, trip) chain hit."""
    hits = {}

    def fake_expiries(ticker):
        hits["ticker"] = ticker
        return expiries

    def fake_chain(ticker, expiry, *, trip=True):
        hits["chain"] = (ticker, expiry, trip)
        return {"quote": {"price": quote_price}, "contracts": rows}

    monkeypatch.setattr(yahoo, "fetch_expiries", fake_expiries)
    monkeypatch.setattr(yahoo, "fetch_chain", fake_chain)
    return hits


def test_picks_expiry_nearest_30_days(monkeypatch):
    today = date(2026, 12, 1)
    expiries = [date(2026, 12, 3), date(2026, 12, 19), date(2026, 12, 31), date(2027, 1, 16)]
    rows = [
        {"right": "call", "strike": 95, "iv": 0.30},
        {"right": "call", "strike": 100, "iv": 0.30},
        {"right": "put", "strike": 100, "iv": 0.34},
        {"right": "put", "strike": 105, "iv": 0.31},
    ]
    hits = _install(monkeypatch, expiries, 100.0, rows)
    iv = yahoo.atm_iv("I:NDX", today=today)
    assert hits["chain"][0] == "I:NDX"
    assert hits["chain"][1] == date(2026, 12, 31)
    assert hits["chain"][2] is False
    assert iv == pytest.approx(0.32)


def test_skips_under_7_days_and_tie_takes_earlier(monkeypatch):
    expiries = [date(2026, 12, 5), date(2026, 12, 21), date(2027, 1, 10)]
    rows = [{"right": "call", "strike": 100, "iv": 0.30}, {"right": "put", "strike": 100, "iv": 0.34}]
    hits = _install(monkeypatch, expiries, 100.0, rows)
    iv = yahoo.atm_iv("QQQ", today=date(2026, 12, 1))
    assert hits["chain"][1] == date(2026, 12, 21)
    assert iv == pytest.approx(0.32)


def test_strike_tie_takes_lower(monkeypatch):
    expiries = [date(2027, 1, 16)]
    rows = [
        {"right": "call", "strike": 100, "iv": 0.30}, {"right": "put", "strike": 100, "iv": 0.30},
        {"right": "call", "strike": 105, "iv": 0.28}, {"right": "put", "strike": 105, "iv": 0.28},
    ]
    hits = _install(monkeypatch, expiries, 102.5, rows)
    iv = yahoo.atm_iv("QQQ")
    assert hits["chain"][1] == date(2027, 1, 16)
    assert iv == pytest.approx(0.30)


def test_one_side_only(monkeypatch):
    expiries = [date(2027, 1, 16)]
    rows = [{"right": "call", "strike": 100, "iv": 0.28}, {"right": "put", "strike": 100}]
    _install(monkeypatch, expiries, 100.0, rows)
    iv = yahoo.atm_iv("QQQ")
    assert iv == pytest.approx(0.28)


def test_none_when_expiries_raise(monkeypatch):
    def boom(ticker):
        raise RuntimeError("Yahoo has no listed options")

    monkeypatch.setattr(yahoo, "fetch_expiries", boom)
    assert yahoo.atm_iv("QQQ") is None


def test_none_when_no_expiry_seven_days(monkeypatch):
    expiries = [date(2026, 12, 2), date(2026, 12, 4)]
    _install(monkeypatch, expiries, 100.0, [])
    assert yahoo.atm_iv("QQQ") is None


def test_none_when_no_iv_at_strike(monkeypatch):
    expiries = [date(2027, 1, 16)]
    rows = [{"right": "call", "strike": 95, "iv": 0.30}, {"right": "put", "strike": 95, "iv": 0.30},
            {"right": "call", "strike": 100, "iv": None}, {"right": "put", "strike": 100, "iv": None}]
    _install(monkeypatch, expiries, 100.0, rows)
    assert yahoo.atm_iv("QQQ") is None


def test_none_when_iv_too_high(monkeypatch):
    expiries = [date(2027, 1, 16)]
    rows = [{"right": "call", "strike": 100, "iv": 4.0}, {"right": "put", "strike": 100, "iv": 4.0}]
    _install(monkeypatch, expiries, 100.0, rows)
    assert yahoo.atm_iv("QQQ") is None


def test_none_when_iv_too_low(monkeypatch):
    expiries = [date(2027, 1, 16)]
    rows = [{"right": "call", "strike": 100, "iv": 0.005}, {"right": "put", "strike": 100, "iv": 0.005}]
    _install(monkeypatch, expiries, 100.0, rows)
    assert yahoo.atm_iv("QQQ") is None
