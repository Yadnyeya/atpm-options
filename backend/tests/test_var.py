"""VaR / ES / stress tests (task T11, brief p4, 01-architecture §7.5–§7.7)."""
import time
from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from backend.app.options import var as vr
from backend.app.options.book import LegSpec, open_legs, preset_legs, value_book
from backend.app.options.market import load_market


def cfg(**over) -> vr.VarConfig:
    base = dict(methods=["historical", "parametric", "monte_carlo"], levels=[0.95, 0.99], horizon_days=1, window=500,
                mc_draws=10_000, seed=42, vol_shocks=True, limit_pct=2.0, limit_level=0.99, capital=1_000_000.0,
                mult=100.0, steps=200, q=0.007, hedge_mode="delta")
    base.update(over)
    return vr.VarConfig(**base)


@pytest.fixture(scope="module")
def mkt():
    f = load_market("class", "USATECH")
    sigma = f.vxn.rename("sigma")
    dsigma = f.vxn.diff().rename("dsigma")
    as_of = f.index[-1].date()
    return f, sigma, dsigma, as_of, float(f.close.iloc[-1]), float(sigma.iloc[-1]), float(f.rate.iloc[-1])


def legs_for(specs, mkt, kind="index"):
    f, _, _, as_of, S, _, _ = mkt
    return open_legs(specs, as_of, S, kind)


def run(mkt, specs, kind="index", **over):
    f, sigma, dsigma, as_of, S, s0, r = mkt
    return vr.run_var(f, sigma, dsigma, legs_for(specs, mkt, kind), as_of, r, cfg(**over))


def straddle():
    return preset_legs("short_straddle", 100.0)


def row(out, method, level, book):
    return next(x for x in out.rows if x.method == method and x.level == level and x.book == book)


def test_historical_var_is_empirical_quantile():
    losses = np.arange(1.0, 101.0)
    v, es = vr.var_es(losses, 0.95)
    assert v == pytest.approx(np.quantile(losses, 0.95))
    assert es == pytest.approx(losses[losses >= v].mean())
    assert type(v) is float and type(es) is float


def test_rows_order_and_keys(mkt):
    out = run(mkt, straddle())
    assert len(out.rows) == 16
    assert [(x.method, x.level, x.book) for x in out.rows[:4]] == [
        ("historical", 0.95, "unhedged"), ("historical", 0.95, "hedged"),
        ("historical", 0.99, "unhedged"), ("historical", 0.99, "hedged")]
    assert [x.method for x in out.rows[4::4]] == ["delta_normal", "delta_gamma", "monte_carlo"]
    assert set(out.hist_losses) == {"historical_unhedged", "historical_hedged", "monte_carlo_unhedged", "monte_carlo_hedged"}
    assert len(out.hist_losses["monte_carlo_unhedged"]) == 10_000
    assert out.window_used == 500 and out.warnings == [] and out.as_of == mkt[3]
    for x in out.rows:
        assert x.var_pct == pytest.approx(x.var_usd / 1_000_000 * 100)
        assert x.es_pct == pytest.approx(x.es_usd / 1_000_000 * 100)


def test_methods_subset(mkt):
    out = run(mkt, straddle(), methods=["parametric"])
    assert {x.method for x in out.rows} == {"delta_normal", "delta_gamma"} and len(out.rows) == 8
    assert out.hist_losses == {}
    assert out.limit["level"] == 0.99          # limit still from historical unhedged


def test_es_ge_var(mkt):
    for x in run(mkt, straddle()).rows:
        assert x.es_usd >= x.var_usd - 1e-9


def test_delta_normal_linear_book(mkt):
    f, _, dsigma, as_of, S, _, _ = mkt
    out = run(mkt, [LegSpec("underlying", 100)], methods=["parametric"], vol_shocks=False)
    x, _, _, _ = vr.window_changes(f, dsigma, as_of, 500, 1)
    dS = S * (np.exp(x) - 1)
    exp = norm.ppf(0.99) * 100 * np.std(dS, ddof=1) - 100 * np.mean(dS)
    assert row(out, "delta_normal", 0.99, "unhedged").var_usd == pytest.approx(exp, rel=1e-6)


def test_mc_close_to_parametric_linear(mkt):
    out = run(mkt, [LegSpec("underlying", 100)], methods=["parametric", "monte_carlo"], vol_shocks=False,
              mc_draws=200_000)
    dn = row(out, "delta_normal", 0.99, "unhedged").var_usd
    mc = row(out, "monte_carlo", 0.99, "unhedged").var_usd
    assert abs(mc - dn) / dn < 0.02


def test_delta_gamma_differs_for_short_gamma(mkt):
    out = run(mkt, straddle(), methods=["parametric"])
    assert row(out, "delta_gamma", 0.99, "unhedged").var_usd > row(out, "delta_normal", 0.99, "unhedged").var_usd


def test_hedged_var_lower_for_delta_heavy_book(mkt):
    out = run(mkt, [LegSpec("call", 1, strike=80)], methods=["historical"])
    assert row(out, "historical", 0.99, "hedged").var_usd < row(out, "historical", 0.99, "unhedged").var_usd
    assert out.hedge_units < -90


def test_hedge_mode_none_hedged_equals_unhedged(mkt):
    out = run(mkt, straddle(), hedge_mode="none")
    assert out.hedge_units == 0.0
    for m in ("historical", "delta_normal", "delta_gamma", "monte_carlo"):
        assert row(out, m, 0.99, "hedged").var_usd == pytest.approx(row(out, m, 0.99, "unhedged").var_usd)


def test_vol_shocks_off_holds_vol(mkt):
    f, sigma, dsigma, as_of, S, s0, r = mkt
    legs = legs_for(straddle(), mkt)
    x, y, _, _ = vr.window_changes(f, dsigma, as_of, 500, 1)
    off = vr.full_reval_pnl(legs, S, s0, r, x, y, 0.0, cfg(vol_shocks=False), as_of)
    zero = vr.full_reval_pnl(legs, S, s0, r, x, np.zeros_like(y), 0.0, cfg(vol_shocks=True), as_of)
    np.testing.assert_allclose(off, zero, rtol=1e-12)


def test_horizon_scales(mkt):
    f, _, dsigma, as_of, *_ = mkt
    x1, y1, _, _ = vr.window_changes(f, dsigma, as_of, 500, 1)
    x5, y5, w, _ = vr.window_changes(f, dsigma, as_of, 500, 5)
    assert len(x5) == 496 and w == []
    assert x5[0] == pytest.approx(x1[:5].sum()) and y5[-1] == pytest.approx(y1[-5:].sum())
    assert run(mkt, straddle(), horizon_days=5, methods=["historical"]).window_used == 496


def test_horizon_decay_applied(mkt):
    f, sigma, dsigma, as_of, S, s0, r = mkt
    legs = legs_for(straddle(), mkt)
    z = np.zeros(3)
    pnl = vr.full_reval_pnl(legs, S, s0, r, z, z, 0.0, cfg(horizon_days=5), as_of)
    kw = dict(mult=100.0, steps=200, greeks=False)
    exp = (value_book(legs, S, s0, r, 0.007, as_of, decay_years=5 / 252, **kw).value[0]
           - value_book(legs, S, s0, r, 0.007, as_of, **kw).value[0])
    np.testing.assert_allclose(pnl, exp, rtol=1e-10)


def test_short_window_uses_available(mkt):
    f, sigma, dsigma, *_ = mkt
    as_of = date(2021, 3, 1)
    S = float(f.close.loc["2021-03-01"])
    legs = open_legs(straddle(), as_of, S, "index")
    out = vr.run_var(f, sigma, dsigma, legs, as_of, 0.001, cfg(methods=["historical"]))
    assert out.window_used < 500
    assert len(out.warnings) == 1 and out.warnings[0].startswith(f"VaR window has {out.window_used} days")


def test_window_too_small_raises(mkt):
    f, sigma, dsigma, *_ = mkt
    with pytest.raises(ValueError, match="VaR window has fewer than 2 observations"):
        vr.window_changes(f, dsigma, date(2020, 7, 2), 500, 1)


def test_mc_seeded_repeatable(mkt):
    a = run(mkt, straddle(), methods=["monte_carlo"], seed=7)
    b = run(mkt, straddle(), methods=["monte_carlo"], seed=7)
    c = run(mkt, straddle(), methods=["monte_carlo"], seed=8)
    assert [x.var_usd for x in a.rows] == [x.var_usd for x in b.rows]
    assert [x.var_usd for x in a.rows] != [x.var_usd for x in c.rows]


def test_stress_instant_shock_static_hedge(mkt):
    f, sigma, dsigma, as_of, S, s0, r = mkt
    legs = legs_for(straddle(), mkt)
    sc = [{"name": "Custom", "spot_pct": -10.0, "vol_pts": 15.0, "days": 1}]
    h = 37.5
    out = vr.run_stress(legs, S, s0, r, h, sc, 100.0, 0.007, 200, as_of)
    kw = dict(mult=100.0, steps=200, greeks=False)
    base = value_book(legs, S, s0, r, 0.007, as_of, **kw).value[0]
    shocked = value_book(legs, S * 0.9, s0 + 0.15, r, 0.007, as_of, decay_years=1 / 365, **kw).value[0]
    assert out[0]["name"] == "Custom" and out[0]["days"] == 1
    assert out[0]["pnl_unhedged"] == pytest.approx(shocked - base, rel=1e-10)
    assert out[0]["pnl_hedged"] == pytest.approx(shocked - base + h * (-0.1 * S), rel=1e-10)


def test_stress_per_leg_sigma(mkt):
    """A leg with ratio 1.2 is priced at 1.2 x sigma, and a shock adds the points to that (D107)."""
    f, sigma, dsigma, as_of, S, s0, r = mkt
    spec = replace(preset_legs("long_call", 100.0)[0], vol_ratio=1.2)
    legs = legs_for([spec], mkt)
    out = vr.run_stress(legs, S, s0, r, 0.0, [{"name": "v", "spot_pct": 0.0, "vol_pts": 10.0, "days": 0}], 100.0, 0.007, 200, as_of)
    kw = dict(mult=100.0, steps=200, greeks=False)
    base = value_book(legs, S, s0, r, 0.007, as_of, **kw).value[0]
    shocked = value_book(legs_for([replace(spec, vol_ratio=1.0)], mkt), S, 1.2 * s0 + 0.10, r, 0.007, as_of, **kw).value[0]
    assert out[0]["pnl_unhedged"] == pytest.approx(shocked - base, rel=1e-10)


def test_stress_row_spot_after(mkt):
    f, sigma, dsigma, as_of, S, s0, r = mkt
    legs = legs_for(straddle(), mkt)
    sc = [{"name": "Down", "spot_pct": -10.0, "vol_pts": 15.0, "days": 1}, {"name": "Up", "spot_pct": 15.0, "vol_pts": 0.0, "days": 0}]
    out = vr.run_stress(legs, S, s0, r, 0.0, sc, 100.0, 0.007, 200, as_of)
    assert out[0]["spot_after"] == pytest.approx(S * 0.9, rel=1e-12)
    assert out[1]["spot_after"] == pytest.approx(S * 1.15, rel=1e-12)


def test_limit_breach_text(mkt):
    out = run(mkt, straddle(), methods=["historical"], limit_pct=0.0001)
    lim = out.limit
    assert lim["breach"] is True and lim["level"] == 0.99 and lim["limit_pct"] == 0.0001
    assert lim["var_usd"] == pytest.approx(row(out, "historical", 0.99, "unhedged").var_usd)
    assert lim["text"] == f"VaR99 {lim['var_pct']:.1f}% of capital > 0.0% limit"
    ok = run(mkt, straddle(), methods=["historical"], limit_pct=100.0).limit
    assert ok["breach"] is False and ok["text"] == f"VaR99 {ok['var_pct']:.1f}% of capital, within 100.0% limit"


def test_var_speed_default(mkt):
    t0 = time.perf_counter()
    run(mkt, straddle())
    assert time.perf_counter() - t0 < 2.0


@pytest.mark.american
def test_var_speed_american(mkt):
    t0 = time.perf_counter()
    run(mkt, straddle(), kind="stock")
    assert time.perf_counter() - t0 < 10.0      # D42: 20k American tree revaluations for MC


def test_var_explain_matches_delta_normal_rows(mkt):
    """D109: z * sd_pnl - mu_pnl is the delta-normal VaR, per book and level (one formula, `parametric`)."""
    out = run(mkt, straddle(), levels=[0.95, 0.99])
    ex = out.explain
    for book in ("unhedged", "hedged"):
        for level in (0.95, 0.99):
            b = ex["books"][book]
            dn = row(out, "delta_normal", level, book)
            assert ex["z"][str(level)] * b["sd_pnl"] - b["mu_pnl"] == pytest.approx(dn.var_usd, abs=1e-6)
            assert (b["sd_pnl"] * norm.pdf(ex["z"][str(level)]) / (1 - level) - b["mu_pnl"]) == pytest.approx(dn.es_usd, abs=1e-6)
    assert ex["z"]["0.95"] == pytest.approx(norm.ppf(0.95))


def test_var_explain_tail_days_and_pdf(mkt):
    """D110: pdf_z is norm.pdf(z) per level; tail_days counts the historical losses >= that book's historical VaR."""
    out = run(mkt, straddle(), levels=[0.95, 0.99])
    ex = out.explain
    for level in (0.95, 0.99):
        assert ex["pdf_z"][str(level)] == pytest.approx(norm.pdf(norm.ppf(level)))
        for book in ("unhedged", "hedged"):
            var = row(out, "historical", level, book).var_usd
            n = int((out.hist_losses[f"historical_{book}"] >= var).sum())
            assert ex["tail_days"][book][str(level)] == n >= 1
            assert n < ex["window_used"]
    assert run(mkt, straddle(), methods=["parametric"]).explain["tail_days"] == {}


def test_var_explain_vega_per_point(mkt):
    """D110 fix: net_vega is per 1.00 of sigma; net_vega_1pt is $ per vol point, the Book's vega_usd_1pt conversion."""
    from backend.app.options.service import _net
    f, sigma, dsigma, as_of, S, s0, r = mkt
    legs = legs_for(straddle(), mkt, "index")
    out = vr.run_var(f, sigma, dsigma, legs, as_of, r, cfg())
    ex = out.explain
    assert ex["net_vega"] != 0 and ex["net_vega_1pt"] == pytest.approx(ex["net_vega"] / 100)
    book = value_book(legs, S, s0, r, cfg().q, as_of, mult=cfg().mult, steps=cfg().steps, decay_years=0.0, greeks=True)
    assert ex["net_vega_1pt"] == pytest.approx(_net(book, S).vega_usd_1pt)


def test_delta_normal_ignores_vega(mkt):
    """D111: two books with the same delta and theta but different vega give equal delta-normal VaR/ES, vol_shocks on."""
    f, sigma, dsigma, as_of, S, s0, r = mkt
    x, y, _, _ = vr.window_changes(f, dsigma, as_of, 500, 1)
    a = {"delta_units": 12.0, "gamma": 0.2, "theta": -300.0, "vega": 50.0}
    b = {**a, "vega": 90_000.0}
    pa, pb = (vr.parametric(n, S, x, y, 0.95, 1, True) for n in (a, b))
    assert pa["delta_normal"] == pytest.approx(pb["delta_normal"])
    assert pa["moments"] == pytest.approx(pb["moments"])
    assert pa["delta_gamma"] != pytest.approx(pb["delta_gamma"])        # delta-gamma keeps its vega term


def test_delta_normal_hedged_is_theta_only(mkt):
    """D111: a delta-hedged book has no delta-normal risk: sd_pnl 0 and VaR = -mu_pnl."""
    out = run(mkt, straddle(), levels=[0.95, 0.99])
    h = out.explain["books"]["hedged"]
    assert h["sd_pnl"] == pytest.approx(0.0, abs=1e-9)
    for level in (0.95, 0.99):
        assert row(out, "delta_normal", level, "hedged").var_usd == pytest.approx(-h["mu_pnl"], abs=1e-6)


def test_var_explain_window_dates_and_inputs(mkt):
    f, sigma, dsigma, as_of, S, s0, r = mkt
    out = run(mkt, straddle(), methods=["historical"])
    ex = out.explain
    assert ex["window_used"] == out.window_used and ex["horizon_days"] == 1 and ex["capital"] == 1_000_000.0
    assert ex["window_first"] <= ex["window_last"] <= as_of
    assert ex["spot"] == pytest.approx(S) and ex["sigma"] == pytest.approx(s0)
    n = ((f.index >= pd.Timestamp(ex["window_first"])) & (f.index <= pd.Timestamp(ex["window_last"]))).sum()
    assert n == ex["window_used"]       # horizon 1: one return per day in the window
    assert ex["var_dS"] > 0 and ex["var_dsigma"] > 0 and abs(ex["cov_dS_dsigma"]) <= (ex["var_dS"] * ex["var_dsigma"]) ** 0.5 + 1e-9


def test_var_explain_hedged_delta_is_net_plus_hedge(mkt):
    ex = run(mkt, straddle()).explain
    assert ex["books"]["unhedged"]["delta_units"] == pytest.approx(ex["net_delta_units"])
    assert ex["books"]["hedged"]["delta_units"] == pytest.approx(ex["net_delta_units"] + ex["hedge_units"])
    assert abs(ex["books"]["hedged"]["delta_units"]) < 1e-9          # delta hedge zeroes the delta
    none = run(mkt, straddle(), hedge_mode="none").explain
    assert none["hedge_units"] == 0.0 and none["books"]["hedged"]["delta_units"] == pytest.approx(none["net_delta_units"])
    off = run(mkt, straddle(), vol_shocks=False).explain
    assert off["books"]["unhedged"]["sd_pnl"] > 0 and off["var_dsigma"] > 0   # the variance is reported; the vega term is just off
