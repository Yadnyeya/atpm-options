from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_health_ok():
    r = client.get("/api/v1/options/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_meta_200():
    r = client.get("/api/v1/options/meta", params={"source": "class", "ticker": "USATECH"})
    assert r.status_code == 200
    j = r.json()
    assert j["first_date"] == "2020-07-01" and j["defaults"]["var"]["window"] == 500 and len(j["presets"]) == 16


def test_meta_bad_ticker_400():
    r = client.get("/api/v1/options/meta", params={"source": "class", "ticker": "AAPL"})
    assert r.status_code == 400 and r.json()["detail"] == "The class file holds USATECH only"


def _straddle():
    return {"legs": [{"kind": "call", "qty": -1}, {"kind": "put", "qty": -1}]}


def test_greeks_default_200():
    r = client.post("/api/v1/options/greeks", json={"book": _straddle()})
    assert r.status_code == 200
    j = r.json()
    assert len(j["legs"]) == 2 and j["as_of"] == "2025-06-30" and len(j["greek_vs_spot"]["x"]) == 101


def test_greeks_as_of_outside_400():
    r = client.post("/api/v1/options/greeks", json={"book": {**_straddle(), "as_of": "2019-01-02"}})
    assert r.status_code == 400 and r.json()["detail"].startswith("As-of date must be between")


def test_greeks_bad_input_422():
    r = client.post("/api/v1/options/greeks", json={"book": _straddle(), "spot_range_pct": 200})
    assert r.status_code == 422


# ---- /replay, /var, /sweep, /polygon/fetch (task T18) ----
import numpy as np
import pandas as pd

from backend.app.options import market as mk
from backend.app.options import polygon as pg


_START = {"replay": {"start": "2020-07-01"}}


def test_replay_default_200():
    r = client.post("/api/v1/options/replay", json={"settings": _START, "book": _straddle()})
    assert r.status_code == 200
    j = r.json()
    n = len(j["dates"])
    for k in ("spot", "sigma", "equity_hedged", "equity_unhedged", "daily_pnl_hedged", "daily_pnl_unhedged",
              "net_delta_before", "net_delta_after", "hedge_units", "rebalanced"):
        assert len(j[k]) == n, k
    assert set(j["attribution"]) == {"delta", "gamma", "theta", "vega", "hedge", "carry", "costs", "residual"}
    assert j["stats_hedged"]["n_hedge_trades"] > 0 and j["stats_unhedged"]["n_hedge_trades"] == 0
    assert j["effective_start"] == "2020-07-01" and j["end"] == "2025-06-30" and j["band_units"] == 10.0
    rolls = {e["date"] for e in j["events"] if e["type"] == "roll"}
    assert rolls
    m = j["monthly"]
    assert len(m["cycle_end"]) >= 2 and m["years"] == sorted(m["years"]) and m["years"]
    assert set(m["cycle_end"]) <= rolls


def test_replay_without_start_is_422():
    r = client.post("/api/v1/options/replay", json={"book": _straddle()})
    assert r.status_code == 400 and r.json()["detail"] == "Pick a start date to run the backtest"


def test_replay_start_after_end_is_422():
    s = {"replay": {"start": "2025-01-02", "end": "2024-03-01"}}
    r = client.post("/api/v1/options/replay", json={"settings": s, "book": _straddle()})
    assert r.status_code == 400 and r.json()["detail"] == "Start must be before End"
    s = {"replay": {"start": "2025-07-01"}}
    r = client.post("/api/v1/options/replay", json={"settings": s, "book": _straddle()})
    assert r.status_code == 400 and r.json()["detail"] == "Start must be before End"


def test_replay_window_too_short_400():
    s = {"replay": {"start": "2024-03-01", "end": "2024-03-01"}}
    r = client.post("/api/v1/options/replay", json={"settings": s, "book": _straddle()})
    assert r.status_code == 400 and r.json()["detail"] == "Replay window has fewer than 2 trading days"


def test_var_default_200():
    r = client.post("/api/v1/options/var", json={"book": _straddle()})
    assert r.status_code == 200
    j = r.json()
    assert len(j["rows"]) == 16 and "stress" not in j   # D107: stress moved to /replay
    assert set(j["histograms"]) == {"historical_unhedged", "historical_hedged", "monte_carlo_unhedged", "monte_carlo_hedged"}
    h = j["histograms"]["historical_unhedged"]
    assert len(h["counts"]) == 50 and len(h["bin_edges"]) == 51 and sum(h["counts"]) == j["window_used"]
    assert set(j["limit"]) == {"var_usd", "var_pct", "limit_pct", "level", "breach", "text"}
    ex = j["explain"]
    assert set(ex["books"]) == {"unhedged", "hedged"} and set(ex["z"]) == {"0.95", "0.99"} and ex["window_used"] == j["window_used"]


def test_var_methods_subset():
    s = {"var": {"methods": ["historical"]}}
    j = client.post("/api/v1/options/var", json={"settings": s, "book": _straddle()}).json()
    assert {x["method"] for x in j["rows"]} == {"historical"} and len(j["rows"]) == 4


def test_var_inputs_bounded_422():
    for bad in ({"mc_draws": 1_000_000}, {"window": 10}):
        r = client.post("/api/v1/options/var", json={"settings": {"var": bad}, "book": _straddle()})
        assert r.status_code == 422


def test_var_domain_errors_400():
    r = client.post("/api/v1/options/var", json={"settings": {"var": {"methods": []}}, "book": _straddle()})
    assert r.status_code == 400 and r.json()["detail"] == "Pick at least one VaR method"
    r = client.post("/api/v1/options/var", json={"settings": {"var": {"levels": [1.5]}}, "book": _straddle()})
    assert r.status_code == 400 and r.json()["detail"] == "VaR levels must be between 0 and 1"


def test_sweep_default_200():
    body = {"run": {"book": _straddle()}, "param": "rebalance.every_n", "values": [1, 5]}
    r = client.post("/api/v1/options/sweep", json=body)
    assert r.status_code == 200
    j = r.json()
    assert j["window"] == "in_sample" and j["start"] == "2020-07-01" and j["end"] == "2023-12-31"
    assert [x["value"] for x in j["rows"]] == [1, 5] and j["best_value"] in (1, 5)


def test_sweep_oos_single_value():
    body = {"run": {"book": _straddle()}, "param": "rebalance.every_n", "values": [5], "window": "out_of_sample"}
    j = client.post("/api/v1/options/sweep", json=body).json()
    assert j["start"] == "2024-01-01" and j["end"] == "2025-06-30" and len(j["rows"]) == 1 and j["best_value"] == 5


def test_sweep_bad_values_400():
    body = {"run": {"book": _straddle()}, "param": "rebalance.every_n", "values": [0]}
    r = client.post("/api/v1/options/sweep", json=body)
    assert r.status_code == 400 and r.json()["detail"] == "every_n values must be whole numbers of at least 1"


def _bars(n=100):
    idx = pd.bdate_range("2024-11-26", periods=n, name="date")
    c = 500 + np.arange(n, dtype=float)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=idx)


def test_polygon_fetch_uses_cache(monkeypatch):
    calls = []
    monkeypatch.setattr(pg, "load_or_fetch", lambda t, refresh=False, **kw: calls.append((t, refresh)) or _bars())
    cleared = []
    monkeypatch.setattr(mk, "clear_cache", lambda source=None, ticker=None: cleared.append((source, ticker)))
    r = client.post("/api/v1/options/polygon/fetch", json={"ticker": "qqq"})
    assert r.status_code == 200
    j = r.json()
    assert j == {"ticker": "QQQ", "rows": 100, "first_date": "2024-11-26", "last_date": str(_bars().index[-1].date()),
                 "path": "data/polygon/QQQ_day.parquet"}
    assert calls == [("QQQ", False)] and cleared == []
    client.post("/api/v1/options/polygon/fetch", json={"ticker": "QQQ", "refresh": True})
    assert calls[-1] == ("QQQ", True) and cleared == [("polygon", "QQQ")]


def test_polygon_fetch_error_400(monkeypatch):
    def boom(t, refresh=False, **kw):
        raise RuntimeError("Your Polygon plan does not cover ZZZ (403)")
    monkeypatch.setattr(pg, "load_or_fetch", boom)
    r = client.post("/api/v1/options/polygon/fetch", json={"ticker": "ZZZ"})
    assert r.status_code == 400 and r.json()["detail"] == "Your Polygon plan does not cover ZZZ (403)"


def test_meta_start_two_years_back():
    j = client.get("/api/v1/options/meta", params={"source": "class", "ticker": "USATECH"}).json()
    frame = mk.load_market("class", "USATECH")
    last = frame.index[-1]
    want = frame.index[frame.index >= last - pd.DateOffset(years=2)][0]
    assert j["defaults"]["replay"]["start"] == str(want.date()) and j["defaults"]["replay"]["is_start"] == "2020-07-01"
    assert pd.Timestamp(j["defaults"]["replay"]["start"]) in frame.index and want >= last - pd.DateOffset(years=2)
    assert j["defaults"]["replay"]["start"] > j["first_date"]


def test_meta_start_clamped_to_first_date(monkeypatch):
    bars = _bars(80)            # about 4 months of bars
    monkeypatch.setattr(mk.polygon, "load_or_fetch", lambda t, refresh=False, **kw: bars)
    monkeypatch.setattr(mk.fred, "load", lambda s: pd.Series(20.0, index=pd.bdate_range("2024-11-01", "2025-12-31")).rename(s))
    monkeypatch.setattr(pg, "fetch_dividend_yield", lambda t, as_of, close, **kw: 0.0)
    mk.clear_cache()
    try:
        j = client.get("/api/v1/options/meta", params={"source": "polygon", "ticker": "qqq"}).json()
    finally:
        mk.clear_cache()
    assert j["defaults"]["replay"]["start"] == j["first_date"] == str(bars.index[0].date())


def test_meta_polygon_d41(monkeypatch):
    bars = _bars(80)            # ends 2025-03-14, before the Apr 2025 stress dates
    monkeypatch.setattr(mk.polygon, "load_or_fetch", lambda t, refresh=False, **kw: bars)
    fred = pd.Series(20.0, index=pd.bdate_range("2024-11-01", "2025-12-31"))
    monkeypatch.setattr(mk.fred, "load", lambda s: fred.rename(s))
    monkeypatch.setattr(pg, "fetch_dividend_yield", lambda t, as_of, close, **kw: 0.0123)
    mk.clear_cache()
    try:
        r = client.get("/api/v1/options/meta", params={"source": "polygon", "ticker": "qqq"})
    finally:
        mk.clear_cache()
    assert r.status_code == 200
    j = r.json()
    rp, idx = j["defaults"]["replay"], bars.index
    assert j["underlying_kind"] == "stock" and j["defaults"]["market"]["source"] == "polygon"
    assert j["defaults"]["market"]["ticker"] == "QQQ" and j["defaults"]["market"]["q"] == 0.0123
    assert rp["start"] == rp["is_start"] == str(idx[0].date()) and rp["end"] is None and rp["oos_end"] == str(idx[-1].date())
    assert rp["is_end"] == str(idx[56].date()) and rp["oos_start"] == str(idx[57].date())
    assert [s["name"] for s in j["stress_defaults"]] == ["Apr 2025 tariff selloff", "Custom"]   # D106: the crash list; the faked FRED series covers only that window
