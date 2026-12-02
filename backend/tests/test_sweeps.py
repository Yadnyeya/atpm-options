"""Sweep engine tests (task T17, brief p5, 01-architecture §7.8)."""
import time
from dataclasses import replace
from datetime import date

import pytest

from backend.app.options import sweeps as sw
from backend.app.options.book import LegSpec
from backend.app.options.hedge import run_replay
from backend.app.options.market import load_market
from backend.tests.conftest import make_gbm_frame
from backend.tests.test_hedge import cfg_for

STRADDLE = [LegSpec("call", -1), LegSpec("put", -1)]


@pytest.fixture(scope="module")
def gbm():
    f = make_gbm_frame(120, seed=21)
    base = cfg_for(f, STRADDLE, at_expiry="roll", hedge_bp=1.0)
    return f, f.vxn.rename("sigma"), base, (f.index[0].date(), f.index[59].date()), (f.index[60].date(), f.index[-1].date())


@pytest.fixture(scope="module")
def cls():
    f = load_market("class", "USATECH")
    base = cfg_for(f, STRADDLE, at_expiry="roll", hedge_bp=1.0, option_pct=2.0, q=0.007, steps=200)
    return f, f.vxn.rename("sigma"), base, (date(2020, 7, 1), date(2023, 12, 31)), (date(2024, 1, 1), date(2025, 6, 30))


def sweep(ctx, param, values, objective="hedge_error", window="in_sample"):
    f, s, base, is_r, oos_r = ctx
    return sw.run_sweep(f, s, base, "index", param, values, objective, window, is_r, oos_r)


def test_rows_match_single_replays(gbm):
    f, s, base, is_r, _ = gbm
    out = sweep(gbm, "rebalance.every_n", [1, 5])
    assert [r["value"] for r in out["rows"]] == [1, 5]
    for r in out["rows"]:
        st = run_replay(f, s, replace(base, every_n=r["value"], start=is_r[0], end=is_r[1]), "index").hedged.stats
        for k in ("hedge_error", "total_pnl", "sharpe", "total_costs", "n_hedge_trades"):
            assert r[k] == pytest.approx(st[k])
    assert set(out) == {"window", "start", "end", "param", "objective", "rows", "best_value"}


def test_in_sample_window_dates(gbm):
    out = sweep(gbm, "costs.hedge_bp", [0.0, 2.0])
    assert (out["window"], out["start"], out["end"]) == ("in_sample", gbm[3][0], gbm[3][1])


def test_out_of_sample_window_dates(gbm):
    out = sweep(gbm, "rebalance.band_units", [5.0], window="out_of_sample")
    assert (out["window"], out["start"], out["end"]) == ("out_of_sample", gbm[4][0], gbm[4][1])
    assert len(out["rows"]) == 1


def test_trigger_param(gbm):
    out = sweep(gbm, "rebalance.trigger", ["schedule", "band", "either"])
    assert [r["value"] for r in out["rows"]] == ["schedule", "band", "either"]


def test_best_by_objective():
    rows = [{"value": 1, "hedge_error": 5.0, "total_pnl": 10.0, "sharpe": 0.1},
            {"value": 2, "hedge_error": 3.0, "total_pnl": 30.0, "sharpe": 0.9},
            {"value": 5, "hedge_error": 3.0, "total_pnl": 30.0, "sharpe": 0.2}]
    assert sw.best_value(rows, "hedge_error") == 2
    assert sw.best_value(rows, "total_pnl") == 2
    assert sw.best_value(rows, "sharpe") == 2


def test_bad_values_rejected():
    with pytest.raises(ValueError, match="A sweep needs 1 to 12 values"):
        sw.validate_values("rebalance.every_n", [])
    with pytest.raises(ValueError, match="A sweep needs 1 to 12 values"):
        sw.validate_values("rebalance.every_n", list(range(1, 14)))
    with pytest.raises(ValueError, match="every_n values must be whole numbers of at least 1"):
        sw.validate_values("rebalance.every_n", [2.5])
    with pytest.raises(ValueError, match="every_n values must be whole numbers of at least 1"):
        sw.validate_values("rebalance.every_n", [0])
    with pytest.raises(ValueError, match="rebalance.band_units values must be numbers of at least 0"):
        sw.validate_values("rebalance.band_units", [-1])
    with pytest.raises(ValueError, match="trigger values must be schedule, band or either"):
        sw.validate_values("rebalance.trigger", ["weekly"])
    with pytest.raises(ValueError, match="Unknown sweep parameter: vol.manual"):
        sw.validate_values("vol.manual", [0.2])
    assert sw.validate_values("rebalance.every_n", [5.0, 2]) == [5, 2]
    assert type(sw.validate_values("rebalance.every_n", [5.0])[0]) is int


def test_unknown_objective_and_window(gbm):
    with pytest.raises(ValueError, match="Unknown objective: profit"):
        sweep(gbm, "rebalance.every_n", [1], objective="profit")
    with pytest.raises(ValueError, match="Unknown window: all"):
        sweep(gbm, "rebalance.every_n", [1], window="all")


def test_hedge_error_rises_with_less_frequent_rebalancing(cls):
    rows = sweep(cls, "rebalance.every_n", [1, 21])["rows"]
    assert rows[1]["hedge_error"] > rows[0]["hedge_error"]


def test_costs_fall_with_less_frequent_rebalancing(cls):
    rows = sweep(cls, "rebalance.every_n", [1, 21])["rows"]
    assert rows[1]["total_costs"] < rows[0]["total_costs"]
    assert rows[1]["n_hedge_trades"] < rows[0]["n_hedge_trades"]


def test_sweep_speed(cls):
    t0 = time.perf_counter()
    sweep(cls, "rebalance.every_n", [1, 2, 5, 10, 21])
    assert time.perf_counter() - t0 < 8.0
