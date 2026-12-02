"""Backtest buys at that day's prices: moneyness, strike step, third-Friday monthlies, historical vol (T78, D93)."""
import re
from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.app.options import book as bk
from backend.app.options import market
from backend.app.options import service as sv
from backend.app.options.book import LegSpec, open_legs
from backend.app.options.schemas import Book, GreeksRequest, Leg, RunRequest, Settings
from backend.tests.conftest import flat_frame, make_gbm_frame
from backend.tests.test_hedge import cfg_for, run


def _step_round(x: float) -> float:
    step = bk.strike_step(x)
    return float(np.floor(x / step + 0.5) * step)


def test_strike_step():
    assert [bk.strike_step(s) for s in (0.5, 252.3, 999.99)] == [1.0, 1.0, 1.0]
    assert [bk.strike_step(s) for s in (1000.0, 5432.1, 9999.99)] == [5.0, 5.0, 5.0]
    assert [bk.strike_step(s) for s in (10000.0, 21000.0)] == [25.0, 25.0]


def test_backtest_moneyness_abs_leg_uses_today_spot():
    spec = LegSpec("call", 1, strike_mode="abs", strike=668.0)
    assert bk.moneyness(spec, 667.99) == pytest.approx(668.0 / 667.99)
    leg = open_legs([spec], date(2020, 7, 1), 252.3, "index", s_asof=667.99)[0]
    assert leg.K == 252.0
    assert open_legs([spec], date(2020, 7, 1), 252.3, "index")[0].K == 668.0   # today's book keeps the $ strike
    f = make_gbm_frame(60, s0=252.3, seed=3)
    out = run(f, specs=[spec], s_asof=667.99)
    assert out.hedged.first_legs[0]["K"] == _step_round(668.0 / 667.99 * f.close.iloc[0])


def test_backtest_moneyness_pct_leg():
    spec = LegSpec("put", 1, strike_mode="pct", strike=105.0)
    assert bk.moneyness(spec, 999.0) == pytest.approx(1.05)
    assert open_legs([spec], date(2020, 7, 1), 252.3, "index")[0].K == pytest.approx(1.05 * 252.3)   # unsnapped today
    assert open_legs([spec], date(2020, 7, 1), 252.3, "index", s_asof=667.99)[0].K == 265.0
    assert open_legs([spec], date(2021, 7, 1), 21003.0, "index", s_asof=1.0)[0].K == 22050.0   # step 25


def test_roll_opens_at_same_moneyness_of_that_day():
    f = make_gbm_frame(260, s0=250.0, sigma=0.25, seed=7)
    spec = LegSpec("call", 1, strike_mode="abs", strike=668.0, tenor_days=30)
    s_asof = 640.0
    run_ = run(f, specs=[spec], at_expiry="roll", hedge_mode="none", s_asof=s_asof).unhedged
    rolls = [e for e in run_.events if e["type"] == "roll"]
    assert len(rolls) >= 5
    for e in rolls:
        close = float(f.close.loc[pd.Timestamp(e["date"])])
        k = float(re.match(r"new strike (\d+) ", e["detail"]).group(1))
        assert k == _step_round(668.0 / s_asof * close)
    assert run_.first_legs[0]["K"] == _step_round(668.0 / s_asof * f.close.iloc[0])


def test_third_friday_expiry_nearest_tenor():
    assert bk.third_friday(2020, 7) == date(2020, 7, 17)
    assert bk.monthly_expiry(date(2020, 7, 1), 30) == date(2020, 7, 17)
    assert bk.monthly_expiry(date(2020, 7, 17), 30) == date(2020, 8, 21)
    leg = open_legs([LegSpec("call", 1)], date(2020, 7, 1), 100.0, "index", s_asof=100.0)[0]
    assert leg.expiry == date(2020, 7, 17)


def test_holiday_third_friday_settles_day_before():
    days = pd.bdate_range("2022-03-01", "2022-06-30").drop(pd.Timestamp("2022-04-15"))
    assert bk.monthly_expiry(date(2022, 4, 1), 30, days) == date(2022, 4, 14)
    assert bk.monthly_expiry(date(2022, 4, 1), 30) == date(2022, 4, 15)   # no calendar: the Friday itself
    f = make_gbm_frame(80, start="2022-03-01").drop(pd.Timestamp("2022-04-15"))
    out = run(f, specs=[LegSpec("call", 1, tenor_days=30)], start=date(2022, 4, 1), hedge_mode="none")
    assert out.unhedged.first_legs[0]["expiry"] == date(2022, 4, 14)
    expiries = [e for e in out.unhedged.events if e["type"] == "expiry"]
    assert expiries and expiries[0]["date"] == date(2022, 4, 14)


def _fake_frame(monkeypatch, vxn: float):
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5, vxn=vxn)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    return f


def _implied_settings(ticker: str) -> Settings:
    s = Settings()
    s.market.source, s.market.ticker = "polygon", ticker
    s.vol.source, s.vol.implied = "implied", 0.4
    s.replay.start, s.replay.end = date(2021, 3, 1), date(2022, 1, 31)
    return s


def test_replay_vol_history_not_todays_implied(monkeypatch):
    f = _fake_frame(monkeypatch, vxn=0.25)
    book = Book(legs=[Leg(kind="call", qty=1)])
    qqq = sv.replay(RunRequest(settings=_implied_settings("QQQ"), book=book))
    assert np.allclose(qqq.sigma, 0.25) and 0.4 not in qqq.sigma     # VXN series, not today's implied
    assert qqq.vol_note == "Backtest vol: VXN history (today's implied 40.0% is used for today only)."
    aapl = sv.replay(RunRequest(settings=_implied_settings("AAPL"), book=book))
    want = f.log_return.rolling(20, min_periods=20).std(ddof=1) * np.sqrt(252)
    got = pd.Series(aapl.sigma, index=pd.DatetimeIndex(aapl.dates))
    assert np.allclose(got, want.reindex(got.index)) and not np.allclose(got, 0.4)
    assert aapl.vol_note == "Backtest vol: 20-day realized (today's implied 40.0% is used for today only)."
    s = _implied_settings("AAPL")
    s.vol.source = "manual"
    manual = sv.replay(RunRequest(settings=s, book=book))
    assert np.allclose(manual.sigma, s.vol.manual)


def test_vol_note_for_every_source(monkeypatch):
    _fake_frame(monkeypatch, vxn=0.25)
    book = Book(legs=[Leg(kind="call", qty=1)])
    want = {
        "vxn": "Backtest vol: VXN history.",
        "realized": "Backtest vol: 20-day realized.",
        "ewma": "Backtest vol: EWMA (λ 0.94).",
        "manual": "Backtest vol: manual 20.0% (constant).",
    }
    for source, note in want.items():
        s = _implied_settings("QQQ")
        s.vol.source = source
        assert sv.replay(RunRequest(settings=s, book=book)).vol_note == note, source


def test_first_legs_carry_m_pct():
    f = make_gbm_frame(60, s0=252.3, seed=3)
    specs = [LegSpec("call", 1, strike_mode="abs", strike=668.0), LegSpec("put", 1, strike_mode="pct", strike=95.0)]
    fl = run(f, specs=specs, s_asof=667.99, hedge_mode="none").unhedged.first_legs
    assert [x["m_pct"] for x in fl] == [pytest.approx(668.0 / 667.99 * 100), 95.0]


def test_strike_never_below_one_step():
    spec = LegSpec("call", 1, strike_mode="pct", strike=1.0)
    assert open_legs([spec], date(2020, 7, 1), 20.0, "index", s_asof=1.0)[0].K == 1.0   # 0.2 rounds to 0


def test_window_end_before_holiday_friday_settles():
    # 2022-04-15 (Good Friday) is not in the data; the window ends Thursday 04-14 but the data runs on.
    f = make_gbm_frame(80, start="2022-03-01").drop(pd.Timestamp("2022-04-15"))
    out = run(f, specs=[LegSpec("call", 1, tenor_days=30)], start=date(2022, 4, 1), end=date(2022, 4, 14), hedge_mode="none")
    assert out.unhedged.first_legs[0]["expiry"] == date(2022, 4, 14)
    assert [e["date"] for e in out.unhedged.events if e["type"] == "expiry"] == [date(2022, 4, 14)]


def test_greeks_legs_have_moneyness_and_backtest_pct():
    legs = [Leg(kind="call", qty=1, strike_mode="pct", strike=105.0),
            Leg(kind="put", qty=1, strike_mode="abs", strike=20000.0),
            Leg(kind="underlying", qty=10)]
    res = sv.greeks(GreeksRequest(settings=Settings(), book=Book(legs=legs)))
    c, p, u = res.legs
    assert c.moneyness_pct == pytest.approx(c.strike / res.spot * 100) and c.moneyness_pct == pytest.approx(105.0)
    assert c.backtest_pct == pytest.approx(105.0)
    assert p.moneyness_pct == pytest.approx(20000.0 / res.spot * 100)
    assert p.backtest_pct == pytest.approx(p.moneyness_pct)
    assert u.moneyness_pct is None and u.backtest_pct is None
    assert c.strike == pytest.approx(1.05 * res.spot)   # today's /greeks keeps today's unsnapped strike


def test_roll_event_detail_shows_pct_and_expiry():
    f = flat_frame(60)   # spot 100
    u = run(f, specs=[LegSpec("put", 1, strike=105, tenor_days=30)], hedge_mode="none", at_expiry="roll").unhedged
    rolls = [e for e in u.events if e["type"] == "roll"]
    assert rolls
    for e in rolls:
        assert re.fullmatch(r"new strike 105 \(105\.0% of 100\.00\), expires \d{4}-\d{2}-\d{2}", e["detail"])
    assert rolls[0]["date"] == date(2021, 2, 19) and rolls[0]["detail"].endswith("expires 2021-03-19")
