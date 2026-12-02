"""Service layer tests for /meta and /greeks (task T09, D38-D40)."""
from datetime import date

import numpy as np
import pytest

from backend.app.options import service as sv
from backend.app.options import yahoo
from backend.app.options.market import load_market
from backend.app.options.pricing import bs_greeks, bs_price, crr_price
from backend.app.options.schemas import Book, GreeksRequest, Leg, Settings


@pytest.fixture(scope="module")
def frame():
    return load_market("class", "USATECH")


def req(legs, **kw):
    settings = kw.pop("settings", Settings())
    as_of = kw.pop("as_of", None)
    return GreeksRequest(settings=settings, book=Book(legs=legs, as_of=as_of), **kw)


STRADDLE = [Leg(kind="call", qty=-1), Leg(kind="put", qty=-1)]


def test_resolve_as_of(frame):
    assert sv.resolve_as_of(frame, None) == (date(2025, 6, 30), [])
    assert sv.resolve_as_of(frame, date(2024, 7, 3)) == (date(2024, 7, 3), [])
    d, w = sv.resolve_as_of(frame, date(2024, 7, 4))
    assert d == date(2024, 7, 3) and w == ["2024-07-04 is not a trading day; using 2024-07-03"]
    with pytest.raises(sv.DomainError, match="As-of date must be between 2020-07-01 and 2025-06-30"):
        sv.resolve_as_of(frame, date(2026, 1, 2))


def test_market_inputs_defaults(frame):
    mi = sv.market_inputs(Settings(), None)
    assert mi.as_of == date(2025, 6, 30) and mi.kind == "index"
    assert mi.S == pytest.approx(frame.close.iloc[-1]) and mi.vol == pytest.approx(frame.vxn.iloc[-1])
    assert mi.r == pytest.approx(frame.rate.iloc[-1]) and mi.warnings == []


def test_market_inputs_manual_rate_and_shift():
    s = Settings()
    s.market.rate_mode, s.market.rate_manual, s.vol.shift_pts = "manual", 0.0123, 5.0
    mi = sv.market_inputs(s, None)
    assert mi.r == 0.0123 and mi.vol == pytest.approx(0.1956 + 0.05, abs=1e-4)


def test_market_inputs_no_vol_on_day(frame):
    s = Settings()
    s.vol.source = "realized"
    with pytest.raises(sv.DomainError, match=f"No realized vol on 2020-07-10; the first valid day is {frame.index[20].date()}"):
        sv.market_inputs(s, date(2020, 7, 10))


def test_greeks_short_straddle_numbers(frame):
    out = sv.greeks(req(STRADDLE))
    S, sig, r, q = out.spot, out.sigma, out.rate, out.q
    assert (S, sig, r, q) == (pytest.approx(frame.close.iloc[-1]), pytest.approx(0.1956), pytest.approx(frame.rate.iloc[-1]), 0.007)
    c = out.legs[0]
    g = bs_greeks(S, S, 30 / 365, r, sig, q, "C")
    assert c.style == "european" and c.strike == pytest.approx(S) and c.days_left == 30
    assert c.price == pytest.approx(g.price[0]) and c.delta == pytest.approx(g.delta[0])
    assert c.european_price is None and c.early_exercise_premium is None
    assert c.value_usd == pytest.approx(-100 * g.price[0])
    assert c.delta_units == pytest.approx(-100 * g.delta[0])
    assert c.delta_usd == pytest.approx(-100 * g.delta[0] * S)
    assert c.gamma_usd_1pct == pytest.approx(-100 * g.gamma[0] * S**2 / 100)
    assert c.theta_usd == pytest.approx(-100 * g.theta[0])
    assert c.vega_usd_1pt == pytest.approx(-100 * g.vega[0] / 100)
    assert c.rho_usd_1pct == pytest.approx(-100 * g.rho[0] / 100)
    n = out.net
    assert n.delta_units == pytest.approx(out.legs[0].delta_units + out.legs[1].delta_units)
    assert n.theta_usd == pytest.approx(out.legs[0].theta_usd + out.legs[1].theta_usd)
    assert n.gamma_usd_1pct == pytest.approx(n.gamma * S**2 / 100)
    assert out.warnings == []


def test_greeks_curves_shape():
    out = sv.greeks(req(STRADDLE, greek="theta", later_days=10, spot_range_pct=30))
    x = np.array(out.greek_vs_spot.x)
    assert len(x) == 101 and x[0] == pytest.approx(out.spot * 0.7) and x[-1] == pytest.approx(out.spot * 1.3)
    assert set(out.greek_vs_spot.series) == {"today", "later"}
    assert out.greek_vs_spot.series["today"][50] == pytest.approx(out.net.theta_usd)
    assert out.greek_vs_spot.series["later"] != out.greek_vs_spot.series["today"]
    assert set(out.payoff.series) == {"expiry", "today"} and len(out.payoff.x) == 101
    assert out.payoff.series["today"][50] == pytest.approx(out.net.value_usd)
    K = out.legs[0].strike
    exp = -100 * (np.maximum(x - K, 0) + np.maximum(K - x, 0))
    np.testing.assert_allclose(out.payoff.series["expiry"], exp, rtol=1e-9)
    assert out.greek_vs_days.x == list(range(1, 31))
    assert set(out.greek_vs_days.series) == {"value"} and len(out.greek_vs_days.series["value"]) == 30


def test_greek_vs_spot_units_follow_net(frame):
    for greek, field, scale in [("delta", "delta_units", 1), ("vega", "vega_usd_1pt", 1), ("rho", "rho_usd_1pct", 1)]:
        out = sv.greeks(req(STRADDLE, greek=greek))
        assert out.greek_vs_spot.series["today"][50] == pytest.approx(getattr(out.net, field) * scale)
    out = sv.greeks(req(STRADDLE, greek="gamma"))
    assert out.greek_vs_spot.series["today"][50] == pytest.approx(out.net.gamma_usd_1pct)


def test_greek_vs_days_per_unit(frame):
    out = sv.greeks(req(STRADDLE, greek="delta", leg_index=1))
    S, sig, r, q = out.spot, out.sigma, out.rate, out.q
    g = bs_greeks(S, S, 30 / 365, r, sig, q, "P")
    assert out.greek_vs_days.series["value"][-1] == pytest.approx(g.delta[0])


def test_leg_index_on_underlying_gives_empty_curve():
    legs = [Leg(kind="underlying", qty=100), Leg(kind="put", qty=1, strike=95)]
    out = sv.greeks(req(legs, leg_index=0))
    assert out.greek_vs_days.x == [] and out.greek_vs_days.series == {"value": []}
    assert out.warnings == ["Leg 0 is not an option leg; no days curve"]
    u = out.legs[0]
    assert u.style is None and u.strike is None and u.expiry is None and u.days_left is None
    assert u.delta_units == 100 and u.value_usd == pytest.approx(100 * out.spot) and u.theta_usd == 0
    out2 = sv.greeks(req(legs, leg_index=7))
    assert out2.warnings == ["Leg 7 is not an option leg; no days curve"]


def test_empty_book():
    out = sv.greeks(req([]))
    assert out.legs == [] and out.net.value_usd == 0 and out.net.delta_units == 0
    assert len(out.greek_vs_spot.x) == 101 and all(v == 0 for v in out.greek_vs_spot.series["today"])
    assert out.greek_vs_days.x == [] and out.warnings == []


def test_as_of_non_trading_day_warning():
    out = sv.greeks(req(STRADDLE, as_of=date(2024, 7, 4)))
    assert out.as_of == date(2024, 7, 3)
    assert out.warnings == ["2024-07-04 is not a trading day; using 2024-07-03"]


@pytest.mark.american
def test_american_leg_has_premium():
    out = sv.greeks(req([Leg(kind="put", qty=1, strike=110, style="american", tenor_days=90)]))
    p = out.legs[0]
    assert p.style == "american"
    assert p.european_price == pytest.approx(crr_price(out.spot, p.strike, 90 / 365, out.rate, out.sigma, out.q, "P", steps=200, american=False)[0])  # D43
    assert p.early_exercise_premium == pytest.approx(p.price - p.european_price) and p.early_exercise_premium > 0


def test_meta_class():
    m = sv.meta("class", "USATECH")
    assert (m.first_date, m.last_date) == (date(2020, 7, 1), date(2025, 6, 30))
    assert m.underlying_kind == "index" and m.default_preset == "long_call"
    assert list(m.presets) == ["short_straddle", "long_call", "long_put", "protective_put", "covered_call", "collar",
                               "bull_call_spread", "short_strangle", "iron_condor",
                               "long_straddle", "long_strangle", "bull_put_spread", "bear_call_spread", "bear_put_spread", "butterfly_call", "butterfly_put"]
    assert m.presets["covered_call"][0].kind == "underlying" and m.presets["covered_call"][0].qty == 100
    assert m.defaults.replay.start == date(2023, 6, 30)   # D101: 2 years before the last day
    assert m.defaults == Settings(replay={"start": date(2023, 6, 30)})
    assert [s.name for s in m.stress_defaults][0] == "Dot-com crash (VIX)" and [s.name for s in m.stress_defaults][-1] == "Custom" and len(m.stress_defaults) == 11   # D106


@pytest.mark.american
def test_early_exercise_premium_never_negative():
    """D43: premium compares the American and European prices from the same tree."""
    legs = [Leg(kind="call", qty=1, style="american"), Leg(kind="put", qty=1, style="american"),
            Leg(kind="call", qty=1, strike=90, style="american", tenor_days=10)]
    for steps in (50, 200, 333):
        s = Settings()
        s.pricing.tree_steps = steps
        for lg in sv.greeks(req(legs, settings=s)).legs:
            assert lg.early_exercise_premium >= 0.0


def test_meta_default_implied(monkeypatch):
    def fake_atm_iv(ticker, *, today=None):
        fake_atm_iv.called_with = ticker
        return 0.28341

    monkeypatch.setattr(yahoo, "atm_iv", fake_atm_iv, raising=False)
    m = sv.meta("class", "USATECH")
    assert fake_atm_iv.called_with == "I:NDX"
    assert m.defaults.vol.source == "implied"
    assert m.defaults.vol.implied == 0.2834
    assert m.implied_vol == 0.2834


def test_meta_falls_back_without_chain(monkeypatch):
    monkeypatch.setattr(yahoo, "atm_iv", lambda *a, **k: None, raising=False)
    m = sv.meta("class", "USATECH")
    assert m.defaults.vol.source == "vxn"
    assert m.defaults.vol.implied is None
    assert m.implied_vol is None
