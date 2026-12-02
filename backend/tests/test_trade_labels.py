"""D114 (02-pages §12.13): hedge rows say what happens to the short or long."""
import pytest

from backend.app.options.book import LegSpec
from backend.app.options.hedge import hedge_label
from backend.tests.conftest import make_gbm_frame
from backend.tests.test_hedge import run

EIGHT = [
    (0, -5, "Sell short"), (-5, -8, "Short more"), (-8, -3, "Buy to cover"), (-3, 0, "Buy to cover"),
    (0, 5, "Buy"), (5, 8, "Buy more"), (8, 3, "Sell"), (3, 0, "Sell"),
    (-4, 6, "Cover and go long"), (6, -4, "Sell and go short"),
]


@pytest.mark.parametrize("before,after,label", EIGHT)
def test_trade_label_table(before, after, label):
    assert hedge_label(before, after) == label


def test_trade_label_table_zero_tolerance():
    assert hedge_label(1e-10, -5) == "Sell short"       # |x| <= 1e-9 is 0
    assert hedge_label(-5, -1e-10) == "Buy to cover"
    assert hedge_label(5, 1e-10) == "Sell"


def test_trade_label_short_hedge():
    """A short put is long delta, so the hedge starts short; later trades shrink or grow that short."""
    f = make_gbm_frame(160, sigma=0.25, r=0.03, seed=3, q=0.02)
    h = run(f, specs=[LegSpec("put", -1, strike=102, tenor_days=30)], at_expiry="roll", q=0.02, rate_mode="data").hedged
    rows = [t for t in h.trades if t["kind"] == "underlying"]
    assert rows and rows[0]["label"] == "Sell short"
    assert all(t["label"] is None for t in h.trades if t["kind"] != "underlying")
    seen = set()
    for t in rows:
        before, after = t["shares_after"] - t["qty"], t["shares_after"]
        assert t["label"] == hedge_label(before, after)
        if before < 0 and after < 0:
            assert t["label"] == ("Buy to cover" if after > before else "Short more")
            seen.add(t["label"])
    assert seen == {"Buy to cover", "Short more"}
    assert all(t["action"] in ("Buy underlying", "Sell underlying") for t in rows)     # action unchanged
