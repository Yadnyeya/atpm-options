"""Binomial tree view: node grid and /tree endpoint (task T25, D45)."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options import pricing as pr

client = TestClient(app)
pytestmark = pytest.mark.american


def nodes(right="P", K=100.0, american=True, steps=10, S=100.0, T=0.5, r=0.05, sigma=0.2, q=0.0):
    return pr.crr_nodes(S, K, T, r, sigma, q, right, steps=steps, american=american)


def test_shapes_and_nan_above_diagonal():
    t = nodes(steps=6)
    for a in (t.spot, t.value, t.intrinsic):
        assert a.shape == (7, 7)
        assert np.isnan(a[0, 1]) and not np.isnan(a[6, 6])
    assert t.exercise.shape == (7, 7) and t.exercise.dtype == bool and not t.exercise[0, 1]


def test_root_matches_crr_price():
    for right, american in (("P", True), ("P", False), ("C", True), ("C", False)):
        t = nodes(right=right, american=american, steps=25)
        ref = pr.crr_price(100.0, 100.0, 0.5, 0.05, 0.2, 0.0, right, steps=25, american=american)[0]
        assert t.value[0, 0] == pytest.approx(ref, rel=1e-12, abs=1e-12)


def test_spot_grid_and_params():
    t = nodes(steps=4, T=0.4, sigma=0.3, r=0.04, q=0.01)
    dt = 0.4 / 4
    u = np.exp(0.3 * np.sqrt(dt))
    assert t.dt == pytest.approx(dt) and t.u == pytest.approx(u) and t.d == pytest.approx(1 / u)
    assert t.p == pytest.approx((np.exp((0.04 - 0.01) * dt) - 1 / u) / (u - 1 / u))
    for i in range(5):
        for j in range(i + 1):
            assert t.spot[i, j] == pytest.approx(100.0 * u ** (i - 2 * j))


def test_terminal_value_is_intrinsic_and_never_flagged():
    t = nodes(steps=8)
    np.testing.assert_allclose(t.value[8, :], np.maximum(100.0 - t.spot[8, :], 0.0))
    np.testing.assert_allclose(t.intrinsic[8, :], t.value[8, :])
    assert not t.exercise[8, :].any()


def test_american_value_never_below_intrinsic():
    t = nodes(K=130.0, r=0.1, steps=20)
    mask = ~np.isnan(t.value)
    assert np.all(t.value[mask] >= t.intrinsic[mask] - 1e-12)


def test_deep_itm_american_put_has_exercise_nodes():
    t = nodes(K=150.0, r=0.10, steps=20)
    assert t.exercise.any()
    i, j = np.argwhere(t.exercise)[0]
    assert t.value[i, j] == pytest.approx(t.intrinsic[i, j]) and t.intrinsic[i, j] > 0


def test_european_and_no_dividend_call_have_no_exercise_nodes():
    assert not nodes(K=150.0, r=0.10, american=False, steps=20).exercise.any()
    assert not nodes(right="C", K=80.0, steps=20).exercise.any()


def test_expired_raises():
    with pytest.raises(ValueError, match="Leg has expired; no tree to draw"):
        nodes(T=0.0)


# ---- API ----
def _book(**leg):
    base = {"kind": "put", "qty": -1}
    base.update(leg)
    return {"legs": [{"kind": "underlying", "qty": 1}, base]}


def test_api_tree_default():
    r = client.post("/api/v1/options/tree", json={"book": _book(), "leg_index": 1})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["steps"] == 10 and len(j["nodes"]) == 66 and j["leg_index"] == 1
    assert j["american"] is False  # class file is an index: auto -> European
    n0 = j["nodes"][0]
    assert (n0["step"], n0["down"], n0["t_days"]) == (0, 0, 0.0)
    assert j["price"] == pytest.approx(n0["value"])
    assert [(n["step"], n["down"]) for n in j["nodes"][:4]] == [(0, 0), (1, 0), (1, 1), (2, 0)]
    assert not any(n["exercise"] for n in j["nodes"])
    for k in ("as_of", "dt_days", "u", "d", "p", "model_price"):
        assert k in j


def test_api_tree_american_deep_itm_put_flags_nodes():
    r = client.post("/api/v1/options/tree",
                    json={"book": _book(qty=1, strike=150, style="american", tenor_days=180), "leg_index": 1,
                          "steps": 20})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["american"] is True and len(j["nodes"]) == 231
    assert any(n["exercise"] for n in j["nodes"])


def test_api_tree_steps_bounds_422():
    for s in (0, 51):
        assert client.post("/api/v1/options/tree",
                           json={"book": _book(), "leg_index": 1, "steps": s}).status_code == 422


def test_api_tree_underlying_leg_400():
    r = client.post("/api/v1/options/tree", json={"book": _book(), "leg_index": 0})
    assert r.status_code == 400 and r.json()["detail"] == "Leg 1 is the underlying; pick an option leg"


def test_api_tree_missing_leg_400():
    r = client.post("/api/v1/options/tree", json={"book": _book(), "leg_index": 5})
    assert r.status_code == 400 and r.json()["detail"] == "No leg 6 in the book"
