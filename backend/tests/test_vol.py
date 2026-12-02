import numpy as np
import pandas as pd
import pytest

from backend.app.options import vol
from backend.tests.conftest import make_gbm_frame

KW = dict(realized_window=20, ewma_lambda=0.94, manual=0.2, shift_pts=0.0)


@pytest.fixture
def frame():
    f = make_gbm_frame(120, sigma=0.25, seed=3)
    f["vxn"] = np.linspace(0.15, 0.35, len(f))
    return f


def test_vxn_source_is_column(frame):
    s = vol.vol_series(frame, "vxn", **KW)
    assert s.name == "sigma"
    assert s.index.equals(frame.index)
    np.testing.assert_allclose(s.to_numpy(), frame.vxn.to_numpy())


def test_realized_matches_rolling_std(frame):
    s = vol.vol_series(frame, "realized", **KW)
    exp = frame.log_return.rolling(20, min_periods=20).std(ddof=1) * np.sqrt(252)
    assert s.iloc[:20].isna().all()
    assert not np.isnan(s.iloc[20])
    np.testing.assert_allclose(s.iloc[20:].to_numpy(), exp.iloc[20:].to_numpy(), rtol=1e-12)


def test_ewma_seed_and_recursion(frame):
    s = vol.vol_series(frame, "ewma", **KW)
    r = frame.log_return.to_numpy()
    v = np.var(r[1:21], ddof=1)
    assert s.iloc[:20].isna().all()
    assert s.iloc[20] == pytest.approx(np.sqrt(252 * v), rel=1e-12)
    for t in range(21, 25):
        v = 0.94 * v + 0.06 * r[t] ** 2
        assert s.iloc[t] == pytest.approx(np.sqrt(252 * v), rel=1e-12)


def test_manual_constant(frame):
    s = vol.vol_series(frame, "manual", **{**KW, "manual": 0.33})
    assert (s == 0.33).all()


def test_shift_adds_points(frame):
    base = vol.vol_series(frame, "vxn", **KW)
    up = vol.vol_series(frame, "vxn", **{**KW, "shift_pts": 5.0})
    np.testing.assert_allclose((up - base).to_numpy(), 0.05, atol=1e-12)


def test_floor_applies(frame):
    s = vol.vol_series(frame, "vxn", **{**KW, "shift_pts": -50.0})
    assert (s == vol.VOL_FLOOR).all()
    assert vol.VOL_FLOOR == 0.01 and vol.TRADING_DAYS == 252


def test_nan_rows_stay_nan(frame):
    s = vol.vol_series(frame, "realized", **{**KW, "shift_pts": 3.0})
    assert s.iloc[:20].isna().all()


def test_vol_change_is_diff_without_shift(frame):
    d = vol.vol_change_series(frame, "vxn", realized_window=20, ewma_lambda=0.94)
    assert d.name == "dsigma"
    np.testing.assert_allclose(d.iloc[1:].to_numpy(), frame.vxn.diff().iloc[1:].to_numpy())
    assert np.isnan(d.iloc[0])


def test_vol_change_realized(frame):
    d = vol.vol_change_series(frame, "realized", realized_window=20, ewma_lambda=0.94)
    s = vol.vol_series(frame, "realized", **KW)
    np.testing.assert_allclose(d.iloc[21:].to_numpy(), s.diff().iloc[21:].to_numpy(), rtol=1e-10)


def test_vol_change_manual_uses_vxn(frame):
    d = vol.vol_change_series(frame, "manual", realized_window=20, ewma_lambda=0.94)
    np.testing.assert_allclose(d.iloc[1:].to_numpy(), frame.vxn.diff().iloc[1:].to_numpy())


def test_unknown_source_raises(frame):
    with pytest.raises(ValueError, match="Unknown vol source: garch"):
        vol.vol_series(frame, "garch", **KW)


def test_bad_window_and_lambda_raise(frame):
    with pytest.raises(ValueError, match="realized_window must be at least 2"):
        vol.vol_series(frame, "realized", **{**KW, "realized_window": 1})
    with pytest.raises(ValueError, match="ewma_lambda must be between 0 and 1"):
        vol.vol_series(frame, "ewma", **{**KW, "ewma_lambda": 1.0})


def test_implied_is_flat(frame):
    s = vol.vol_series(frame, "implied", realized_window=20, ewma_lambda=0.94,
                       manual=0.2, shift_pts=2, implied=0.31)
    assert (s == 0.33).all()


def test_implied_missing_raises(frame):
    with pytest.raises(ValueError, match="No implied vol from the option chain"):
        vol.vol_series(frame, "implied", realized_window=20, ewma_lambda=0.94,
                       manual=0.2, shift_pts=2, implied=None)


def test_implied_change_series_like_manual(frame):
    imp = vol.vol_change_series(frame, "implied", realized_window=20, ewma_lambda=0.94)
    man = vol.vol_change_series(frame, "manual", realized_window=20, ewma_lambda=0.94)
    np.testing.assert_allclose(imp.to_numpy(), man.to_numpy())
