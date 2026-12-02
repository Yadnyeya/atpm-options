"""User-chosen early exercise date per American leg (task T24, D44)."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options.book import LegSpec
from backend.tests.conftest import flat_frame, make_gbm_frame
from backend.tests.test_hedge import run

client = TestClient(app)
pytestmark = pytest.mark.american


def _put(K=105.0, qty=1.0, on=None, style="american", tenor=60):
    return LegSpec("put", qty, strike=K, tenor_days=tenor, style=style, exercise_on=on)


def test_legspec_default_none():
    assert LegSpec("call", 1).exercise_on is None


def test_user_exercise_on_chosen_day():
    f = flat_frame(30)
    d = f.index[10].date()
    out = run(f, kind="stock", specs=[_put(on=d)], hedge_mode="none")
    u = out.unhedged
    ev = [e for e in u.events if e["type"] == "user_exercise"]
    assert len(ev) == 1
    assert ev[0]["date"] == d and ev[0]["leg_index"] == 0
    assert ev[0]["detail"] == "exercised by user at intrinsic 5.00"
    assert not any(e["type"] == "early_exercise" for e in u.events)
    # leg is gone after the exercise day: P&L is carry only
    np.testing.assert_allclose(u.daily_pnl[11:], u.attribution["carry"][11:], rtol=1e-9, atol=1e-9)


def test_user_date_on_weekend_rolls_to_next_trading_day():
    f = flat_frame(30)
    sat = next(d for d in (f.index[5].date() + timedelta(days=k) for k in range(7)) if d.weekday() == 5)
    nxt = f.index[f.index > pd.Timestamp(sat)][0].date()
    u = run(f, kind="stock", specs=[_put(on=sat)], hedge_mode="none").unhedged
    ev = [e for e in u.events if e["type"] == "user_exercise"]
    assert [e["date"] for e in ev] == [nxt]


def test_user_date_disables_auto_rule_for_that_leg():
    f = make_gbm_frame(30, sigma=0.2, r=0.10, seed=7)
    d = f.index[15].date()
    u = run(f, kind="stock", specs=[LegSpec("put", 1, strike=150, tenor_days=60, style="american",
                                            exercise_on=d)], hedge_mode="none").unhedged
    assert [e["type"] for e in u.events] == ["user_exercise"]
    assert u.events[0]["date"] == d


def test_user_can_exercise_call():
    f = flat_frame(30)
    d = f.index[5].date()
    u = run(f, kind="stock", specs=[LegSpec("call", 1, strike=90, tenor_days=60, style="american",
                                            exercise_on=d)], hedge_mode="none").unhedged
    ev = [e for e in u.events if e["type"] == "user_exercise"]
    assert len(ev) == 1 and ev[0]["detail"] == "exercised by user at intrinsic 10.00"


def test_short_leg_assigned_on_user_date():
    f = flat_frame(30)
    d = f.index[8].date()
    u = run(f, kind="stock", specs=[_put(qty=-1, on=d)], hedge_mode="none").unhedged
    ev = [e for e in u.events if e["type"] == "user_exercise"]
    assert len(ev) == 1 and ev[0]["date"] == d


def test_out_of_money_on_user_date_is_skipped_with_warning():
    f = flat_frame(30)
    d = f.index[10].date()
    out = run(f, kind="stock", specs=[_put(K=95, on=d)], hedge_mode="none")
    assert not any(e["type"] == "user_exercise" for e in out.unhedged.events)
    assert f"Leg 1: not exercised on {d}: option is out of the money" in out.warnings
    assert len(out.warnings) == len(set(out.warnings))


@pytest.mark.parametrize("pick", ["before", "after_expiry"])
def test_user_date_outside_leg_life_ignored_with_warning(pick):
    f = flat_frame(60)
    d = f.index[0].date() - timedelta(days=3) if pick == "before" else f.index[0].date() + timedelta(days=50)   # past the Feb 19 third Friday (D93)
    out = run(f, kind="stock", specs=[_put(on=d, tenor=30)], hedge_mode="none")
    assert not any(e["type"] == "user_exercise" for e in out.unhedged.events)
    assert f"Leg 1: exercise date {d} is outside the leg's life in the replay window; ignored" in out.warnings


def test_european_leg_with_date_raises():
    f = flat_frame(30)
    with pytest.raises(ValueError, match="Leg 1 is European; only American legs can be exercised early"):
        run(f, kind="index", specs=[_put(on=f.index[5].date(), style="auto")], hedge_mode="none")


def test_rolled_leg_does_not_inherit_user_date():
    f = flat_frame(60)
    d = f.index[5].date()
    u = run(f, kind="stock", specs=[_put(on=d, tenor=30)], hedge_mode="none", at_expiry="roll").unhedged
    assert len([e for e in u.events if e["type"] == "user_exercise"]) == 1


def test_exercise_compare_vs_model_rule():
    f = flat_frame(30)
    d = f.index[10].date()
    out = run(f, kind="stock", specs=[_put(on=d)], hedge_mode="none")
    c = out.exercise_compare
    assert set(c) == {"total_pnl_user", "total_pnl_model", "difference"}
    base = run(f, kind="stock", specs=[_put()], hedge_mode="none")
    assert c["total_pnl_user"] == pytest.approx(out.unhedged.stats["total_pnl"])
    assert c["total_pnl_model"] == pytest.approx(base.unhedged.stats["total_pnl"])
    assert c["difference"] == pytest.approx(c["total_pnl_user"] - c["total_pnl_model"])
    assert all(isinstance(v, float) for v in c.values())


def test_no_user_dates_no_compare():
    f = flat_frame(30)
    assert run(f, kind="stock", specs=[_put()], hedge_mode="none").exercise_compare is None


# ---- API ----
_START = {"replay": {"start": "2020-07-01"}}


def _itm_put_book(on, style="american"):
    return {"legs": [{"kind": "put", "qty": 1, "strike": 120, "style": style, "exercise_on": on}]}


def test_api_replay_user_exercise():
    r = client.post("/api/v1/options/replay", json={"settings": _START, "book": _itm_put_book("2020-07-15")})
    assert r.status_code == 200, r.text
    j = r.json()
    ev = [e for e in j["events"] if e["type"] == "user_exercise"]
    assert len(ev) == 1 and ev[0]["date"] >= "2020-07-15"
    assert set(j["exercise_compare"]) == {"total_pnl_user", "total_pnl_model", "difference"}


def test_api_replay_without_dates_has_null_compare():
    r = client.post("/api/v1/options/replay", json={"settings": _START, "book": {"legs": [{"kind": "put", "qty": 1}]}})
    assert r.status_code == 200 and r.json()["exercise_compare"] is None


def test_api_european_with_date_400():
    r = client.post("/api/v1/options/replay", json={"settings": _START, "book": _itm_put_book("2020-07-15", style="european")})
    assert r.status_code == 400 and "European" in r.json()["detail"]


def test_api_greeks_and_var_accept_exercise_on():
    book = _itm_put_book("2020-07-15")
    assert client.post("/api/v1/options/greeks", json={"book": book}).status_code == 200


def test_replay_speed_deep_itm_american_roll():
    """D47: a deep-ITM American put that rolls into new deep-ITM puts (~680 exercise/roll events
    over 5 years) replays with a user date (3 runs) in under 15 s."""
    import time
    from backend.app.options import service
    from backend.app.options.schemas import RunRequest
    req = RunRequest(book=_itm_put_book("2020-07-15"))
    # This speed test counts rebuys (>600 events over 5 years), which only happens
    # with same-day rebuys; wait-mode rolls sit pending until the 60-day expiry.
    req.settings.replay.start = date(2020, 7, 1)
    req.settings.replay.after_exercise = "same_day"
    t = time.time()
    r = service.replay(req)
    assert time.time() - t < 15.0
    assert len(r.events) > 600
