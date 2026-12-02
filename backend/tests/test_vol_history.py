"""Vol-history tests (task T38t, 02-pages §5.2). Endpoints do not exist yet: these
fail on the POST to /vol with 404."""
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options import vol
from backend.app.options.market import load_market

client = TestClient(app)

LOOKBACK = 504


def post_vol(settings_over=None, as_of=None):
    body = {"settings": {"vol": settings_over} if settings_over else {}}
    if as_of is not None:
        body["as_of"] = as_of
    return client.post("/api/v1/options/vol", json=body)


def test_shapes_and_last_date():
    f = load_market("class", "USATECH")
    j = post_vol().json()
    for col in ("dates", "implied", "realized", "used"):
        assert len(j[col]) == LOOKBACK, col
    assert j["as_of"] == f.index[-1].date().isoformat()
    assert j["dates"][-1] == j["as_of"]
    assert j["lookback_days"] == 252


def test_series_match_engine():
    f = load_market("class", "USATECH")
    j = post_vol().json()
    np.testing.assert_allclose(j["implied"], f.vxn.iloc[-LOOKBACK:].to_numpy(), rtol=0, atol=1e-12)
    realized = vol.vol_series(f, "realized", realized_window=20, ewma_lambda=0.94, manual=0.2, shift_pts=0).iloc[-LOOKBACK:].to_numpy()
    np.testing.assert_allclose(j["realized"], realized, rtol=0, atol=1e-12)
    np.testing.assert_allclose(j["used"], j["implied"], rtol=0, atol=1e-12)


def test_now_values_are_last_points():
    j = post_vol().json()
    assert j["implied_now"] == j["implied"][-1]
    assert j["realized_now"] == j["realized"][-1]
    assert j["used_now"] == j["used"][-1]


def test_rank_definition():
    f = load_market("class", "USATECH")
    j = post_vol().json()
    implied = f.vxn.dropna().iloc[-252:].to_numpy()
    expected = 100 * np.count_nonzero(implied <= j["implied_now"]) / len(implied)
    assert j["implied_rank_pct"] == pytest.approx(expected, abs=1e-9)
    assert 0 <= j["implied_rank_pct"] <= 100


def test_as_of_cuts_series():
    f = load_market("class", "USATECH")
    as_of = f.index[-301].date().isoformat()
    j = post_vol(as_of=as_of).json()
    assert j["dates"][-1] == as_of
    assert j["implied_now"] == j["implied"][-1]


def test_used_follows_settings():
    j = post_vol(settings_over={"source": "manual", "manual": 0.25, "shift_pts": 2}).json()
    np.testing.assert_allclose(j["used"], 0.27, rtol=0, atol=1e-12)


def test_short_history_rank_none():
    f = load_market("class", "USATECH")
    as_of = f.index[9].date().isoformat()
    j = post_vol(as_of=as_of).json()
    assert len(j["dates"]) == 10
    assert j["implied_rank_pct"] is None
