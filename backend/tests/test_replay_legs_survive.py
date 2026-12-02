"""A leg that is not exercised stays in the book when another leg is exercised early (task T35, D52)."""
import re
from datetime import date

import pytest

from backend.app.options.book import LegSpec
from backend.tests.conftest import make_gbm_frame
from backend.tests.test_hedge import run

MODES = [("stop", "wait"), ("roll", "wait"), ("roll", "same_day")]
PUT = LegSpec("put", 1, strike=150, tenor_days=60, style="american")     # deep ITM: exercised early every time
EURO = LegSpec("put", -1, strike=100, tenor_days=45, style="european")  # European: never exercised early; ends in the money here
STOCK = LegSpec("underlying", 100)


def _frame():
    return make_gbm_frame(250, sigma=0.2, r=0.10, seed=7)


def _run(specs, at, policy):
    return run(_frame(), kind="stock", specs=specs, hedge_mode="none", at_expiry=at,
               option_pct=2.0, after_exercise=policy).unhedged


def _pnl(specs, at, policy):
    return float(_run(specs, at, policy).stats["total_pnl"])


@pytest.mark.parametrize("at,policy", MODES)
@pytest.mark.parametrize("other", [STOCK, EURO], ids=["stock", "short_euro_put"])
def test_book_equals_sum_of_legs(at, policy, other):
    # Unhedged P&L is linear in the legs, so a two-leg book must equal its legs run apart.
    # The cash-only run is taken out once: it is in both single-leg runs.
    cash_only = 2 * _pnl([LegSpec("underlying", 100)], at, policy) - _pnl([LegSpec("underlying", 200)], at, policy)
    together = _run([other, PUT], at, policy)
    assert any(e["type"] == "early_exercise" for e in together.events)  # premise: the put is exercised early
    apart = _pnl([other], at, policy) + _pnl([PUT], at, policy) - cash_only
    assert float(together.stats["total_pnl"]) == pytest.approx(apart, abs=0.01)
    assert _pnl([PUT, other], at, policy) == pytest.approx(apart, abs=0.01)  # leg order does not matter


@pytest.mark.parametrize("at,policy", MODES)
def test_events_keep_the_book_leg_number(at, policy):
    f = _frame()
    u = _run([PUT, EURO], at, policy)
    spot = dict(zip(f.index.date, f.close.values))
    assert all(e["leg_index"] == 0 for e in u.events if e["type"] == "early_exercise")
    euro_expiries = [e["date"] for e in u.events if e["type"] == "expiry" and e["leg_index"] == 1]
    assert euro_expiries and euro_expiries[0] == date(2021, 2, 19)   # third-Friday monthly nearest open + 45 (D93)  # the European put is still there and expires on time
    rolls = [e for e in u.events if e["type"] == "roll"]
    assert (at == "roll") == bool(rolls)
    for e in rolls:  # leg 0 is always the 150% put, leg 1 always the 100% put
        ratio = float(re.match(r"new strike (\d+) ", e["detail"]).group(1)) / spot[e["date"]]
        assert ratio == pytest.approx({0: 1.5, 1: 1.0}[e["leg_index"]], abs=0.5 / spot[e["date"]] + 1e-4)   # strike on the 1-step grid
    if at == "roll":
        assert {e["leg_index"] for e in rolls} == ({0, 1} if policy == "wait" else {1})  # a put rebought daily never reaches an expiry roll


def test_single_leg_user_date_unchanged():
    # A leg opened by a roll or a rebuy never inherits user_day (D44): the single-leg result must not move.
    from backend.app.options import service
    from backend.app.options.schemas import RunRequest
    req = RunRequest(book={"legs": [{"kind": "put", "qty": 1, "strike": 120, "style": "american",
                                     "exercise_on": "2020-07-15"}]})
    req.settings.replay.start = date(2020, 7, 1)
    req.settings.replay.after_exercise = "same_day"
    r = service.replay(req)
    assert len(r.events) == 663
    assert sum(e.type == "user_exercise" for e in r.events) == 1
    assert r.stats_unhedged.total_pnl == pytest.approx(-6013015.84, abs=0.01)   # D95: was -5853668.76 incl. 159347.08 interest on the capital
