"""Strategy profile: per-leg and build-up profit/payoff lines, breakevens, max profit/loss,
HW4 presets and notes (tasks T31, D49, D50). Hand numbers from Derivatives HW4 (Hull ch. 11-12), multiplier 1."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options import book as bk
from backend.app.options import strategy as st

client = TestClient(app)


def C(K, prem, qty=1.0):
    return ("call", qty, K, prem)


def P(K, prem, qty=1.0):
    return ("put", qty, K, prem)


def U(entry, qty=1.0):
    return ("underlying", qty, None, entry)


# ---- pure functions: HW4 hand numbers ----
@pytest.mark.parametrize("name,legs,net,bes,mx,mn", [
    # 12.4 butterfly with calls 15 / 17.5 / 20, premiums 4 / 2 / 0.5
    ("12.4 butterfly calls", [C(15, 4), C(17.5, 2, -2), C(20, 0.5)], 0.5, [15.5, 19.5], 2.0, -0.5),
    # 12.23 butterfly with puts 55 / 60 / 65, premiums 3 / 5 / 8
    ("12.23 butterfly puts", [P(55, 3), P(60, 5, -2), P(65, 8)], 1.0, [56.0, 64.0], 4.0, -1.0),
    # 12.7 strangle: put 45 at 3, call 50 at 2
    ("12.7 strangle", [P(45, 3), C(50, 2)], 5.0, [40.0, 55.0], None, -5.0),
    # 12.12 straddle at 60: call 6, put 4
    ("12.12 straddle", [C(60, 6), P(60, 4)], 10.0, [50.0, 70.0], None, -10.0),
    # 12.10(a) bull spread with puts: long put 30 at 4, short put 35 at 7 (credit 3)
    ("12.10a bull put spread", [P(30, 4), P(35, 7, -1)], -3.0, [32.0], 3.0, -2.0),
    # 12.10(b) bear spread with puts: short put 30 at 4, long put 35 at 7 (debit 3)
    ("12.10b bear put spread", [P(30, 4, -1), P(35, 7)], 3.0, [32.0], 2.0, -3.0),
    # 12.2 bear spread with calls: short call K1 = 40 at 5, long call K2 = 45 at 2 (credit 3)
    ("12.2 bear call spread", [C(40, 5, -1), C(45, 2)], -3.0, [43.0], 3.0, -2.0),
    # 12.1 protective put: stock bought at 100, put 95 at 2
    ("12.1 protective put", [U(100), P(95, 2)], 2.0, [102.0], None, -7.0),
    # short straddle: unlimited loss, max profit = credit
    ("short straddle", [C(100, 3, -1), P(100, 2, -1)], -5.0, [95.0, 105.0], 5.0, None),
])
def test_hw4_numbers(name, legs, net, bes, mx, mn):
    assert st.net_premium(legs, 1.0) == pytest.approx(net), name
    assert st.breakevens(legs, 1.0) == pytest.approx(bes), name
    hi, lo = st.extremes(legs, 1.0)
    assert (hi is None) == (mx is None) and (lo is None) == (mn is None), name
    if mx is not None:
        assert hi == pytest.approx(mx), name
    if mn is not None:
        assert lo == pytest.approx(mn), name


def test_multiplier_scales_options_not_underlying():
    legs = [U(100, qty=100), P(95, 2)]           # 100 shares + 1 put contract
    assert st.net_premium(legs, 100.0) == pytest.approx(200.0)  # stock is not a premium
    assert st.breakevens(legs, 100.0) == pytest.approx([102.0])
    assert st.extremes(legs, 100.0) == (None, pytest.approx(-700.0))


def test_lines_butterfly_table_rows():
    """12.4 table: profit -0.5 below 15, S-15.5 on (15,17.5), 19.5-S on (17.5,20), -0.5 above 20."""
    legs = [C(15, 4), C(17.5, 2, -2), C(20, 0.5)]
    grid = np.array([10.0, 16.0, 17.5, 19.0, 25.0])
    payoff, profit = st.lines(legs, grid, 1.0)
    assert payoff.shape == profit.shape == (3, 5)
    np.testing.assert_allclose(profit.sum(axis=0), [-0.5, 0.5, 2.0, 0.5, -0.5])
    np.testing.assert_allclose(payoff.sum(axis=0), [0.0, 1.0, 2.5, 1.0, 0.0])
    np.testing.assert_allclose(profit[1], -2 * (np.maximum(grid - 17.5, 0) - 2))


def test_lines_underlying_payoff_is_value_profit_is_change():
    payoff, profit = st.lines([U(100, qty=2)], np.array([90.0, 110.0]), 100.0)
    np.testing.assert_allclose(payoff[0], [180.0, 220.0])
    np.testing.assert_allclose(profit[0], [-20.0, 20.0])


def test_breakeven_exactly_on_a_strike_listed_once():
    # long call 100 at 0 premium + short put 100 at 0: profit = S - 100, zero exactly at the strike
    assert st.breakevens([C(100, 0), P(100, 0, -1)], 1.0) == pytest.approx([100.0])


def test_no_breakeven_when_always_losing():
    # bull call spread paying at most 10 but costing 15
    assert st.breakevens([C(100, 15), C(110, 0, -1)], 1.0) == []


def test_grid_covers_range_and_every_strike():
    g = st.grid(100.0, 20.0, [70.0, 104.3, 150.0])
    assert g[0] <= 70.0 * 0.9 + 1e-9 and g[-1] >= 150.0 * 1.1 - 1e-9
    assert g[0] <= 80.0 and g[-1] >= 120.0
    for k in (70.0, 104.3, 150.0, 100.0):
        assert np.any(np.isclose(g, k))
    assert np.all(np.diff(g) > 0) and len(g) >= 201


# ---- presets (D49) ----
NEW = ["long_straddle", "long_strangle", "bull_put_spread", "bear_call_spread", "bear_put_spread",
       "butterfly_call", "butterfly_put"]


def test_preset_names_appended():
    assert bk.PRESET_NAMES == ["short_straddle", "long_call", "long_put", "protective_put", "covered_call",
                               "collar", "bull_call_spread", "short_strangle", "iron_condor"] + NEW


@pytest.mark.parametrize("name,legs", [
    ("long_straddle", [("call", 1, 100), ("put", 1, 100)]),
    ("long_strangle", [("put", 1, 95), ("call", 1, 105)]),
    ("bull_put_spread", [("put", 1, 95), ("put", -1, 105)]),
    ("bear_call_spread", [("call", -1, 95), ("call", 1, 105)]),
    ("bear_put_spread", [("put", 1, 105), ("put", -1, 95)]),
    ("butterfly_call", [("call", 1, 95), ("call", -2, 100), ("call", 1, 105)]),
    ("butterfly_put", [("put", 1, 95), ("put", -2, 100), ("put", 1, 105)]),
])
def test_new_preset_legs(name, legs):
    got = [(s.kind, s.qty, s.strike) for s in bk.preset_legs(name, 100.0)]
    assert got == [(k, float(q), float(s)) for k, q, s in legs]
    assert all(s.strike_mode == "pct" and s.tenor_days == 30 and s.style == "european" for s in bk.preset_legs(name, 100.0))


def test_preset_notes_cover_hw4_presets():
    assert set(bk.PRESET_NOTES) == set(NEW) | {"protective_put"}
    assert "put-call parity" in bk.PRESET_NOTES["protective_put"]
    assert all(isinstance(v, str) and 20 < len(v) < 300 for v in bk.PRESET_NOTES.values())


# ---- API ----
def test_meta_has_presets_and_notes():
    j = client.get("/api/v1/options/meta", params={"source": "class", "ticker": "USATECH"}).json()
    assert list(j["presets"]) == bk.PRESET_NAMES
    assert j["preset_notes"] == bk.PRESET_NOTES


def _greeks(legs, **kw):
    r = client.post("/api/v1/options/greeks", json={"book": {"legs": legs}, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_api_strategy_butterfly():
    legs = [{"kind": "call", "qty": 1, "strike": 95}, {"kind": "call", "qty": -2, "strike": 100},
            {"kind": "call", "qty": 1, "strike": 105}]
    j = _greeks(legs)
    s = j["strategy"]
    n = len(s["x"])
    assert n >= 201 and all(len(a) == n for k in ("legs_profit", "legs_payoff", "cum_profit", "cum_payoff")
                            for a in s[k])
    assert len(s["legs_profit"]) == len(s["cum_profit"]) == 3
    lp, cp = np.array(s["legs_profit"]), np.array(s["cum_profit"])
    np.testing.assert_allclose(cp[0], lp[0]); np.testing.assert_allclose(cp[1], lp[0] + lp[1])
    np.testing.assert_allclose(cp[2], lp.sum(axis=0))
    np.testing.assert_allclose(np.array(s["cum_payoff"])[2] - cp[2], s["net_premium"], atol=1e-6)
    # premiums are the per-leg model prices shown in the Greeks table
    prem = sum(l["price"] * q for l, q in zip(j["legs"], (1, -2, 1))) * 100
    assert s["net_premium"] == pytest.approx(prem, rel=1e-9)
    assert len(s["breakevens"]) == 2 and s["breakevens"][0] < j["spot"] < s["breakevens"][1]
    assert s["max_profit"] is not None and s["max_loss"] == pytest.approx(-s["net_premium"])
    # the total payoff at the middle strike is the butterfly's peak: 5% of spot per unit, x100
    i = int(np.argmin(np.abs(np.array(s["x"]) - j["spot"])))
    assert s["cum_payoff"][2][i] == pytest.approx(0.05 * j["spot"] * 100, rel=1e-6)


def test_api_strategy_empty_book():
    s = _greeks([])["strategy"]
    assert s["legs_profit"] == [] and s["cum_profit"] == [] and s["breakevens"] == []
    assert s["net_premium"] == 0.0


def test_api_strategy_with_underlying():
    s = _greeks([{"kind": "underlying", "qty": 100}, {"kind": "put", "qty": 1, "strike": 95}])["strategy"]
    assert s["max_profit"] is None and s["max_loss"] < 0 and len(s["breakevens"]) == 1


def test_api_mixed_expiries_warning():
    j = _greeks([{"kind": "call", "qty": 1, "tenor_days": 30}, {"kind": "call", "qty": -1, "tenor_days": 60}])
    assert "Legs expire on different dates; the expiry chart uses each leg's value at its own expiry" in j["warnings"]
    j = _greeks([{"kind": "call", "qty": 1}, {"kind": "put", "qty": 1}])
    assert not any("different dates" in w for w in j["warnings"])


# ---- entry prices (T74, D89, 02-pages.md §13) ----
_CALL_SPREAD = [{"kind": "call", "qty": 1, "strike": 100}, {"kind": "call", "qty": -1, "strike": 105}]


def test_strategy_uses_entry_price_when_set():
    base = _greeks(_CALL_SPREAD)
    legs = [dict(_CALL_SPREAD[0], entry_price=4.0, entry_source="ask"),
            dict(_CALL_SPREAD[1], entry_price=1.5, entry_source="bid")]
    j = _greeks(legs)
    s, b = j["strategy"], base["strategy"]
    assert s["net_premium"] == pytest.approx((4.0 - 1.5) * 100)
    assert s["net_premium"] != pytest.approx(b["net_premium"])
    assert s["breakevens"] != b["breakevens"]
    assert s["breakevens"][0] == pytest.approx(100 / 100 * j["spot"] + 2.5, rel=1e-9)
    assert s["max_profit"] == pytest.approx(5 * j["spot"] * 100 / 100 - 2.5 * 100)
    assert s["max_loss"] == pytest.approx(-250.0)
    # P&L base is the entry cost: today's P&L = model book value - entry cost
    i = int(np.argmin(np.abs(np.array(s["x"]) - j["spot"])))
    model_value = sum(l["price"] * q for l, q in zip(j["legs"], (1, -1))) * 100
    assert s["today"][i] == pytest.approx(model_value - 250.0, rel=1e-6, abs=1e-6)
    # Greeks stay on the model
    assert j["net"] == base["net"]
    assert [l["price"] for l in j["legs"]] == [l["price"] for l in base["legs"]]


def test_strategy_without_entry_prices_unchanged():
    j = _greeks(_CALL_SPREAD)
    s = j["strategy"]
    prem = sum(l["price"] * q for l, q in zip(j["legs"], (1, -1))) * 100
    assert s["net_premium"] == pytest.approx(prem, rel=1e-12)
    i = int(np.argmin(np.abs(np.array(s["x"]) - j["spot"])))
    assert s["today"][i] == pytest.approx(0.0, abs=1e-6)           # v - v0 at spot, no decay
    explicit = _greeks([dict(l, entry_price=None, entry_source=None) for l in _CALL_SPREAD])
    assert explicit["strategy"] == s
