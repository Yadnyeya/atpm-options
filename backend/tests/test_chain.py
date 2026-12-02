"""Tests for the chain ladder and ``/chain`` endpoint (task T36t).

The feature ``backend/app/options/chain.py`` and ``POST /api/v1/options/chain``
do not exist yet, so every test in this file fails or fails to import.
"""
import math
import time

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pandas.tseries.offsets import BDay

from backend.app.main import app
from backend.app.options import market as mk
from backend.app.options import polygon as pg
from backend.app.options import pricing
from backend.app.options.schemas import Settings

client = TestClient(app)


def _chain(settings=None, **body):
    """POST /chain with settings (default) plus any body overrides."""
    body.setdefault("settings", (settings or Settings()).model_dump(mode="json"))
    return client.post("/api/v1/options/chain", json=body)


def _greeks_leg(settings, as_of, kind, moneyness_pct, tenor_days):
    """One-leg /greeks leg: pct strike, qty 1, european style, returns legs[0]."""
    body = {
        "settings": (settings or Settings()).model_dump(mode="json"),
        "book": {
            "legs": [{
                "kind": kind, "qty": 1, "strike_mode": "pct",
                "strike": moneyness_pct, "tenor_days": tenor_days, "style": "european",
            }],
            "as_of": as_of,
        },
    }
    r = client.post("/api/v1/options/greeks", json=body)
    assert r.status_code == 200
    return r.json()["legs"][0]


@pytest.fixture
def stock(monkeypatch):
    """Fake QQQ polygon frame ending 2026-11-27 at 650.99; chain forced to model.

    Seeds the market cache with closes ending 650.99 and FRED VXNCLS/DGS3MO,
    patches ``fetch_chain_strip`` to raise RuntimeError("offline") so no test can
    reach the network, and clears the market cache before and after.
    """
    n = 300
    idx = pd.bdate_range(end="2026-11-27", periods=n, name="date")
    rng = np.random.default_rng(1)
    log_returns = rng.standard_normal(n)
    log_returns[0] = np.nan
    close = np.exp(np.nancumsum(log_returns))
    close = close * (650.99 / close[-1])
    bars = pd.DataFrame(
        {"open": close, "high": close, "low": close, "close": close, "volume": 1.0},
        index=idx,
    )

    def _offline(*args, **kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(pg, "fetch_chain_strip", _offline, raising=False)
    monkeypatch.setattr(mk.polygon, "load_or_fetch", lambda t, refresh=False, **kw: bars)
    monkeypatch.setattr(mk.fred, "load",
                        lambda name: pd.Series(4.34 if name == "DGS3MO" else 38.5,
                                               index=pd.bdate_range("2025-01-01", "2026-12-31")))
    mk.clear_cache()
    try:
        settings = Settings()
        settings.market.source = "polygon"
        settings.market.ticker = "QQQ"
        yield settings
    finally:
        mk.clear_cache()


# ---- ladder helpers (test_nice_step_values, test_ladder_values) ----
def test_nice_step_values():
    from backend.app.options import chain
    assert chain.nice_step(11.16) == 20
    assert chain.nice_step(7.81) == 10
    assert chain.nice_step(272.1) == 500
    assert chain.nice_step(0.3) == 0.5
    assert chain.nice_step(2.5) == 2.5
    assert chain.nice_step(1.0) == 1.0


def test_ladder_values():
    from backend.app.options import chain
    assert list(chain.ladder(650.99, 12, 21)) == list(range(580, 721, 10))
    assert list(chain.ladder(22679.01, 12, 21)) == list(range(20000, 25001, 500))


# ---- default chain ----
def test_chain_default_class(monkeypatch):
    """Class source on its latest date: Yahoo is off (conftest), the faked Polygon chain raises: model prices."""
    def boom(*a, **k):
        raise RuntimeError("Polygon is off in tests")

    monkeypatch.setattr(pg, "fetch_chain_strip", boom, raising=False)
    monkeypatch.setattr(pg, "fetch_chain_expiry", boom, raising=False)
    r = _chain()
    assert r.status_code == 200
    j = r.json()
    assert j["source"] == "model"
    assert j["provider"] is None
    assert j["note"] == "Market chain unavailable: Polygon is off in tests. Prices come from the model."
    assert j["american"] is False
    assert j["market_session"] is None
    assert j["term_structure"] == []
    assert [e["tenor_days"] for e in j["expiries"]] == [7, 30, 60, 90]
    assert j["tenor_days"] == 30
    assert j["expiry"] == (pd.Timestamp(j["as_of"]) + pd.Timedelta(days=30)).date().isoformat()
    strikes = [r["strike"] for r in j["rows"]]
    assert strikes == sorted(strikes)
    atm = [r for r in j["rows"] if r["atm"]]
    assert len(atm) == 1
    assert atm[0]["strike"] == min(j["rows"], key=lambda r: abs(r["strike"] - j["spot"]))["strike"]
    for r in j["rows"]:
        for side in ("call", "put"):
            q = r[side]
            assert q["market"] is None and q["iv"] is None
            assert q["volume"] is None and q["open_interest"] is None
        assert abs(r["moneyness_pct"] - 100 * r["strike"] / j["spot"]) < 1e-9


# ---- model quotes agree with /greeks ----
def test_chain_matches_greeks_european():
    j = _chain(Settings()).json()
    rows = j["rows"]
    check = [rows[0], next(r for r in rows if r["atm"]), rows[-1]]
    for row in check:
        for kind in ("call", "put"):
            leg = _greeks_leg(Settings(), None, kind, row["moneyness_pct"], j["tenor_days"])
            assert leg["strike"] == pytest.approx(row["strike"], abs=1e-9)
            assert abs(leg["price"] - row[kind]["model"]) < 1e-9
            for name in ("delta", "gamma", "theta", "vega", "rho"):
                assert abs(leg[name] - row[kind][name]) < 1e-9, name


def test_chain_model_is_european_by_default(stock):
    assert _chain(stock).json()["american"] is False


def test_chain_matches_greeks_stock(stock):
    j = _chain(stock).json()
    assert j["american"] is False
    rows = j["rows"]
    check = [rows[0], next(r for r in rows if r["atm"]), rows[-1]]
    for row in check:
        for kind in ("call", "put"):
            leg = _greeks_leg(stock, None, kind, row["moneyness_pct"], j["tenor_days"])
            assert leg["strike"] == pytest.approx(row["strike"], abs=1e-9)
            assert abs(leg["price"] - row[kind]["model"]) < 1e-9
            for name in ("delta", "gamma", "theta", "vega", "rho"):
                assert abs(leg[name] - row[kind][name]) < 1e-9, name


# ---- invariants ----
def test_put_call_parity_european():
    j = _chain().json()
    spot, rate, q = j["spot"], j["rate"], j["q"]
    T = j["tenor_days"] / 365
    for r in j["rows"]:
        lhs = r["call"]["model"] - r["put"]["model"]
        rhs = spot * math.exp(-q * T) - r["strike"] * math.exp(-rate * T)
        assert abs(lhs - rhs) < 1e-6


def test_monotone_in_strike():
    j = _chain().json()
    strikes, call_models, put_models = [], [], []
    for r in j["rows"]:
        strikes.append(r["strike"])
        call_models.append(r["call"]["model"])
        put_models.append(r["put"]["model"])
    assert strikes == sorted(strikes)
    assert all(call_models[i] >= call_models[i + 1] for i in range(len(call_models) - 1))
    assert all(put_models[i] <= put_models[i + 1] for i in range(len(put_models) - 1))
    for r in j["rows"]:
        assert 0 <= r["call"]["delta"] <= 1
        assert -1 <= r["put"]["delta"] <= 0


def test_chain_model_is_black_scholes(stock):
    j = _chain(stock).json()
    spot, rate, q, sigma = j["spot"], j["rate"], j["q"], j["sigma"]
    T = j["tenor_days"] / 365
    for r in j["rows"]:
        for side, right in (("call", "C"), ("put", "P")):
            euro = pricing.bs_price(spot, r["strike"], T, rate, sigma, q, right)[0]
            assert abs(r[side]["model"] - euro) < 1e-9


# ---- request handling ----
def test_expiry_selection(stock):
    as_of = "2026-11-27"
    j = _chain(stock, as_of=as_of, expiry=(pd.Timestamp(as_of) + pd.Timedelta(days=60)).date().isoformat()).json()
    assert j["tenor_days"] == 60
    r = _chain(stock, as_of=as_of, expiry=(pd.Timestamp(as_of) + pd.Timedelta(days=61)).date().isoformat())
    assert r.status_code == 200                     # latest date on a real ticker: an unoffered expiry gives the default
    assert r.json()["tenor_days"] == 30
    past = "2026-11-20"                             # a past date never tries Yahoo: the 400 stays
    r = _chain(stock, as_of=past, expiry=(pd.Timestamp(past) + pd.Timedelta(days=61)).date().isoformat())
    assert r.status_code == 400
    assert "Expiry must be one of" in r.json()["detail"]


def test_tenors_dedup_sorted(stock):
    j = _chain(stock, tenors=[60, 7, 7]).json()
    assert [e["tenor_days"] for e in j["expiries"]] == [7, 60]
    assert j["tenor_days"] == 7


def test_validation_errors():
    assert _chain(width_pct=0).status_code == 422
    assert _chain(max_strikes=4).status_code == 422
    assert _chain(tenors=[]).status_code == 422


def test_past_as_of_note(stock):
    as_of = (pd.Timestamp("2026-11-27") - BDay(30)).date().isoformat()
    j = _chain(stock, as_of=as_of).json()
    assert j["source"] == "model"
    assert "latest session only" in j["note"]
    assert j["as_of"] == as_of


def test_chain_speed(stock):
    start = time.perf_counter()
    r = _chain(stock)
    assert time.perf_counter() - start < 2
    assert r.status_code == 200
