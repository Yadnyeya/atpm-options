"""Roll event text shows the new leg's strike, not the spot (task T33)."""
from backend.app.options.book import LegSpec
from backend.tests.conftest import flat_frame
from backend.tests.test_hedge import run


def test_roll_detail_shows_new_strike():
    f = flat_frame(60)  # spot 100 throughout
    u = run(f, kind="index", specs=[LegSpec("put", 1, strike=105, tenor_days=30)],
            hedge_mode="none", at_expiry="roll").unhedged
    rolls = [e for e in u.events if e["type"] == "roll"]
    assert rolls and all(e["detail"].startswith("new strike 105 (105.0% of 100.00), expires ") for e in rolls)


def test_roll_detail_abs_strike():
    f = flat_frame(60)
    u = run(f, kind="index", specs=[LegSpec("call", 1, strike_mode="abs", strike=97.5, tenor_days=30)],
            hedge_mode="none", at_expiry="roll").unhedged
    rolls = [e for e in u.events if e["type"] == "roll"]
    assert rolls and all(e["detail"].startswith("new strike 98 (97.5% of 100.00), expires ") for e in rolls)
