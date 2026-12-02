"""T84 (D98, 02-pages §14.7): each option leg keeps its vol ratio (chain iv today ÷ base vol today) through the backtest.

No network: Yahoo is the FakeTicker of the chain tests (AMZN: call 255 on 2026-12-24 has iv 0.435919, other calls 0.40,
puts 0.42, vol source "vxn" = 0.385 constant); the replay tests fake the Yahoo lookup itself.
"""
from datetime import date

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options import chain as ch
from backend.app.options import market, pricing
from backend.app.options import service as sv
from backend.app.options.book import LegSpec, open_legs, value_book
from backend.app.options.pricing import bs_price
from backend.app.options.schemas import Book, Leg, RunRequest, Settings
from backend.tests.conftest import make_gbm_frame, pin_today
from backend.tests.test_chain_live import (  # noqa: F401  (fixtures shared with the chain tests)
    _fail_yahoo, _yahoo_present, live, yahoo)
from backend.tests.test_hedge import run

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    pin_today(monkeypatch, date(2026, 12, 1), ch, sv)    # the `live` chain expires 2026-12-24 / 2027-01-15


BASE = 0.385   # the "vxn" base vol of the `live` fixture (FRED VXNCLS 38.5)
IV_255C = 0.435919


def _greeks(live, legs, *, settings=None, as_of=None):
    body = {"book": {"legs": legs, "as_of": as_of},
            "settings": (settings or live.settings).model_dump(mode="json")}
    r = client.post("/api/v1/options/greeks", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _call(strike=255, kind="call"):
    return {"kind": kind, "qty": 1, "strike_mode": "abs", "strike": strike, "tenor_days": 30}


def test_vol_ratio_from_chain_iv_over_base(live):
    j = _greeks(live, [_call(255), _call(255, "put"), _call(256.5), {"kind": "underlying", "qty": 100}])
    assert j["vol_base"] == "VXN"
    call, put, unlisted, under = j["legs"]
    assert call["iv_today"] == IV_255C and call["vol_ratio_source"] == "chain"
    assert call["vol_ratio"] == IV_255C / j["sigma"] and abs(call["vol_ratio"] - IV_255C / BASE) < 1e-9
    assert put["iv_today"] == 0.41 and abs(put["vol_ratio"] - 0.41 / BASE) < 1e-9
    assert unlisted["iv_today"] in (0.40, IV_255C)    # 256.5 is not listed: the nearest listed strike's iv
    assert under["vol_ratio"] == 1.0 and under["vol_ratio_source"] == "none" and under["iv_today"] is None


def test_vol_ratio_clamped(live, monkeypatch):
    for iv, want in ((0.9, 2.0), (0.05, 0.5), (0.5, 0.5 / BASE)):
        monkeypatch.setattr(ch, "contract_iv", lambda *a, iv=iv: iv)
        leg = _greeks(live, [_call()])["legs"][0]
        assert leg["iv_today"] == iv and abs(leg["vol_ratio"] - want) < 1e-9 and leg["vol_ratio_source"] == "chain"


def test_vol_ratio_one_without_quote_or_manual(live, monkeypatch):
    def assert_none(j):
        for leg in j["legs"]:
            assert leg["vol_ratio"] == 1.0 and leg["vol_ratio_source"] == "none" and leg["iv_today"] is None

    real = ch.contract_iv
    manual = live.settings.model_copy(deep=True)
    manual.vol.source = "manual"
    assert_none(_greeks(live, [_call()], settings=manual))                         # manual vol
    assert_none(_greeks(live, [_call()], as_of=live.bars.index[-3].date().isoformat()))   # past as-of
    monkeypatch.setattr(ch, "contract_iv", lambda *a: None)                        # contract without an iv
    assert_none(_greeks(live, [_call()]))
    monkeypatch.setattr(ch, "contract_iv", real)
    yahoo.reset()
    _fail_yahoo(monkeypatch)                                                       # Yahoo down: the request still answers
    assert_none(_greeks(live, [_call()]))


def test_replay_prices_leg_at_ratio_times_base():
    f = make_gbm_frame(60, seed=2)
    f["vxn"] = np.linspace(0.20, 0.30, len(f))
    sp = LegSpec("call", 1, strike_mode="abs", strike=100.0, tenor_days=30, vol_ratio=1.25)
    out = run(f, specs=[sp], at_expiry="roll", s_asof=100.0, option_pct=0.0, hedge_bp=0.0)
    base = dict(zip((d.date() for d in f.index), f.vxn))
    rows = [t for t in out.hedged.trades if t["kind"] == "call"]
    assert len(rows) >= 3 and {t["action"] for t in rows} >= {"Buy option", "Settle option"}
    for t in rows:
        assert abs(t["vol"] - 1.25 * base[t["date"]]) < 1e-12
    buy = next(t for t in rows if t["action"] == "Buy option")
    T = (buy["expiry"] - buy["date"]).days / 365.0
    r = float(f.rate.loc[str(buy["date"])])
    assert abs(buy["price"] - bs_price(buy["spot"], buy["strike"], T, r, 1.25 * base[buy["date"]], 0.0, "C")[0]) < 1e-9
    flat = run(f, specs=[LegSpec("call", 1, strike_mode="abs", strike=100.0, tenor_days=30)], at_expiry="roll",
               s_asof=100.0, option_pct=0.0, hedge_bp=0.0)
    assert out.hedged.trades[0]["price"] > flat.hedged.trades[0]["price"]          # the higher vol costs more
    assert abs(flat.hedged.trades[0]["vol"] - base[f.index[0].date()]) < 1e-12    # ratio 1.0 changes nothing


def test_value_book_default_ratio_is_flat():
    spec = LegSpec("call", 1, strike_mode="abs", strike=100.0)
    d = date(2026, 1, 5)
    kw = dict(mult=100.0, steps=50)
    flat = value_book(open_legs([spec], d, 100.0, "index"), 100.0, 0.3, 0.03, 0.0, d, **kw)
    scaled = value_book(open_legs([LegSpec("call", 1, strike_mode="abs", strike=100.0, vol_ratio=2.0)], d, 100.0, "index"),
                        100.0, 0.15, 0.03, 0.0, d, **kw)
    assert flat.value[0] == scaled.value[0]            # 2.0 x 15% is priced as 30%
    assert abs(scaled.net["vega"][0] - 2.0 * flat.net["vega"][0]) < 1e-9   # net vega is per point of the base vol


def test_replay_service_wires_ratio_from_chain(monkeypatch):
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5, vxn=0.25)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    monkeypatch.setattr(ch, "contract_iv", lambda *a: 0.30)                        # 0.30 / 0.25 = 1.2
    s = Settings()
    s.market.source, s.market.ticker = "polygon", "QQQ"
    s.vol.source, s.vol.implied = "implied", 0.4
    s.replay.start, s.replay.end = date(2021, 3, 1), date(2022, 1, 31)
    res = sv.replay(RunRequest(settings=s, book=Book(legs=[Leg(kind="call", qty=1), Leg(kind="underlying", qty=100)])))
    opts = [t for t in res.trades if t.kind == "call"]
    assert opts and all(abs(t.vol - 1.2 * 0.25) < 1e-12 for t in opts)
    assert all(t.vol is None for t in res.trades if t.kind == "underlying")
    assert np.allclose(res.sigma, 0.25)                                            # the base series is unchanged


def test_greeks_var_unchanged_by_vol_ratio(live, monkeypatch):
    legs = [_call(255), _call(250, "put"), {"kind": "underlying", "qty": 100}]
    answers = []
    for iv in (None, 0.9):
        monkeypatch.setattr(ch, "contract_iv", lambda *a, iv=iv: iv)
        g = _greeks(live, legs)
        v = client.post("/api/v1/options/var", json={
            "book": {"legs": legs, "as_of": None}, "settings": live.settings.model_dump(mode="json")})
        assert v.status_code == 200, v.text
        for leg in g["legs"]:
            for k in ("iv_today", "vol_ratio", "vol_ratio_source", "vol_ratio_reason"):
                leg.pop(k)
        answers.append((g, v.json()))
    assert answers[0] == answers[1]


# --- review fixes (02-pages §14.7 amended): two-sided quote, reasons, replay echo --------------------------------------

def _amzn_calls(live):
    return live.ticker.chains["2026-12-24"][0]


def test_contract_iv_needs_two_sided_quote(live):
    calls = _amzn_calls(live)
    assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0) == IV_255C
    for col in ("bid", "ask"):                     # a missing side (Yahoo's 0.0 filler) is not a live quote
        yahoo.reset()
        saved = calls.loc[calls.strike == 255, col].copy()
        calls.loc[calls.strike == 255, col] = 0.0
        assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0) == 0.40   # falls to the nearest quoted strike
        calls.loc[calls.strike == 255, col] = saved


def test_contract_iv_skips_strikes_without_iv(live):
    calls = _amzn_calls(live)
    calls.loc[calls.strike == 255, "impliedVolatility"] = 0.0
    calls.loc[calls.strike == 252.5, "impliedVolatility"] = 0.31
    # 255 has no iv: the nearest strike that has one (252.5 and 257.5 tie, the lower wins)
    assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0) == 0.31
    calls["impliedVolatility"] = 0.0
    yahoo.reset()
    assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0) is None


def _fake_chain(monkeypatch, strikes):
    """Yahoo with one listed expiry whose only quoted puts sit at `strikes` ({strike: iv})."""
    contracts = [{"right": "put", "strike": k, "iv": iv, "bid": 1.0, "ask": 2.0} for k, iv in strikes.items()]
    monkeypatch.setattr(ch.yahoo, "fetch_expiries", lambda ticker, **kw: [date(2026, 12, 31)])
    monkeypatch.setattr(ch.yahoo, "fetch_chain", lambda ticker, e, **kw: {"contracts": contracts})


def test_contract_iv_ignores_quotes_outside_strike_window(monkeypatch):
    _fake_chain(monkeypatch, {30100.0: 0.607})
    assert ch.contract_iv("^NDX", "put", date(2026, 12, 31), 27350.0, 27368.0) is None


def test_contract_iv_uses_quote_inside_strike_window(monkeypatch):
    _fake_chain(monkeypatch, {27400.0: 0.285, 30100.0: 0.607})
    assert ch.contract_iv("^NDX", "put", date(2026, 12, 31), 27350.0, 27368.0) == 0.285
    assert ch.IV_STRIKE_WINDOW == 0.05


def test_vol_ratio_far_quote_is_no_quote(monkeypatch):
    _fake_chain(monkeypatch, {30100.0: 0.607})
    f = make_gbm_frame(300, s0=27368.0, sigma=0.3, seed=5, vxn=0.273)
    s = _implied_replay_settings()
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    mi = sv.market_inputs(s, None, live=False)
    sigma, _ = sv._replay_sigma(s, mi.frame)
    leg = sv.OpenLeg("put", 1, 27350.0, date(2026, 12, 31), False, LegSpec("put", 1, tenor_days=30))
    assert sv._vol_ratios(s, mi, [leg], sigma) == [(None, 1.0, "none", "no_quote")]


def test_contract_iv_ignores_past_expiries(live):
    assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0, today=date(2026, 12, 1)) == IV_255C
    # 2026-12-24 is gone by 12-30: the nearest listed expiry on or after today (2027-01-15) answers
    assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0, today=date(2026, 12, 30)) == 0.40
    assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0, today=date(2027, 2, 1)) is None


def test_contract_iv_never_trips_breaker(live, monkeypatch):
    yahoo.reset()
    _fail_yahoo(monkeypatch)
    assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0) is None
    monkeypatch.setattr(yahoo, "_ticker", lambda symbol: live.ticker)     # Yahoo is back: no 60 s wait
    assert ch.contract_iv("AMZN", "call", date(2026, 12, 24), 255, 255.0) == IV_255C


def test_vol_ratio_reason_values(live, monkeypatch):
    legs = [_call(255), {"kind": "underlying", "qty": 100}]

    def reasons(**kw):
        j = _greeks(live, legs, **kw)
        return [(g["vol_ratio_source"], g["vol_ratio_reason"]) for g in j["legs"]]

    assert reasons() == [("chain", None), ("none", None)]
    manual = live.settings.model_copy(deep=True)
    manual.vol.source = "manual"
    assert reasons(settings=manual)[0] == ("none", "manual")
    assert reasons(as_of=live.bars.index[-3].date().isoformat())[0] == ("none", "past_as_of")
    real = ch.contract_iv
    monkeypatch.setattr(ch, "contract_iv", lambda *a, **k: None)
    assert reasons()[0] == ("none", "no_quote")
    monkeypatch.setattr(ch, "contract_iv", real)
    monkeypatch.setattr(sv, "_replay_sigma", lambda s, f: (pd.Series(np.nan, index=f.index), ""))
    assert reasons()[0] == ("none", "no_base")


def _implied_replay_settings():
    s = Settings()
    s.market.source, s.market.ticker = "polygon", "QQQ"
    s.vol.source, s.vol.implied = "implied", 0.4
    s.replay.start, s.replay.end = date(2021, 3, 1), date(2022, 1, 31)
    return s


def test_first_legs_echo_vol_ratio(monkeypatch):
    f = make_gbm_frame(60, seed=2)
    sp = LegSpec("call", 1, strike_mode="abs", strike=100.0, tenor_days=30, vol_ratio=1.25)
    fl = run(f, specs=[sp, LegSpec("put", 1, tenor_days=30)], s_asof=100.0).hedged.first_legs
    assert [x["vol_ratio"] for x in fl] == [1.25, 1.0]
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5, vxn=0.25)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    monkeypatch.setattr(ch, "contract_iv", lambda *a, **k: 0.30)
    res = sv.replay(RunRequest(settings=_implied_replay_settings(), book=Book(legs=[Leg(kind="call", qty=1)])))
    assert abs(res.first_legs[0].vol_ratio - 1.2) < 1e-9


def test_past_as_of_replay_uses_base_vol(monkeypatch):
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5, vxn=0.25)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    monkeypatch.setattr(ch, "contract_iv", lambda *a, **k: 0.30)                   # would be 1.2 on the latest date
    book = Book(legs=[Leg(kind="call", qty=1)], as_of=f.index[-3].date())
    res = sv.replay(RunRequest(settings=_implied_replay_settings(), book=book))
    opts = [t for t in res.trades if t.kind == "call"]
    assert opts and all(abs(t.vol - 0.25) < 1e-12 for t in opts)


def test_trade_delta_uses_ratio():
    f = make_gbm_frame(60, seed=2)
    f["vxn"] = np.linspace(0.20, 0.30, len(f))
    sp = LegSpec("call", 1, strike_mode="abs", strike=100.0, tenor_days=30, vol_ratio=1.25)
    out = run(f, specs=[sp], at_expiry="roll", s_asof=100.0, option_pct=0.0, hedge_bp=0.0)
    t = next(t for t in out.hedged.trades if t["kind"] == "call" and t["action"] == "Buy option" and t["delta"] is not None
             and t["date"] != f.index[0].date())
    base = float(f.vxn.loc[str(t["date"])])
    r = float(f.rate.loc[str(t["date"])])
    want = pricing.price_and_greeks(t["spot"], t["strike"], (t["expiry"] - t["date"]).days / 365.0, r, 1.25 * base, 0.0, "C",
                                    False, steps=100).delta
    assert abs(t["delta"] - float(np.ravel(want)[0])) < 1e-9


# --- T90 (D104, 02-pages §14.10): the user sets a leg's backtest vol ratio -------------------------------------------------

def test_vol_ratio_override_used_as_given(live):
    for ov in (3.0, 0.15, 5.0):                       # not clamped to [0.5, 2]
        leg = _greeks(live, [{**_call(255), "vol_ratio_override": ov}, {"kind": "underlying", "qty": 100, "vol_ratio_override": ov}])["legs"]
        call, under = leg
        assert call["vol_ratio"] == ov and call["vol_ratio_source"] == "user" and call["vol_ratio_reason"] is None
        assert call["iv_today"] == IV_255C             # still looked up, for display
        assert under["vol_ratio"] == 1.0 and under["vol_ratio_source"] == "none"   # an underlying ignores it


def test_vol_ratio_override_out_of_bounds_is_422(live):
    for bad in (0.05, 5.5, -1.0):
        body = {"book": {"legs": [{**_call(255), "vol_ratio_override": bad}]}, "settings": live.settings.model_dump(mode="json")}
        assert client.post("/api/v1/options/greeks", json=body).status_code == 422


def test_replay_uses_vol_ratio_override(monkeypatch):
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5, vxn=0.25)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    monkeypatch.setattr(ch, "contract_iv", lambda *a, **k: 0.30)                   # the automatic ratio would be 1.2
    res = sv.replay(RunRequest(settings=_implied_replay_settings(), book=Book(legs=[Leg(kind="call", qty=1, vol_ratio_override=1.6)])))
    assert res.first_legs[0].vol_ratio == 1.6
    opts = [t for t in res.trades if t.kind == "call"]
    assert opts and all(abs(t.vol - 1.6 * 0.25) < 1e-12 for t in opts)             # override x the base sigma that day


def test_override_none_keeps_auto_ratio(monkeypatch):
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5, vxn=0.25)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    monkeypatch.setattr(ch, "contract_iv", lambda *a, **k: 0.30)
    res = sv.replay(RunRequest(settings=_implied_replay_settings(), book=Book(legs=[Leg(kind="call", qty=1, vol_ratio_override=None)])))
    assert abs(res.first_legs[0].vol_ratio - 1.2) < 1e-9
