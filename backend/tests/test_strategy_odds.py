"""Tests for P&L before expiry (today/later) and model odds (pop, expected_move) in /greeks,
the StrategyProfile additions (D55a, D59 · contract §5.4). Hand numbers from contract 02-pages.md §5.4.
Writing task: only these tests; the feature does not exist yet, so they must fail.
"""
import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options import pricing
from backend.app.options import strategy as st

client = TestClient(app)


# ---- helpers ----
def _phi(x):
    """Standard normal CDF."""
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _d(x, S, sigma, r, q, T):
    """d1 in Black-Scholes for spot x, current spot S."""
    return (math.log(x / S) - (r - q - sigma ** 2 / 2) * T) / (sigma * math.sqrt(T))


def _greeks(book_legs=None, **body):
    """POST /greeks on class data with default settings; book_legs=None uses the default preset."""
    if book_legs is None:
        meta = client.get(
            "/api/v1/options/meta", params={"source": "class", "ticker": "USATECH"}
        ).json()
        legs = meta["presets"][meta["default_preset"]]
    else:
        legs = book_legs
    r = client.post("/api/v1/options/greeks", json={"book": {"legs": legs}, **body})
    assert r.status_code == 200, r.text
    return r.json()


# ---- pure functions (S = 100, sigma = 0.2, r = 0.05, q = 0, T = 0.25, mult = 100) ----
def test_expected_move_formula():
    assert st.expected_move(100, 0.2, 0.25) == pytest.approx(10.0, abs=1e-12)


def test_pop_long_call_closed_form():
    legs = [("call", 1, 100, 5.0)]
    assert st.pop(legs, 100, 100, 0.2, 0.05, 0, 0.25) == pytest.approx(
        1 - _phi(_d(105, 100, 0.2, 0.05, 0, 0.25)), abs=1e-12
    )


def test_pop_short_straddle():
    legs = [("call", -1, 100, 5.0), ("put", -1, 100, 4.0)]
    assert st.pop(legs, 100, 100, 0.2, 0.05, 0, 0.25) == pytest.approx(
        _phi(_d(109, 100, 0.2, 0.05, 0, 0.25)) - _phi(_d(91, 100, 0.2, 0.05, 0, 0.25)),
        abs=1e-12,
    )


def test_pop_long_stock():
    legs = [("underlying", 100, None, 100.0)]
    assert st.pop(legs, 100, 100, 0.2, 0.05, 0, 0.25) == pytest.approx(
        1 - _phi(_d(100, 100, 0.2, 0.05, 0, 0.25)), abs=1e-12
    )


def test_pop_complement():
    books = [
        [("call", 1, 100, 5.0)],
        [("call", 1, 95, 8.0), ("call", -1, 105, 3.0)],
        [("call", -1, 100, 5.0), ("put", -1, 100, 4.0)],
        [("put", 1, 100, 4.0)],
    ]
    for legs in books:
        with_neg = [(kind, -qty, strike, prem) for (kind, qty, strike, prem) in legs]
        assert st.pop(legs, 100, 100, 0.2, 0.05, 0, 0.25) + st.pop(
            with_neg, 100, 100, 0.2, 0.05, 0, 0.25
        ) == pytest.approx(1.0, abs=1e-12)


# ---- through /greeks ----
def test_pop_bounds_all_presets():
    meta = client.get(
        "/api/v1/options/meta", params={"source": "class", "ticker": "USATECH"}
    ).json()
    for name in meta["presets"]:
        legs = meta["presets"][name]
        j = _greeks(legs)
        pop = j["strategy"]["pop"]
        assert pop is None or 0 <= pop <= 1


def test_today_zero_at_spot():
    j = _greeks()
    s = j["strategy"]
    x = np.array(s["x"])
    spot = j["spot"]
    i = int(np.argmin(np.abs(x - spot)))
    assert s["today"][i] == pytest.approx(0.0, abs=1e-6)
    assert len(s["today"]) == len(s["later"]) == len(s["x"])


def test_today_matches_pricer():
    legs = [{"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100, "tenor_days": 30}]
    j = _greeks(legs)
    s = j["strategy"]
    spot, sigma, rate, q = j["spot"], j["sigma"], j["rate"], j["q"]
    strike = j["legs"][0]["strike"]
    mult = 100.0  # settings.market.multiplier default
    P = lambda x: pricing.price_and_greeks(x, strike, 30 / 365, rate, sigma, q, "C", False, steps=200).price.item()
    x = np.array(s["x"])
    for i, xi in enumerate(x):
        assert s["today"][i] == pytest.approx(mult * (P(xi) - P(spot)), abs=1e-6)


def test_scenario_vol_shift():
    legs = [{"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100, "tenor_days": 30}]
    j = _greeks(legs, scenario_vol_pts=5)
    s = j["strategy"]
    spot, sigma, rate, q = j["spot"], j["sigma"], j["rate"], j["q"]
    strike = j["legs"][0]["strike"]
    mult = 100.0  # settings.market.multiplier default
    P = lambda sig: pricing.price_and_greeks(
        spot, strike, 30 / 365, rate, sig, q, "C", False, steps=200
    ).price.item()
    x = np.array(s["x"])
    i = int(np.flatnonzero(x == spot)[0])
    assert s["today"][i] == pytest.approx(mult * (P(sigma + 0.05) - P(sigma)), abs=1e-6)
    assert s["today"][i] > 0


def test_later_equals_expiry_profit():
    legs = [{"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100, "tenor_days": 30}]
    j = _greeks(legs, later_days=30)
    s = j["strategy"]
    np.testing.assert_allclose(np.array(s["later"]), np.array(s["cum_profit"])[-1], atol=1e-6)


def test_time_decay_sign():
    legs = [{"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100, "tenor_days": 30}]
    j = _greeks(legs, later_days=10)
    s = j["strategy"]
    x = np.array(s["x"])
    i = int(np.argmin(np.abs(x - j["spot"])))
    assert s["later"][i] < 0


def test_odds_fields():
    legs = [
        {"kind": "call", "qty": -1, "strike_mode": "pct", "strike": 100, "tenor_days": 30},
        {"kind": "put", "qty": -1, "strike_mode": "pct", "strike": 100, "tenor_days": 30},
    ]
    j = _greeks(legs)
    s = j["strategy"]
    spot, sigma, rate, q = j["spot"], j["sigma"], j["rate"], j["q"]
    bes = sorted(s["breakevens"])
    b1, b2 = bes[0], bes[1]
    T = 30 / 365
    assert s["horizon_days"] == 30
    assert s["expected_move"] == pytest.approx(spot * sigma * math.sqrt(T), abs=1e-9)
    assert s["expected_low"] == pytest.approx(spot - s["expected_move"], abs=1e-9)
    assert s["expected_high"] == pytest.approx(spot + s["expected_move"], abs=1e-9)
    assert s["pop"] == pytest.approx(_phi(_d(b2, spot, sigma, rate, q, T)) - _phi(_d(b1, spot, sigma, rate, q, T)), abs=1e-9)


def test_underlying_only_has_no_odds():
    legs = [{"kind": "underlying", "qty": 100}]
    j = _greeks(legs)
    s = j["strategy"]
    assert s["pop"] is None
    assert s["expected_move"] is None
    assert s["expected_low"] is None
    assert s["expected_high"] is None
    assert s["horizon_days"] is None
    x = np.array(s["x"])
    np.testing.assert_allclose(np.array(s["today"]), 100 * (x - j["spot"]), atol=1e-6)


def test_empty_book():
    j = _greeks([])
    s = j["strategy"]
    assert s["today"] == []
    assert s["later"] == []
    assert s["pop"] is None
    assert s["expected_move"] is None
    assert s["expected_low"] is None
    assert s["expected_high"] is None
    assert s["horizon_days"] is None


def test_mixed_expiry_warning():
    legs = [
        {"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100, "tenor_days": 30},
        {"kind": "call", "qty": -1, "strike_mode": "pct", "strike": 100, "tenor_days": 60},
    ]
    j = _greeks(legs)
    assert j["strategy"]["horizon_days"] == 30
    assert any("Odds use the nearest expiry" in w for w in j["warnings"])


def test_scenario_vol_bounds():
    legs = [{"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100, "tenor_days": 30}]
    r_hi = client.post("/api/v1/options/greeks", json={"book": {"legs": legs}, "scenario_vol_pts": 150})
    assert r_hi.status_code == 422
    r_lo = client.post("/api/v1/options/greeks", json={"book": {"legs": legs}, "scenario_vol_pts": -60})
    assert r_lo.status_code == 422
