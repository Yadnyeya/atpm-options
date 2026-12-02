"""Roll mode: what happens after an early exercise (task T34, D51)."""
from datetime import date

import pandas as pd
import pytest

from backend.app.options.book import LegSpec
from backend.app.options.schemas import ReplaySettings
from backend.tests.conftest import make_gbm_frame
from backend.tests.test_hedge import cfg_for, run

SPEC = [LegSpec("put", 1, strike=150, tenor_days=60, style="auto")]  # deep ITM every time it is bought


def _frame():
    return make_gbm_frame(250, sigma=0.2, r=0.10, seed=7)


def _run(policy):
    f = _frame()
    return f, run(f, kind="stock", specs=SPEC, hedge_mode="none", at_expiry="roll",
                  option_pct=2.0, after_exercise=policy).unhedged


def test_default_is_wait():
    assert ReplaySettings().after_exercise == "wait"
    f = _frame()
    assert cfg_for(f).after_exercise == "wait"


@pytest.mark.american
def test_same_day_rebuys_after_each_exercise():
    _, u = _run("same_day")
    types = [e["type"] for e in u.events]
    # same-day policy: an exercised leg is re-opened at once, so exercises repeat back to back
    assert u.stats["n_early_exercises"] >= 3
    assert any(a == b == "early_exercise" for a, b in zip(types, types[1:]))


@pytest.mark.american
def test_wait_rebuys_only_on_the_old_expiry():
    _, u = _run("wait")
    types = [e["type"] for e in u.events]
    assert u.stats["n_early_exercises"] >= 1
    # never two exercises in a row: the replacement is only bought at the scheduled roll
    assert not any(a == b == "early_exercise" for a, b in zip(types, types[1:]))
    # scheduled roll dates: the third-Friday monthly nearest each open + 60 days (D93), chained from 2021-01-04
    expected = [date(2021, 3, 19), date(2021, 5, 21), date(2021, 7, 16), date(2021, 9, 17), date(2021, 11, 19)]
    rolls = [e["date"] for e in u.events if e["type"] == "roll"]
    assert rolls == expected


@pytest.mark.american
def test_wait_holds_no_option_between_exercise_and_roll():
    f, u = _run("wait")
    idx = list(pd.DatetimeIndex(f.index))
    ev = u.events
    for a, b in zip(ev, ev[1:]):
        if a["type"] == "early_exercise" and b["type"] in ("expiry", "roll"):
            i, j = idx.index(pd.Timestamp(a["date"])), idx.index(pd.Timestamp(b["date"]))
            for k in range(i + 1, j):  # flat days: only cash carry moves
                assert u.daily_pnl[k] == pytest.approx(u.attribution["carry"][k], abs=1e-6)


@pytest.mark.american
def test_wait_costs_less_than_same_day():
    _, w = _run("wait")
    _, s = _run("same_day")
    assert w.stats["n_early_exercises"] < s.stats["n_early_exercises"]
    assert w.stats["total_costs"] < s.stats["total_costs"]


@pytest.mark.american
def test_stop_mode_ignores_policy():
    f = _frame()
    a = run(f, kind="stock", specs=SPEC, hedge_mode="none", at_expiry="stop", after_exercise="wait").unhedged
    b = run(f, kind="stock", specs=SPEC, hedge_mode="none", at_expiry="stop", after_exercise="same_day").unhedged
    assert a.events == b.events and a.stats == b.stats


def test_api_accepts_after_exercise():
    from fastapi.testclient import TestClient
    from backend.app.main import app
    c = TestClient(app)
    meta = c.get("/api/v1/options/meta", params={"source": "class", "ticker": "USATECH"}).json()
    assert meta["defaults"]["replay"]["after_exercise"] == "wait"
