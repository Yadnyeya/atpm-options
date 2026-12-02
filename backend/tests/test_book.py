from datetime import date, timedelta

import numpy as np
import pytest

from backend.app.options import book as bk
from backend.app.options.pricing import bs_greeks, bs_price, crr_price, intrinsic

D0 = date(2024, 3, 1)
KW = dict(mult=100.0, steps=200)


def spec(kind, qty, **kw):
    return bk.LegSpec(kind=kind, qty=qty, **kw)


def test_is_american_rules():
    assert bk.is_american("american", "index") is True
    assert bk.is_american("european", "stock") is False
    assert bk.is_american("auto", "stock") is True
    assert bk.is_american("auto", "index") is False
    with pytest.raises(ValueError, match="Unknown style: bermudan"):
        bk.is_american("bermudan", "index")


def test_open_legs_strikes_and_expiry():
    legs = bk.open_legs([spec("call", -1, strike=105), spec("put", 2, strike_mode="abs", strike=90, tenor_days=60),
                         spec("underlying", 100)], D0, 200.0, "index")
    c, p, u = legs
    assert c.K == pytest.approx(210.0) and c.expiry == D0 + timedelta(days=30) and c.american is False
    assert p.K == 90.0 and p.expiry == D0 + timedelta(days=60) and p.qty == 2
    assert u.K is None and u.expiry is None and u.american is False and u.kind == "underlying"
    assert c.spec.strike == 105


def test_open_legs_bad_kind_or_mode():
    with pytest.raises(ValueError):
        bk.open_legs([spec("future", 1)], D0, 100.0, "index")
    with pytest.raises(ValueError):
        bk.open_legs([spec("call", 1, strike_mode="delta")], D0, 100.0, "index")


def test_european_call_value_matches_bs():
    legs = bk.open_legs([spec("call", -2, strike=100)], D0, 100.0, "index")
    ev = bk.value_book(legs, 100.0, 0.2, 0.03, 0.01, D0, **KW)
    v = bs_price(100.0, 100.0, 30 / 365, 0.03, 0.2, 0.01, "C")[0]
    assert ev.value.shape == (1,)
    assert ev.value[0] == pytest.approx(-2 * 100 * v, rel=1e-12)
    assert ev.legs[0].price[0] == pytest.approx(v, rel=1e-12)


def test_net_greeks_scaled_with_underlying():
    legs = bk.open_legs([spec("call", 1, strike=100), spec("underlying", -30)], D0, 100.0, "index")
    ev = bk.value_book(legs, 100.0, 0.2, 0.03, 0.0, D0, **KW)
    g = bs_greeks(100.0, 100.0, 30 / 365, 0.03, 0.2, 0.0, "C")
    assert set(ev.net) == {"delta_units", "gamma", "theta", "vega", "rho"}
    assert ev.net["delta_units"][0] == pytest.approx(100 * g.delta[0] - 30, rel=1e-12)
    assert ev.net["gamma"][0] == pytest.approx(100 * g.gamma[0], rel=1e-12)
    assert ev.net["theta"][0] == pytest.approx(100 * g.theta[0], rel=1e-12)
    assert ev.net["vega"][0] == pytest.approx(100 * g.vega[0], rel=1e-12)
    assert ev.net["rho"][0] == pytest.approx(100 * g.rho[0], rel=1e-12)
    u = ev.legs[1]
    assert u.price[0] == 100.0 and u.delta[0] == 1.0 and u.gamma[0] == 0.0 and u.vega[0] == 0.0
    assert ev.value[0] == pytest.approx(100 * bs_price(100.0, 100.0, 30 / 365, 0.03, 0.2, 0.0, "C")[0] - 3000.0)


def test_value_book_vectorized_matches_loop():
    legs = bk.open_legs(bk.preset_legs("iron_condor", 100.0), D0, 100.0, "index")
    S = np.linspace(80, 120, 9)
    sig = np.linspace(0.1, 0.4, 9)
    ev = bk.value_book(legs, S, sig, 0.03, 0.0, D0, **KW)
    assert ev.value.shape == (9,)
    for i in range(9):
        one = bk.value_book(legs, S[i], sig[i], 0.03, 0.0, D0, **KW)
        assert ev.value[i] == pytest.approx(one.value[0], rel=1e-12, abs=1e-9)
        assert ev.net["delta_units"][i] == pytest.approx(one.net["delta_units"][0], rel=1e-12, abs=1e-9)


def test_greeks_false_price_only():
    legs = bk.open_legs(bk.preset_legs("short_straddle", 100.0), D0, 100.0, "index")
    full = bk.value_book(legs, [95.0, 105.0], 0.2, 0.03, 0.0, D0, **KW)
    fast = bk.value_book(legs, [95.0, 105.0], 0.2, 0.03, 0.0, D0, **KW, greeks=False)
    assert fast.legs == [] and fast.net == {}
    np.testing.assert_allclose(fast.value, full.value, rtol=1e-12)


def test_decay_years_shortens_expiry():
    legs = bk.open_legs([spec("put", 1)], D0, 100.0, "index")
    ev = bk.value_book(legs, 100.0, 0.2, 0.03, 0.0, D0, **KW, decay_years=10 / 365)
    v = bs_price(100.0, 100.0, 20 / 365, 0.03, 0.2, 0.0, "P")[0]
    assert ev.value[0] == pytest.approx(100 * v, rel=1e-10)


def test_expired_leg_is_intrinsic():
    legs = bk.open_legs([spec("call", 1)], D0, 100.0, "index")
    ev = bk.value_book(legs, 110.0, 0.2, 0.03, 0.0, D0 + timedelta(days=45), **KW)
    assert ev.value[0] == pytest.approx(100 * 10.0)
    assert ev.legs[0].delta[0] == 1.0


def test_empty_book():
    ev = bk.value_book([], [100.0, 101.0], 0.2, 0.03, 0.0, D0, **KW)
    np.testing.assert_array_equal(ev.value, [0.0, 0.0])
    assert ev.legs == [] and set(ev.net) == {"delta_units", "gamma", "theta", "vega", "rho"}
    assert all(np.all(v == 0) and v.shape == (2,) for v in ev.net.values())
    assert bk.value_book([], 100.0, 0.2, 0.03, 0.0, D0, **KW, greeks=False).net == {}


def test_preset_names_and_legs():
    assert bk.PRESET_NAMES == ["short_straddle", "long_call", "long_put", "protective_put", "covered_call",
                               "collar", "bull_call_spread", "short_strangle", "iron_condor",
                               "long_straddle", "long_strangle", "bull_put_spread", "bear_call_spread", "bear_put_spread", "butterfly_call", "butterfly_put"]
    exp = {
        "short_straddle": [("call", -1, 100), ("put", -1, 100)],
        "long_call": [("call", 1, 100)], "long_put": [("put", 1, 100)],
        "protective_put": [("underlying", 50, 100), ("put", 1, 95)],
        "covered_call": [("underlying", 50, 100), ("call", -1, 105)],
        "collar": [("underlying", 50, 100), ("put", 1, 95), ("call", -1, 105)],
        "bull_call_spread": [("call", 1, 100), ("call", -1, 105)],
        "short_strangle": [("call", -1, 105), ("put", -1, 95)],
        "iron_condor": [("put", -1, 95), ("put", 1, 90), ("call", -1, 105), ("call", 1, 110)],
    }
    for name, rows in exp.items():
        got = bk.preset_legs(name, 50.0)
        assert [(l.kind, l.qty) for l in got] == [(k, q) for k, q, _ in rows], name
        for l, (k, _, K) in zip(got, rows):
            if k != "underlying":
                assert (l.strike, l.strike_mode, l.tenor_days, l.style) == (K, "pct", 30, "european")


def test_unknown_preset():
    with pytest.raises(KeyError, match="Unknown preset: butterfly"):
        bk.preset_legs("butterfly", 100.0)


@pytest.mark.american
def test_american_leg_priced_by_tree():
    legs = bk.open_legs([spec("put", 1, strike=110, tenor_days=90, style="auto")], D0, 100.0, "stock")
    assert legs[0].american is True
    ev = bk.value_book(legs, 100.0, 0.25, 0.05, 0.0, D0, **KW)
    v = crr_price(100.0, 110.0, 90 / 365, 0.05, 0.25, 0.0, "P", steps=200, american=True)[0]
    assert ev.legs[0].price[0] == pytest.approx(v, rel=1e-10)
    assert ev.value[0] > 100 * bs_price(100.0, 110.0, 90 / 365, 0.05, 0.25, 0.0, "P")[0]


@pytest.mark.american
def test_american_greeks_false_matches_full():
    legs = bk.open_legs([spec("call", -1, style="auto"), spec("put", -1, style="auto")], D0, 100.0, "stock")
    full = bk.value_book(legs, [90.0, 100.0, 110.0], 0.3, 0.04, 0.01, D0, **KW)
    fast = bk.value_book(legs, [90.0, 100.0, 110.0], 0.3, 0.04, 0.01, D0, **KW, greeks=False)
    np.testing.assert_allclose(fast.value, full.value, rtol=1e-10)


def test_no_fastapi_imports():
    import inspect
    src = inspect.getsource(bk)
    assert "fastapi" not in src and "pydantic" not in src


def test_default_style_is_european():
    from backend.app.options.schemas import Leg
    assert bk.DEFAULT_STYLE == "european"
    assert Leg(kind="call", qty=1).style == "european"
    assert bk.LegSpec(kind="call", qty=1).style == "european"
    for name in bk.PRESET_NAMES:
        assert all(l.style == "european" for l in bk.preset_legs(name, 50.0)), name
