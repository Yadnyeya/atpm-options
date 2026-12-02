"""Hedge replay engine tests (task T10, brief p3, 01-architecture §7.4)."""
import time
from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from backend.app.options import hedge as hg
from backend.app.options import market
from backend.app.options import service as sv
from backend.app.options.schemas import Book, Leg, RunRequest, Settings
from backend.app.options.book import LegSpec
from backend.app.options.pricing import bs_price
from backend.tests.conftest import flat_frame, make_gbm_frame

ATTR_KEYS = {"delta", "gamma", "theta", "vega", "hedge", "carry", "costs", "residual"}
STAT_KEYS = {"total_pnl", "pnl_std_ann", "max_drawdown_usd", "max_drawdown_pct", "sharpe", "hedge_error",
             "n_hedge_trades", "total_costs", "turnover", "n_rolls", "n_early_exercises"}


def cfg_for(frame, specs=None, **over) -> hg.ReplayConfig:
    base = dict(specs=specs or [LegSpec("call", -1, tenor_days=120)], mult=100.0, capital=1_000_000.0, q=0.0,
                rate_mode="data", rate_manual=0.0, steps=100, hedge_mode="delta", target="zero", trigger="schedule",
                every_n=1, unit="days", band_units=10.0, hedge_bp=0.0, option_pct=0.0, at_expiry="stop",
                start=frame.index[0].date(), end=frame.index[-1].date())
    base.update(over)
    return hg.ReplayConfig(**base)


def sig(frame):
    return frame.vxn.rename("sigma")


def run(frame, kind="index", **over):
    specs = over.pop("specs", None)
    return hg.run_replay(frame, sig(frame), cfg_for(frame, specs, **over), kind)


def test_output_shapes_and_keys():
    f = make_gbm_frame(40, seed=1)
    out = run(f)
    n = len(f)
    assert len(out.dates) == n and out.spot.shape == (n,) and out.sigma.shape == (n,)
    for r in (out.hedged, out.unhedged):
        for a in (r.equity, r.daily_pnl, r.net_delta_before, r.net_delta_after, r.hedge_units, r.rebalanced):
            assert len(a) == n
        assert set(r.attribution) == ATTR_KEYS and all(len(v) == n for v in r.attribution.values())
        assert set(r.stats) == STAT_KEYS
        assert all(isinstance(v, (int, float)) and not isinstance(v, np.ndarray) for v in r.stats.values())
    assert out.effective_start == f.index[0].date() and out.warnings == []


def test_window_too_short_raises():
    f = make_gbm_frame(10)
    d = f.index[3].date()
    with pytest.raises(ValueError, match="Replay window has fewer than 2 trading days"):
        hg.run_replay(f, sig(f), cfg_for(f, start=d, end=d), "index")


def test_daily_delta_hedge_cuts_pnl_noise():
    ratios = []
    for seed in range(20):
        f = make_gbm_frame(61, sigma=0.2, r=0.0, seed=seed)
        out = run(f)
        ratios.append(np.std(out.hedged.daily_pnl[1:]) / np.std(out.unhedged.daily_pnl[1:]))
    assert np.mean(ratios) < 0.25


def test_hedged_pnl_near_zero_when_vols_match():
    totals = []
    for seed in range(20):
        f = make_gbm_frame(61, sigma=0.2, r=0.0, seed=seed)
        totals.append(abs(run(f).hedged.stats["total_pnl"]))
    premium = 100 * bs_price(100.0, 100.0, 120 / 365, 0.0, 0.2, 0.0, "C")[0]
    assert np.mean(totals) < 0.3 * premium


def test_attribution_residual_small():
    res, tot = 0.0, 0.0
    for seed in range(5):
        u = run(make_gbm_frame(61, sigma=0.2, r=0.0, seed=seed)).unhedged
        res += np.abs(u.attribution["residual"][1:]).sum()
        tot += np.abs(u.daily_pnl[1:]).sum()
    assert res < 0.10 * tot


def test_attribution_sums_to_daily_pnl():
    h = run(make_gbm_frame(40, seed=2), hedge_bp=1.0, option_pct=2.0).hedged
    total = sum(h.attribution[k] for k in ATTR_KEYS)
    np.testing.assert_allclose(total, h.daily_pnl, atol=1e-6)


def test_costs_equal_bp_times_notional():
    f = flat_frame(10, s=100.0, r=0.0)
    h = run(f, specs=[LegSpec("underlying", 50)], hedge_bp=1.0).hedged
    assert h.stats["n_hedge_trades"] == 1
    assert h.hedge_units[0] == pytest.approx(-50.0)
    assert h.stats["total_costs"] == pytest.approx(1.0)          # open 50 units 0.5 + hedge −50 units 0.5
    assert h.attribution["costs"][0] == pytest.approx(-1.0)
    assert h.stats["turnover"] == pytest.approx(50 * 100.0)


def test_option_costs_on_open():
    f = make_gbm_frame(20, r=0.03, seed=4)
    straddle = [LegSpec("call", -1), LegSpec("put", -1)]
    u = run(f, specs=straddle, hedge_mode="none", option_pct=2.0).unhedged
    S0 = f.close.iloc[0]
    K, T = 100.0, (date(2021, 2, 19) - f.index[0].date()).days / 365   # S0 = 100; third-Friday monthly (D93)
    v = sum(bs_price(S0, K, T, 0.03, 0.2, 0.0, r)[0] for r in ("C", "P"))
    assert u.stats["total_costs"] == pytest.approx(100 * v * 0.02, rel=1e-9)
    assert u.daily_pnl[0] == pytest.approx(-100 * v * 0.02, rel=1e-9)


def test_roll_reopens_at_new_spot():
    f = make_gbm_frame(100, seed=5)
    h = run(f, specs=[LegSpec("call", -1, tenor_days=30)], at_expiry="roll").hedged
    rolls = [e for e in h.events if e["type"] == "roll"]
    assert h.stats["n_rolls"] == len(rolls) >= 3
    for e in rolls:
        close = f.close.loc[pd.Timestamp(e["date"])]
        assert e["detail"].startswith(f"new strike {np.floor(close + 0.5):.0f} (100.0% of {close:.2f}), expires ")
        assert e["leg_index"] == 0
    expiries = [e for e in h.events if e["type"] == "expiry"]
    assert len(expiries) == len(rolls)
    assert all(e["detail"].startswith("settled at intrinsic ") for e in expiries)


def test_stop_at_expiry_leaves_cash_only():
    f = make_gbm_frame(30, r=0.04, seed=6)
    u = run(f, specs=[LegSpec("put", 1, tenor_days=10)], hedge_mode="none").unhedged
    exp = [e for e in u.events if e["type"] == "expiry"]
    assert len(exp) == 1 and not any(e["type"] == "roll" for e in u.events)
    k = list(pd.DatetimeIndex(f.index)).index(pd.Timestamp(exp[0]["date"]))
    np.testing.assert_allclose(u.daily_pnl[k + 1:], u.attribution["carry"][k + 1:], rtol=1e-9, atol=1e-9)


def _deep_itm_put(qty):
    f = make_gbm_frame(30, sigma=0.2, r=0.10, seed=7)
    return f, run(f, kind="stock", specs=[LegSpec("put", qty, strike=150, tenor_days=60, style="auto")], hedge_mode="none").unhedged


@pytest.mark.american
def test_early_exercise_short_american_put():
    f, u = _deep_itm_put(-1)
    ex = [e for e in u.events if e["type"] == "early_exercise"]
    assert len(ex) == 1 and u.stats["n_early_exercises"] == 1
    d = pd.Timestamp(ex[0]["date"])
    K = 1.5 * f.close.iloc[0]
    assert ex[0]["detail"] == f"settled at intrinsic {K - f.close.loc[d]:.2f}"


@pytest.mark.american
def test_early_exercise_long_american_put():
    f, u = _deep_itm_put(1)
    assert u.stats["n_early_exercises"] == 1
    assert [e["type"] for e in u.events] == ["early_exercise"]


@pytest.mark.american
def test_no_early_exercise_american_call_no_dividend():
    f = make_gbm_frame(30, sigma=0.2, r=0.05, seed=8)
    u = run(f, kind="stock", specs=[LegSpec("call", 1, strike=90, tenor_days=20)], hedge_mode="none").unhedged
    assert not any(e["type"] == "early_exercise" for e in u.events)
    assert any(e["type"] == "expiry" for e in u.events)


def test_carry_interest_and_dividend():
    f = flat_frame(262, s=100.0, r=0.05)
    u = run(f, specs=[LegSpec("underlying", 100)], hedge_mode="none", q=0.02).unhedged
    D = (f.index[-1] - f.index[0]).days
    # Over cash (D95): the 990k of cash earns r, the 1M benchmark earns r; only -10k of it and the dividend remain.
    expected = -10_000 * (np.exp(0.05 * D / 365) - 1) + 100 * 100 * 0.02 * D / 365
    assert u.stats["total_pnl"] == pytest.approx(expected, abs=10.0)


def test_mode_none_has_no_hedge_trades():
    u = run(make_gbm_frame(40, seed=9), hedge_mode="none").hedged     # hedged run with mode none
    assert u.stats["n_hedge_trades"] == 0 and not u.rebalanced.any()
    assert np.all(u.hedge_units == 0)
    np.testing.assert_array_equal(u.net_delta_after, u.net_delta_before)


def test_unhedged_run_is_mode_none():
    out = run(make_gbm_frame(40, seed=9))
    assert out.unhedged.stats["n_hedge_trades"] == 0 and out.hedged.stats["n_hedge_trades"] > 0


def test_no_look_ahead():
    f = make_gbm_frame(80, seed=10)
    g = f.copy()
    t = 40
    g.iloc[t + 1:, g.columns.get_loc("close")] *= 1.1
    g.iloc[t + 1:, g.columns.get_loc("vxn")] = 0.35
    g.iloc[t + 1:, g.columns.get_loc("rate")] = 0.09
    kw = dict(specs=[LegSpec("call", -1, tenor_days=20), LegSpec("put", -1, tenor_days=20)], at_expiry="roll")
    a, b = run(f, **kw).hedged, run(g, **kw).hedged
    for name in ("equity", "daily_pnl", "net_delta_before", "net_delta_after", "hedge_units"):
        np.testing.assert_array_equal(getattr(a, name)[: t + 1], getattr(b, name)[: t + 1])
    cut = f.index[t]
    assert [e for e in a.events if pd.Timestamp(e["date"]) <= cut] == [e for e in b.events if pd.Timestamp(e["date"]) <= cut]


def test_effective_start_clamped_for_realized_vol():
    f = make_gbm_frame(60, seed=11)
    s = sig(f).copy()
    s.iloc[:20] = np.nan
    out = hg.run_replay(f, s, cfg_for(f), "index")
    assert out.effective_start == f.index[20].date()
    assert len(out.dates) == 40
    assert out.warnings == [f"Replay starts {f.index[20].date()}: the vol source has no value before that day"]


def test_replay_underlying_only_book():
    h = run(flat_frame(20, r=0.0), specs=[LegSpec("underlying", 100)]).hedged
    assert h.stats["n_hedge_trades"] == 1
    np.testing.assert_allclose(h.hedge_units, -100.0)
    np.testing.assert_allclose(h.equity, 1_000_000.0)


def test_every_n_larger_than_window():
    h = run(make_gbm_frame(40, seed=12), every_n=10_000).hedged
    assert h.stats["n_hedge_trades"] == 1 and h.rebalanced[0] and not h.rebalanced[1:].any()


def test_band_trigger_trades_only_outside_band():
    h = run(make_gbm_frame(60, seed=13), trigger="band", band_units=20.0).hedged
    for i in range(1, len(h.equity)):
        if h.rebalanced[i]:
            assert abs(h.net_delta_before[i]) > 20.0


def test_open_leg_marked_at_window_end():
    f = make_gbm_frame(60, r=0.0, seed=14)
    start = f.index[-22].date()
    u = run(f, specs=[LegSpec("call", -1, tenor_days=90)], hedge_mode="none", start=start).unhedged
    assert u.events == []
    S0, S1 = f.close.loc[pd.Timestamp(start)], f.close.iloc[-1]
    K, expiry = 101.0, date(2021, 5, 21)   # 100.58 rounded to the step; third-Friday monthly nearest start + 90 (D93)
    T0, T1 = (expiry - start).days / 365, (expiry - f.index[-1].date()).days / 365
    v0 = bs_price(S0, K, T0, 0.0, 0.2, 0.0, "C")[0]
    v1 = bs_price(S1, K, T1, 0.0, 0.2, 0.0, "C")[0]
    assert u.equity[-1] == pytest.approx(1_000_000 + 100 * v0 - 100 * v1, rel=1e-9)


def test_stats_definitions():
    h = run(make_gbm_frame(50, seed=15), hedge_bp=1.0).hedged
    p = h.daily_pnl[1:]
    assert h.stats["total_pnl"] == pytest.approx(h.equity[-1] - 1_000_000)
    assert h.stats["hedge_error"] == pytest.approx(np.std(p, ddof=1))
    assert h.stats["pnl_std_ann"] == pytest.approx(np.std(p, ddof=1) * np.sqrt(252))
    assert h.stats["sharpe"] == pytest.approx(np.mean(p) / np.std(p, ddof=1) * np.sqrt(252))
    eq = np.concatenate([[1_000_000.0], h.equity])
    peak = np.maximum.accumulate(eq)
    assert h.stats["max_drawdown_usd"] == pytest.approx(np.max(peak - eq))
    assert h.stats["max_drawdown_pct"] == pytest.approx(np.max((peak - eq) / peak) * 100)


def test_replay_speed_default():
    from backend.app.options.market import load_market
    f = load_market("class", "USATECH")
    cfg = cfg_for(f, specs=[LegSpec("call", -1), LegSpec("put", -1)], steps=200, at_expiry="roll",
                  hedge_bp=1.0, option_pct=2.0, q=0.007)
    t0 = time.perf_counter()
    hg.run_replay(f, sig(f), cfg, "index")
    assert time.perf_counter() - t0 < 2.0


@pytest.mark.american
def test_replay_speed_american():
    f = make_gbm_frame(1255, seed=16)
    cfg = cfg_for(f, specs=[LegSpec("call", -1), LegSpec("put", -1)], steps=200, at_expiry="roll")
    t0 = time.perf_counter()
    hg.run_replay(f, sig(f), cfg, "stock")
    assert time.perf_counter() - t0 < 8.0


# ---- T75 / D90: monthly P&L by option cycle ----
def _synthetic(n=30):
    dates = [d.date() for d in pd.bdate_range("2021-01-04", periods=n)]
    eq_h = [1_000_000.0 + 10.0 * i for i in range(n)]
    eq_u = [1_000_000.0 - 7.0 * i * i for i in range(n)]
    return dates, eq_h, eq_u


def test_monthly_cycles_split_at_rolls():
    dates, eq_h, eq_u = _synthetic(30)
    # two legs roll on dates[9]; dates[0] and an out-of-window date are ignored; open cycle after dates[25] is dropped
    rolls = [dates[0], dates[9], dates[9], dates[19], dates[25], date(2030, 1, 1)]
    m = hg.monthly_pnl(dates, eq_h, eq_u, rolls)
    assert m["cycle_end"] == [dates[9], dates[19], dates[25]]
    assert m["pnl_hedged"] == pytest.approx([eq_h[9] - eq_h[0], eq_h[19] - eq_h[9], eq_h[25] - eq_h[19]])
    assert m["pnl_unhedged"] == pytest.approx([eq_u[9] - eq_u[0], eq_u[19] - eq_u[9], eq_u[25] - eq_u[19]])
    assert sum(m["pnl_hedged"]) == pytest.approx(eq_h[25] - eq_h[0])


def test_monthly_by_year_sums_cycles_by_expiry_month():
    dates, eq_h, eq_u = _synthetic(30)       # 2021-01-04 ...; indexes 9 and 19 fall in Jan, 25 in Feb
    m = hg.monthly_pnl(dates, eq_h, eq_u, [dates[9], dates[19], dates[25]])
    assert m["cycle_end"] == [dates[9], dates[19], dates[25]]
    assert dates[9].month == dates[19].month == 1 and dates[25].month == 2
    y = m["by_year"]["2021"]
    assert len(y["pnl_hedged"]) == len(y["pnl_unhedged"]) == 12
    assert y["pnl_hedged"][0] == pytest.approx(eq_h[19] - eq_h[0])            # two cycles ending in Jan sum
    assert y["pnl_unhedged"][0] == pytest.approx(eq_u[19] - eq_u[0])
    assert y["pnl_hedged"][1] == pytest.approx(eq_h[25] - eq_h[19])
    assert all(v is None for v in y["pnl_hedged"][2:]) and all(v is None for v in y["pnl_unhedged"][2:])
    assert "bin_edges" not in m and "counts_hedged" not in m


def test_monthly_years_ascending():
    dates = [d.date() for d in pd.bdate_range("2020-11-02", periods=130)]
    eq = [1_000_000.0 + 3.0 * i for i in range(130)]
    rolls = [d for d in dates if d.day == 20]          # Nov 2020 ... Apr 2021, out of order input below
    m = hg.monthly_pnl(dates, eq, eq, rolls[::-1] + [dates[-1]])
    assert m["years"] == [2020, 2021]
    assert list(m["by_year"]) == ["2020", "2021"]
    assert m["by_year"]["2020"]["pnl_hedged"][10] is not None and m["by_year"]["2020"]["pnl_hedged"][0] is None
    assert m["by_year"]["2021"]["pnl_hedged"][0] is not None and m["by_year"]["2021"]["pnl_hedged"][11] is None


def test_monthly_empty_without_a_cycle():
    dates, eq_h, eq_u = _synthetic(30)
    for rolls in ([], [dates[0]], [date(2030, 1, 1)]):
        m = hg.monthly_pnl(dates, eq_h, eq_u, rolls)
        assert m == {"cycle_end": [], "pnl_hedged": [], "pnl_unhedged": [], "years": [], "by_year": {}}, rolls
    assert hg.monthly_pnl(dates, eq_h, eq_u, [dates[9]])["years"] == [2021]     # one cycle is enough


# ---- D90 amended: rebalance at each option roll ----
def _roll_run(every_n):
    f = make_gbm_frame(160, seed=7)
    f["vxn"] = np.linspace(0.15, 0.40, len(f))      # each new option has a different delta from the old hedge
    out = run(f, specs=[LegSpec("call", -1, tenor_days=20)], at_expiry="roll", unit="rolls", every_n=every_n)
    pos = {d: i for i, d in enumerate(out.dates.date)}
    roll_idx = sorted({pos[e["date"]] for e in out.hedged.events if e["type"] == "roll"})
    return out.hedged, roll_idx


def test_rolls_schedule_rebalances_on_roll_day():
    h, roll_idx = _roll_run(1)
    assert len(roll_idx) >= 3
    assert set(np.flatnonzero(h.rebalanced)) == {0, *roll_idx}
    for i in roll_idx:       # the trade runs after the roll's trades, against the NEW legs
        assert h.net_delta_after[i] == pytest.approx(0.0, abs=1e-9)
        assert h.net_delta_before[i] != pytest.approx(0.0, abs=1e-6)


def test_rolls_every_two_skips_alternate_rolls():
    h, roll_idx = _roll_run(2)
    assert len(roll_idx) >= 4
    assert set(np.flatnonzero(h.rebalanced)) == {0, *roll_idx[1::2]}


def test_monthly_empty_on_non_finite_equity():
    dates, eq_h, eq_u = _synthetic(30)
    eq_h[19] = float("nan")
    m = hg.monthly_pnl(dates, eq_h, eq_u, [dates[9], dates[19], dates[25]])
    assert not any(m.values())


# ---- T81 / D95: P&L over cash (02-pages §12.4) ----

def test_cash_only_book_has_zero_pnl_over_cash():
    f = flat_frame(40, r=0.05)
    cfg = replace(cfg_for(f), specs=[], hedge_mode="none")
    out = hg.run_replay(f, sig(f), cfg, "index")
    for r in (out.hedged, out.unhedged):
        np.testing.assert_allclose(r.daily_pnl, 0.0, atol=1e-6)
        np.testing.assert_allclose(r.equity, 1_000_000.0, atol=1e-6)
        assert r.stats["total_pnl"] == pytest.approx(0.0, abs=1e-6)


def test_pnl_over_cash_removes_capital_interest():
    f = flat_frame(120, r=0.05)
    kw = dict(specs=[LegSpec("call", 1, tenor_days=60)], hedge_mode="none", at_expiry="roll")
    big = run(f, capital=1_000_000.0, **kw).unhedged.stats["total_pnl"]
    small = run(f, capital=1_000.0, **kw).unhedged.stats["total_pnl"]
    D = (f.index[-1] - f.index[0]).days
    interest_on_capital = 1_000_000.0 * (np.exp(0.05 * D / 365) - 1)
    assert interest_on_capital > 10_000                   # old definition: totals differed by about this
    assert abs(big - small) < 1e-6                        # premium financing is the same at any capital


def test_attribution_sums_to_daily_pnl_over_cash():
    f = make_gbm_frame(60, r=0.03, seed=3)
    out = run(f, specs=[LegSpec("call", -1, tenor_days=30), LegSpec("underlying", 50)],
              q=0.01, hedge_bp=1.0, option_pct=2.0, at_expiry="roll")
    for r in (out.hedged, out.unhedged):
        np.testing.assert_allclose(sum(r.attribution[k] for k in ATTR_KEYS), r.daily_pnl, atol=1e-6)
        assert r.stats["total_pnl"] == pytest.approx(r.daily_pnl.sum())
        assert r.equity[-1] - 1_000_000.0 == pytest.approx(r.stats["total_pnl"])
    # Same benchmark B for both runs: the capital's untouched interest is in neither carry.
    idle = 1_000_000.0 * (np.exp(0.03 * (f.index[-1] - f.index[0]).days / 365) - 1)
    assert abs(out.unhedged.attribution["carry"].sum()) < 0.2 * idle


def test_replay_end_defaults_to_latest_date(monkeypatch):
    f = make_gbm_frame(300, s0=100.0, sigma=0.3, seed=5)
    monkeypatch.setattr(market, "load_market", lambda source, ticker: f)
    s = Settings()
    s.market.source, s.market.ticker = "polygon", "QQQ"
    assert s.replay.end is None
    s.replay.start = date(2020, 7, 1)
    res = sv.replay(RunRequest(settings=s, book=Book(legs=[Leg(kind="call", qty=1)])))
    assert res.end == f.index[-1].date() and res.dates[-1] == f.index[-1].date()
    s.replay.end = f.index[-50].date()
    assert sv.replay(RunRequest(settings=s, book=Book(legs=[Leg(kind="call", qty=1)]))).end == f.index[-50].date()
