from datetime import date

import pytest
from pydantic import ValidationError

from backend.app.options import schemas as s


def test_settings_defaults_match_architecture():
    st = s.Settings()
    assert st.market.source == "class" and st.market.ticker == "USATECH"
    assert st.market.multiplier == 100.0 and st.market.capital == 1_000_000.0
    assert st.market.rate_mode == "data" and st.market.rate_manual == 0.04 and st.market.q == 0.007
    assert st.pricing.tree_steps == 200
    assert st.vol.source == "vxn" and st.vol.realized_window == 20 and st.vol.ewma_lambda == 0.94
    assert st.vol.manual == 0.20 and st.vol.shift_pts == 0.0
    assert st.costs.hedge_bp == 1.0 and st.costs.option_pct == 2.0
    assert st.hedge.mode == "delta" and st.hedge.target == "zero"
    assert st.rebalance.trigger == "schedule" and st.rebalance.every_n == 1
    assert st.rebalance.unit == "rolls" and st.rebalance.band_units == 10.0
    assert st.replay.start is None and st.replay.end is None
    assert st.replay.at_expiry == "roll"
    assert st.replay.is_end == date(2023, 12, 31) and st.replay.oos_start == date(2024, 1, 1)
    assert st.var.methods == ["historical", "parametric", "monte_carlo"]
    assert st.var.levels == [0.95, 0.99] and st.var.horizon_days == 1 and st.var.window == 500
    assert st.var.mc_draws == 10_000 and st.var.seed == 42 and st.var.vol_shocks is True
    assert st.var.limit_pct == 2.0 and st.var.limit_level == 0.99
    assert st.stress.scenarios is None


def test_replay_start_defaults_to_none():
    assert s.Settings().replay.start is None and s.ReplaySettings().start is None


def test_list_defaults_not_shared():
    a, b = s.VarSettings(), s.VarSettings()
    a.levels.append(0.5)
    assert b.levels == [0.95, 0.99]


def test_leg_defaults():
    leg = s.Leg(kind="call", qty=-1)
    assert (leg.strike_mode, leg.strike, leg.tenor_days, leg.style) == ("pct", 100.0, 30, "european")


@pytest.mark.parametrize("model,kwargs", [
    (s.PricingSettings, {"tree_steps": 49}), (s.PricingSettings, {"tree_steps": 2001}),
    (s.VarSettings, {"window": 10}), (s.VarSettings, {"mc_draws": 1_000_000}),
    (s.VarSettings, {"limit_level": 1.0}), (s.RebalanceSettings, {"every_n": 0}),
    (s.VolSettings, {"ewma_lambda": 1.0}), (s.VolSettings, {"realized_window": 1}),
    (s.CostSettings, {"hedge_bp": -1}), (s.MarketSettings, {"capital": 0}),
    (s.Leg, {"kind": "call", "qty": 1, "tenor_days": 0}), (s.Leg, {"kind": "future", "qty": 1}),
    (s.GreeksRequest, {"book": {"legs": []}, "spot_range_pct": 95}),
    (s.PolygonFetchRequest, {"ticker": ""}),
])
def test_bounds_rejected(model, kwargs):
    with pytest.raises(ValidationError):
        model(**kwargs)


def test_run_request_round_trip():
    req = s.RunRequest(book=s.Book(legs=[s.Leg(kind="put", qty=2, strike=95)], as_of=date(2024, 5, 1)))
    back = s.RunRequest.model_validate_json(req.model_dump_json())
    assert back == req
    assert req.model_dump(mode="json")["book"]["as_of"] == "2024-05-01"


def test_greeks_request_extends_run_request():
    g = s.GreeksRequest(book={"legs": []})
    assert isinstance(g, s.RunRequest)
    assert (g.greek, g.spot_range_pct, g.later_days, g.leg_index) == ("delta", 20.0, 0, 0)


def test_sweep_request_values_bounds():
    run = {"book": {"legs": []}}
    with pytest.raises(ValidationError):
        s.SweepRequest(run=run, param="rebalance.every_n", values=[])
    with pytest.raises(ValidationError):
        s.SweepRequest(run=run, param="rebalance.every_n", values=list(range(13)))
    with pytest.raises(ValidationError):
        s.SweepRequest(run=run, param="vol.manual", values=[1])
    ok = s.SweepRequest(run=run, param="rebalance.trigger", values=["schedule", "band"])
    assert ok.objective == "hedge_error" and ok.window == "in_sample"


def test_leg_greeks_style_nullable():
    fields = dict(index=0, kind="underlying", style=None, strike=None, expiry=None, days_left=None,
                  price=100.0, delta=1.0, gamma=0.0, theta=0.0, vega=0.0, rho=0.0, value_usd=100.0,
                  delta_units=1.0, delta_usd=100.0, gamma_usd_1pct=0.0, theta_usd=0.0,
                  vega_usd_1pt=0.0, rho_usd_1pct=0.0)
    lg = s.LegGreeks(**fields)
    assert lg.style is None and lg.european_price is None and lg.early_exercise_premium is None


def test_result_models_have_listed_fields():
    assert list(s.RunStats.model_fields) == [
        "total_pnl", "pnl_std_ann", "max_drawdown_usd", "max_drawdown_pct", "sharpe", "hedge_error",
        "n_hedge_trades", "total_costs", "turnover", "n_rolls", "n_early_exercises"]
    assert list(s.VarResult.model_fields) == [
        "as_of", "spot_source", "window_used", "hedge_units", "rows", "histograms", "limit", "explain", "warnings"]
    assert "band_units" in s.ReplayResult.model_fields and "effective_start" in s.ReplayResult.model_fields
    assert list(s.PolygonFetchResult.model_fields) == ["ticker", "rows", "first_date", "last_date", "path"]


def test_default_preset_is_long_call():
    assert s.MetaResult.model_fields["default_preset"].default == "long_call"


def test_no_engine_imports():
    import inspect
    src = inspect.getsource(s)
    assert "backend.app.options." not in src and "from ." not in src


def test_vol_implied_field():
    assert s.VolSettings().implied is None
    ok = s.VolSettings(source="implied", implied=0.3)
    assert ok.implied == 0.3
    with pytest.raises(ValidationError):
        s.VolSettings(implied=0)


def test_class_source_rejects_other_tickers():
    with pytest.raises(ValidationError, match="the class source has only USATECH"):
        s.MarketSettings(source="class", ticker="AAPL")
    assert s.MarketSettings(source="class", ticker="USATECH").ticker == "USATECH"
    assert s.MarketSettings(source="polygon", ticker="AAPL").ticker == "AAPL"


def test_rebalance_default_is_rolls():
    r = s.RebalanceSettings()
    assert r.unit == "rolls" and r.every_n == 1
