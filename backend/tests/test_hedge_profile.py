"""T99 (D113, 02-pages §12.12): the hedged profit lines of the backtest's last-day position, computed in /replay.

No network: a GBM market frame and a faked chain iv (the automatic vol ratio is 0.30 / 0.25 = 1.2)."""
from datetime import date

import numpy as np
import pytest

from backend.app.options import chain as ch
from backend.app.options import market
from backend.app.options import service as sv
from backend.app.options.pricing import bs_price
from backend.app.options.schemas import Book, Leg, RunRequest, Settings
from backend.tests.conftest import make_gbm_frame

BASE_VOL, RATIO = 0.25, 1.2


@pytest.fixture
def frame(monkeypatch):
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5, vxn=BASE_VOL)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    monkeypatch.setattr(ch, "contract_iv", lambda *a, **k: 0.30)
    return f


def _replay(legs):
    s = Settings()
    s.market.source, s.market.ticker = "polygon", "QQQ"
    s.vol.source, s.vol.implied = "implied", 0.4
    s.replay.start, s.replay.end = date(2021, 3, 1), date(2022, 1, 31)
    return s, sv.replay(RunRequest(settings=s, book=Book(legs=legs)))


def test_hedge_profile_zero_at_spot(frame):
    _, res = _replay([Leg(kind="call", qty=1)])
    hp = res.hedge_profile
    k = int(np.argmin(np.abs(np.array(hp.x) - hp.spot)))
    assert hp.x[k] == pytest.approx(hp.spot)
    assert hp.hedged_today[k] == pytest.approx(0.0, abs=1e-6)
    assert hp.hedged_expiry[k] == pytest.approx(hp.option_expiry[k])        # the hedge line is 0 at spot
    assert hp.as_of == res.end and hp.spot == pytest.approx(res.stress_position.spot)
    assert hp.hedge_units == pytest.approx(res.stress_position.hedge_units)
    n = len(hp.x)
    assert n > 100 and all(len(v) == n for v in (hp.option_expiry, hp.hedge, hp.hedged_expiry, hp.hedged_today))
    assert hp.expiry == res.stress_position.legs[0].expiry


def test_hedge_profile_today_slope_is_net_delta(frame):
    s, res = _replay([Leg(kind="call", qty=1)])
    hp, leg = res.hedge_profile, res.stress_position.legs[0]
    r, q, mult = float(frame.rate.loc[str(res.end)]), s.market.q, s.market.multiplier
    S, T, sig = hp.spot, leg.days_left / 365.0, RATIO * BASE_VOL
    e = S * 1e-3
    opt = lambda spot: mult * leg.qty * bs_price(spot, leg.strike, T, r, sig, q, "C")[0]
    delta_units = (opt(S + e) - opt(S - e)) / (2 * e)
    x, y = np.array(hp.x), np.array(hp.hedged_today)
    k = int(np.argmin(np.abs(x - S)))
    slope = (y[k + 1] - y[k - 1]) / (x[k + 1] - x[k - 1])
    assert slope == pytest.approx(delta_units + hp.hedge_units, rel=1e-3, abs=1e-3 * abs(delta_units))


def test_hedge_profile_hedge_line(frame):
    _, res = _replay([Leg(kind="call", qty=1)])
    hp = res.hedge_profile
    x = np.array(hp.x)
    assert np.allclose(hp.hedge, hp.hedge_units * (x - hp.spot))
    assert np.allclose(np.array(hp.hedged_expiry), np.array(hp.option_expiry) + np.array(hp.hedge))


def test_hedge_profile_single_put_expiry(frame):
    s, res = _replay([Leg(kind="put", qty=-1)])
    hp, leg = res.hedge_profile, res.stress_position.legs[0]
    r, q, mult = float(frame.rate.loc[str(res.end)]), s.market.q, s.market.multiplier
    v0 = leg.qty * mult * bs_price(hp.spot, leg.strike, leg.days_left / 365.0, r, RATIO * BASE_VOL, q, "P")[0]
    x = np.array(hp.x)
    expected = -mult * np.maximum(leg.strike - x, 0.0) - v0
    assert np.allclose(hp.option_expiry, expected, atol=1e-6)
    assert hp.expiry == leg.expiry


def test_hedge_profile_empty_without_legs(frame):
    _, res = _replay([Leg(kind="underlying", qty=100)])
    hp = res.hedge_profile
    assert hp.x == [] and hp.option_expiry == [] and hp.hedge == [] and hp.hedged_expiry == [] and hp.hedged_today == []
    assert hp.expiry is None and hp.as_of == res.end
