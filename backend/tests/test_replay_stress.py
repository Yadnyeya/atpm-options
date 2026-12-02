"""T93 (D107, 02-pages §15.2): the stress table shocks the backtest's final position, computed in /replay.

No network: the market frame is a GBM frame and the chain iv lookup is faked (the automatic vol ratio is 0.30 / 0.25 = 1.2).
"""
from datetime import date

import numpy as np
import pytest

from backend.app.options import chain as ch
from backend.app.options import market
from backend.app.options import service as sv
from backend.app.options.pricing import bs_price
from backend.app.options.schemas import Book, Leg, RunRequest, Settings, StressScenario, VarResult
from backend.tests.conftest import make_gbm_frame

BASE_VOL, RATIO = 0.25, 1.2


@pytest.fixture
def frame(monkeypatch):
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5, vxn=BASE_VOL)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    monkeypatch.setattr(ch, "contract_iv", lambda *a, **k: 0.30)
    return f


def _replay(scenarios, legs=None):
    s = Settings()
    s.market.source, s.market.ticker = "polygon", "QQQ"
    s.vol.source, s.vol.implied = "implied", 0.4
    s.replay.start, s.replay.end = date(2021, 3, 1), date(2022, 1, 31)
    s.stress.scenarios = scenarios
    return s, sv.replay(RunRequest(settings=s, book=Book(legs=legs or [Leg(kind="call", qty=1)])))


def _sc(pct, pts, days, name="X"):
    return StressScenario(name=name, spot_pct=pct, vol_pts=pts, days=days)


def test_replay_stress_uses_end_position(frame):
    s, res = _replay([_sc(-10.0, 5.0, 2)])
    pos, row = res.stress_position, res.stress[0]
    S_end = float(frame.close.loc[str(res.end)])
    assert pos.date == res.end == date(2022, 1, 31) and pos.spot == pytest.approx(S_end)
    assert pos.sigma == pytest.approx(BASE_VOL) and pos.sigma == res.sigma[-1]
    assert len(pos.legs) == 1
    leg = pos.legs[0]
    assert leg.kind == "call" and leg.qty == 1 and leg.expiry > res.end and leg.days_left == (leg.expiry - res.end).days
    assert leg.vol_ratio == pytest.approx(RATIO)
    # the open leg on the last day, repriced by hand: base at ratio x sigma, shocked at ratio x sigma + the vol points, 2 days older
    r, q, mult = float(frame.rate.loc[str(res.end)]), s.market.q, s.market.multiplier
    T = leg.days_left / 365.0
    base = mult * bs_price(S_end, leg.strike, T, r, RATIO * BASE_VOL, q, "C")[0]
    shocked = mult * bs_price(S_end * 0.9, leg.strike, T - 2 / 365.0, r, RATIO * BASE_VOL + 0.05, q, "C")[0]
    assert row.spot_after == pytest.approx(S_end * 0.9)
    assert row.pnl_unhedged == pytest.approx(shocked - base, rel=1e-9)


def test_replay_stress_hedged_uses_held_hedge_units(frame):
    _, res = _replay([_sc(-10.0, 5.0, 1)])
    row, pos = res.stress[0], res.stress_position
    h_end = res.hedge_units[-1]
    assert abs(h_end) > 1 and pos.hedge_units == pytest.approx(h_end)     # the hedge the run holds, not a fresh delta-neutral one
    assert row.pnl_hedged - row.pnl_unhedged == pytest.approx(h_end * (row.spot_after - pos.spot), rel=1e-9)


def test_replay_stress_zero_shock_is_zero(frame):
    _, res = _replay([_sc(0.0, 0.0, 0)])
    assert res.stress[0].pnl_unhedged == pytest.approx(0.0, abs=1e-9) and res.stress[0].pnl_hedged == pytest.approx(0.0, abs=1e-9)


def test_replay_stress_defaults_and_underlying_leg(frame):
    s, res = _replay(None, legs=[Leg(kind="call", qty=1), Leg(kind="underlying", qty=100)])
    assert [r.name for r in res.stress][-1] == "Custom" and len(res.stress) >= 1       # no override: market.stress_defaults
    kinds = [lg.kind for lg in res.stress_position.legs]
    assert kinds == ["call", "underlying"] and res.stress_position.legs[1].qty == 100
    assert res.stress_position.legs[1].strike is None and res.stress_position.legs[1].expiry is None


def test_var_has_no_stress(frame):
    assert "stress" not in VarResult.model_fields
    s = Settings()
    s.market.source, s.market.ticker = "polygon", "QQQ"
    out = sv.var(RunRequest(settings=s, book=Book(legs=[Leg(kind="call", qty=1)])))
    assert not hasattr(out, "stress") and "stress" not in out.model_dump()
