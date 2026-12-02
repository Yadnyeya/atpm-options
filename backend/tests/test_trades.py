"""Trade record (D96, 02-pages §12.5): every cash movement of the hedged run is a row and the rows reconcile."""
import numpy as np

from backend.app.options.book import LegSpec
from backend.tests.conftest import make_gbm_frame
from backend.tests.test_hedge import run

SPECS = [LegSpec("put", 1, strike=102, tenor_days=30), LegSpec("call", -1, strike=104, tenor_days=30)]
OVER = dict(specs=SPECS, at_expiry="roll", hedge_bp=5.0, option_pct=1.0, q=0.02, rate_mode="data")


def hedged_multi_roll():
    f = make_gbm_frame(160, sigma=0.25, r=0.03, seed=3, q=0.02)
    return f, run(f, **OVER).hedged


def test_trades_cover_every_cash_movement():
    f, h = hedged_multi_roll()
    assert h.stats["n_rolls"] >= 4 and h.stats["n_hedge_trades"] > 10
    tc = h.trade_check
    assert abs(sum(t["cash"] for t in h.trades) - tc["cash_sum"]) < 1e-6
    assert abs(sum(t["fee"] for t in h.trades) - tc["fees_sum"]) < 1e-6
    assert tc["interest_sum"] != 0 and tc["dividends_sum"] != 0 and tc["fees_sum"] > 0
    r = f.rate.to_numpy(float)
    gaps = np.diff(f.index.values).astype("timedelta64[D]").astype(float)
    bench_last = 1_000_000.0 * np.exp(np.sum(r[:-1] * gaps / 365.0))
    raw_last = h.equity[-1] + bench_last - 1_000_000.0       # equity is over cash (D95): add the benchmark back
    total = (tc["capital"] + tc["cash_sum"] - tc["fees_sum"] + tc["interest_sum"] + tc["dividends_sum"]
             + tc["final_positions_value"])
    assert abs(total - raw_last) < 0.01
    assert abs(tc["final_equity"] - total) < 1e-6
    assert abs(tc["difference"]) < 0.01 and abs(tc["final_equity"] - tc["engine_equity"] - tc["difference"]) < 1e-9
    assert abs(tc["engine_equity"] - raw_last) < 1e-6


def test_trades_include_day0_buy_and_each_roll():
    f, h = hedged_multi_roll()
    buys = [t for t in h.trades if t["action"] in ("Buy option", "Sell option")]
    day0 = [t for t in buys if t["date"] == f.index[0].date()]
    assert sorted(t["leg_index"] for t in day0) == [0, 1]
    rolls = [e for e in h.events if e["type"] == "roll"]
    assert len(buys) == len(SPECS) + len(rolls)
    for e in rolls:
        same = [t for t in h.trades if t["date"] == e["date"] and t["leg_index"] == e["leg_index"]]
        assert [t["action"] for t in same][:2] in (["Settle option", "Buy option"], ["Settle option", "Sell option"])
    assert sum(t["action"] == "Settle option" for t in h.trades) >= len(rolls)


def test_hedge_trade_rows_match_hedge_units():
    f, h = hedged_multi_roll()
    dh = np.diff(np.concatenate([[0.0], h.hedge_units]))
    for i, d in enumerate(f.index):
        qty = sum(t["qty"] for t in h.trades if t["date"] == d.date() and t["kind"] == "underlying")
        assert abs(qty - dh[i]) < 1e-9
    last = [t for t in h.trades if t["kind"] == "underlying"][-1]
    assert abs(last["shares_after"] - h.hedge_units[-1]) < 1e-9
    for t in h.trades:
        if t["kind"] == "underlying":
            assert t["action"] == ("Buy underlying" if t["qty"] > 0 else "Sell underlying")
            assert abs(t["cash"] + t["qty"] * t["spot"]) < 1e-9 and t["price"] == t["spot"]
            assert t["strike"] is None and t["expiry"] is None and t["vol"] is None and t["delta"] is None


def test_trade_row_option_buy_cash_sign():
    f, h = hedged_multi_roll()
    longs = [t for t in h.trades if t["action"] == "Buy option"]
    shorts = [t for t in h.trades if t["action"] == "Sell option"]
    assert longs and shorts
    for t in longs:
        assert t["qty"] > 0 and t["cash"] < 0 and abs(t["cash"] + t["qty"] * 100.0 * t["price"]) < 1e-6
        assert abs(t["fee"] - abs(t["cash"]) * 0.01) < 1e-6
    for t in shorts:
        assert t["qty"] < 0 and t["cash"] > 0 and abs(t["cash"] + t["qty"] * 100.0 * t["price"]) < 1e-6
    assert all(t["fee"] >= 0 and t["strike"] is not None and t["expiry"] is not None for t in longs + shorts)


def test_option_rows_carry_per_unit_delta():
    f, h = hedged_multi_roll()
    for t in h.trades:
        if t["kind"] == "put":
            assert -1.0 <= t["delta"] <= 0.0
        elif t["kind"] == "call":
            assert 0.0 <= t["delta"] <= 1.0
        assert t["spot"] == f.close.loc[str(t["date"])]


def test_cum_pnl_only_on_settle_rows():
    _, h = hedged_multi_roll()
    settles = [t for t in h.trades if t["action"] in ("Settle option", "Exercise option")]
    assert settles
    assert all(t["cum_pnl"] is not None for t in settles)
    assert all(t["cum_pnl"] is None for t in h.trades if t["action"] not in ("Settle option", "Exercise option"))


def test_cum_pnl_matches_over_cash_equity():
    f, h = hedged_multi_roll()
    pos = {d.date(): i for i, d in enumerate(f.index)}
    settles = [t for t in h.trades if t["cum_pnl"] is not None]
    for t in settles:
        assert abs(t["cum_pnl"] - (h.equity[pos[t["date"]]] - 1_000_000.0)) < 1e-6
    last = settles[-1]
    if pos[last["date"]] == len(f) - 1:
        assert abs(last["cum_pnl"] - h.stats["total_pnl"]) < 1e-6
