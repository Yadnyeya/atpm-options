"""P1 pricing tests (brief p1-pricing.md §3.2), BSM slice.

Main reference numbers were produced once with Main's own venv:
    Main/backend/venv/bin/python -c "import importlib.util as u; s=u.spec_from_file_location('p','app/quant/pricing.py'); ..."
loading Main `backend/app/quant/pricing.py` (`bs_price` line 123, `bs_greeks` line 156) via importlib
and printing price, delta, gamma, vega, theta, rho for each row. Main is not imported here.
"""
import numpy as np
import pytest

from backend.app.options.pricing import GreeksArr, bs_greeks, bs_price, intrinsic

DAY = 1.0 / 365.0


def arr(*xs):
    return [np.asarray(x) for x in xs]


def test_bs_call_known_value():
    p = bs_price(*arr([100.0], [100.0], [1.0], [0.05], [0.2], [0.0]), np.array(["C"]))
    assert p.shape == (1,)
    assert p[0] == pytest.approx(10.4506, abs=1e-4)


# (S, K, T, r, sigma, q, right) -> (price, delta, gamma, vega, theta, rho)
MAIN_ROWS = [
    ((100, 100, 1.0, 0.05, 0.2, 0.0, "C"),
     (10.450583572185565, 0.6368306511756191, 0.018762017345846895, 37.52403469169379, -0.01757267820941972, 53.232481545376345)),
    ((100, 100, 1.0, 0.05, 0.2, 0.0, "P"),
     (5.573526022256971, -0.3631693488243809, 0.018762017345846895, 37.52403469169379, -0.004542138147766099, -41.89046090469506)),
    ((100, 110, 0.1, 0.03, 0.25, 0.02, "C"),
     (0.4705276141124557, 0.1241222835131298, 0.025895119279239313, 6.473779819809828, -0.02247186638315627, 1.1941700737200527)),
    ((100, 90, 0.1, 0.03, 0.25, 0.02, "P"),
     (0.3088783387468439, -0.08287646085916131, 0.019303129177106915, 4.825782294276728, -0.016274205635135184, -0.8596524424662978)),
    ((20000, 21000, 1.0, 0.04, 0.22, 0.02, "C"),
     (1470.73482124358, 0.48194106419540456, 8.885399736453989e-05, 7819.1517680795105, -2.723434869362096, 8168.086462664512)),
    ((20000, 19000, 0.1, 0.04, 0.22, 0.0, "P"),
     (164.13799903461086, -0.20339089304529, 0.00020324483313203254, 1788.5545315618865, -4.9263883570423515, -423.1955859940412)),
]


def test_bs_matches_main_scalar():
    ins = list(zip(*[row for row, _ in MAIN_ROWS]))
    S, K, T, r, s, q = (np.array(c, dtype=float) for c in ins[:6])
    right = np.array(ins[6])
    g = bs_greeks(S, K, T, r, s, q, right)
    assert isinstance(g, GreeksArr)
    exp = np.array([e for _, e in MAIN_ROWS])
    for i, field in enumerate(["price", "delta", "gamma", "vega", "theta", "rho"]):
        np.testing.assert_allclose(getattr(g, field), exp[:, i], rtol=1e-10, atol=1e-10, err_msg=field)
    np.testing.assert_allclose(bs_price(S, K, T, r, s, q, right), exp[:, 0], rtol=1e-10, atol=1e-10)


def _grid(n=50, seed=0):
    rng = np.random.default_rng(seed)
    S = rng.uniform(50, 150, n)
    K = S * rng.uniform(0.8, 1.2, n)
    T = rng.uniform(0.25, 2.0, n)
    r = rng.uniform(0.0, 0.06, n)
    s = rng.uniform(0.1, 0.5, n)
    q = rng.uniform(0.0, 0.03, n)
    return S, K, T, r, s, q


def test_put_call_parity():
    S, K, T, r, s, q = _grid()
    n = len(S)
    c = bs_price(S, K, T, r, s, q, np.full(n, "C"))
    p = bs_price(S, K, T, r, s, q, np.full(n, "P"))
    np.testing.assert_allclose(c - p, S * np.exp(-q * T) - K * np.exp(-r * T), atol=1e-10)


@pytest.mark.parametrize("right", ["C", "P"])
def test_greeks_match_finite_differences(right):
    S, K, T, r, s, q = _grid()
    R = np.full(len(S), right)
    V = lambda S=S, T=T, r=r, s=s: bs_price(S, K, T, r, s, q, R)
    g = bs_greeks(S, K, T, r, s, q, R)
    hS, hs, hr = 1e-3 * S, 1e-4, 1e-5
    fd = {
        "delta": (V(S=S + hS) - V(S=S - hS)) / (2 * hS),
        "gamma": (V(S=S + hS) - 2 * V() + V(S=S - hS)) / hS**2,
        "vega": (V(s=s + hs) - V(s=s - hs)) / (2 * hs),
        "rho": (V(r=r + hr) - V(r=r - hr)) / (2 * hr),
        # theta per calendar day; central difference so the check is O(h^2)
        "theta": (V(T=T - DAY) - V(T=T + DAY)) / 2,
    }
    for field, approx in fd.items():
        np.testing.assert_allclose(getattr(g, field), approx, rtol=1e-3, atol=1e-6, err_msg=field)


def test_theta_is_per_calendar_day():
    from scipy.special import ndtr

    S, K, T, r, s, q = _grid(10, seed=1)
    d1 = (np.log(S / K) + (r - q + 0.5 * s**2) * T) / (s * np.sqrt(T))
    d2 = d1 - s * np.sqrt(T)
    n_d1 = np.exp(-0.5 * d1**2) / np.sqrt(2 * np.pi)
    annual_call = (-S * np.exp(-q * T) * n_d1 * s / (2 * np.sqrt(T))
                   - r * K * np.exp(-r * T) * ndtr(d2) + q * S * np.exp(-q * T) * ndtr(d1))
    annual_put = (-S * np.exp(-q * T) * n_d1 * s / (2 * np.sqrt(T))
                  + r * K * np.exp(-r * T) * ndtr(-d2) - q * S * np.exp(-q * T) * ndtr(-d1))
    gc = bs_greeks(S, K, T, r, s, q, np.full(10, "C"))
    gp = bs_greeks(S, K, T, r, s, q, np.full(10, "P"))
    np.testing.assert_allclose(gc.theta * 365, annual_call, rtol=1e-12)
    np.testing.assert_allclose(gp.theta * 365, annual_put, rtol=1e-12)


def test_expired_returns_intrinsic():
    S = np.array([110.0, 90.0, 90.0, 110.0, 100.0])
    K = np.full(5, 100.0)
    right = np.array(["C", "C", "P", "P", "C"])
    z = np.zeros(5)
    g = bs_greeks(S, K, z, np.full(5, 0.05), np.full(5, 0.2), z, right)
    np.testing.assert_array_equal(g.price, [10.0, 0.0, 10.0, 0.0, 0.0])
    np.testing.assert_array_equal(intrinsic(S, K, right), [10.0, 0.0, 10.0, 0.0, 0.0])
    np.testing.assert_array_equal(g.delta, [1.0, 0.0, -1.0, 0.0, 0.0])
    for field in ("gamma", "vega", "theta", "rho"):
        np.testing.assert_array_equal(getattr(g, field), np.zeros(5), err_msg=field)
    # negative T is treated as expired too; mixed live/expired rows keep their order
    mixed = bs_price(np.array([110.0, 100.0]), np.array([100.0, 100.0]), np.array([-0.1, 1.0]),
                     np.array([0.05, 0.05]), np.array([0.2, 0.2]), np.zeros(2), np.array(["C", "C"]))
    assert mixed[0] == 10.0 and mixed[1] == pytest.approx(10.4506, abs=1e-4)


def test_sigma_floor_no_nan():
    g = bs_greeks(np.array([100.0]), np.array([100.0]), np.array([1.0]), np.array([0.05]),
                  np.array([0.0]), np.array([0.0]), np.array(["C"]))
    for field in ("price", "delta", "gamma", "theta", "vega", "rho"):
        assert np.isfinite(getattr(g, field)).all(), field


def test_bad_right_label_raises():
    with pytest.raises(ValueError, match="right must be"):
        bs_price(100.0, 100.0, 1.0, 0.05, 0.2, 0.0, np.array(["c"]))


def test_scalars_broadcast_to_rows():
    p = bs_price(100.0, np.array([90.0, 100.0, 110.0]), 1.0, 0.05, 0.2, 0.0, "C")
    assert p.shape == (3,) and p[0] > p[1] > p[2]


# ---------------------------------------------------------------------------
# CRR binomial and American Greeks (task T01; brief p1 §3.2, D16, D37)
# Main binomial_price numbers: Main/backend/venv/bin/python, importlib-loaded
# Main backend/app/quant/pricing.py binomial_price(..., american=True, steps=200).
# ---------------------------------------------------------------------------
import time

from backend.app.options import pricing
from backend.app.options.pricing import crr_greeks, crr_price, price_and_greeks

ATM = dict(S=100.0, K=100.0, T=1.0, r=0.05, sigma=0.2)


def _crr(S, K, T, r, sigma, q, right, steps=200, american=True):
    return crr_price(np.atleast_1d(S), np.atleast_1d(K), np.atleast_1d(T), np.atleast_1d(r),
                     np.atleast_1d(sigma), np.atleast_1d(q), np.atleast_1d(right), steps=steps, american=american)


@pytest.mark.parametrize("q", [0.0, 0.02])
@pytest.mark.parametrize("right", ["C", "P"])
def test_crr_european_converges_to_bs(right, q):
    tree = _crr(100.0, 100.0, 1.0, 0.05, 0.2, q, right, steps=2000, american=False)
    bs = bs_price(100.0, 100.0, 1.0, 0.05, 0.2, q, right)
    assert abs(tree[0] - bs[0]) < 0.01


def test_american_ge_european():
    S, K, T, r, s, q = _grid(50, seed=3)
    for right in ("C", "P"):
        R = np.full(50, right)
        am = crr_price(S, K, T, r, s, q, R, steps=200, american=True)
        eu = crr_price(S, K, T, r, s, q, R, steps=200, american=False)
        assert am.shape == (50,)
        assert np.all(am >= eu - 1e-12)


def test_american_call_no_dividend_equals_european():
    am = _crr(100.0, 100.0, 1.0, 0.05, 0.2, 0.0, "C", steps=500)
    bs = bs_price(100.0, 100.0, 1.0, 0.05, 0.2, 0.0, "C")
    assert abs(am[0] - bs[0]) < 0.02


def test_deep_itm_american_put_has_premium():
    am = _crr(60.0, 100.0, 1.0, 0.10, 0.2, 0.0, "P")
    eu = bs_price(60.0, 100.0, 1.0, 0.10, 0.2, 0.0, "P")
    assert am[0] - eu[0] > 0.5
    assert am[0] >= 40.0 - 1e-12


MAIN_BINOMIAL = [
    ((100, 100, 1.0, 0.05, 0.2, 0.0, "P"), 6.086382749916101),
    ((60, 100, 1.0, 0.10, 0.2, 0.0, "P"), 40.0),
    ((100, 95, 0.5, 0.03, 0.3, 0.04, "C"), 10.600046880449217),
    ((20000, 20500, 0.25, 0.04, 0.22, 0.02, "P"), 1106.4040989198602),
]


def test_crr_matches_main_binomial():
    cols = list(zip(*[row for row, _ in MAIN_BINOMIAL]))
    got = crr_price(*(np.array(c, dtype=float) for c in cols[:6]), np.array(cols[6]), steps=200, american=True)
    np.testing.assert_allclose(got, [e for _, e in MAIN_BINOMIAL], rtol=1e-9, atol=1e-9)


def test_crr_expired_returns_intrinsic():
    got = crr_price(np.array([110.0, 90.0]), np.array([100.0, 100.0]), np.array([0.0, -1.0]),
                    np.full(2, 0.05), np.full(2, 0.2), np.zeros(2), np.array(["C", "P"]), steps=200, american=True)
    np.testing.assert_array_equal(got, [10.0, 10.0])


def test_crr_bad_probability_raises():
    with pytest.raises(ValueError):
        _crr(100.0, 100.0, 1.0, 0.5, 1e-4, 0.0, "C", steps=50)


def test_crr_greeks_close_to_bs_for_call_q0():
    S = np.array([100.0, 100.0, 20000.0]); K = np.array([100.0, 110.0, 21000.0])
    T = np.array([1.0, 0.1, 1.0]); r = np.array([0.05, 0.03, 0.04]); s = np.array([0.2, 0.25, 0.22])
    q = np.zeros(3); R = np.full(3, "C")
    tree = crr_greeks(S, K, T, r, s, q, R, steps=200)
    bs = bs_greeks(S, K, T, r, s, q, R)
    for field, tol in [("delta", 0.01), ("gamma", 0.01), ("vega", 0.01), ("rho", 0.01), ("theta", 0.02)]:
        np.testing.assert_allclose(getattr(tree, field), getattr(bs, field), rtol=tol, err_msg=field)
    np.testing.assert_allclose(tree.price, crr_price(S, K, T, r, s, q, R, steps=200, american=True), rtol=1e-12)


def test_crr_greeks_bumps_follow_architecture():
    """vega, rho central bumps and theta one calendar day forward on the same tree (§5, D37)."""
    S, K, T, r, s, q, R = (np.array([100.0]), np.array([95.0]), np.array([0.5]), np.array([0.04]),
                           np.array([0.3]), np.array([0.01]), np.array(["P"]))
    g = crr_greeks(S, K, T, r, s, q, R, steps=200)
    V = lambda **kw: crr_price(kw.get("S", S), K, kw.get("T", T), kw.get("r", r), kw.get("s", s), q, R,
                               steps=200, american=True)
    np.testing.assert_allclose(g.vega, (V(s=s + 0.01) - V(s=s - 0.01)) / 0.02, rtol=1e-10)
    np.testing.assert_allclose(g.rho, (V(r=r + 1e-4) - V(r=r - 1e-4)) / 2e-4, rtol=1e-8)
    np.testing.assert_allclose(g.theta, V(T=T - DAY) - V(), rtol=1e-10)


def test_crr_theta_last_day_uses_intrinsic():
    S, K, T = np.array([95.0]), np.array([100.0]), np.array([0.5 / 365])
    g = crr_greeks(S, K, T, np.array([0.05]), np.array([0.2]), np.zeros(1), np.array(["P"]), steps=200)
    np.testing.assert_allclose(g.theta, 5.0 - g.price, rtol=1e-12)


def test_crr_greeks_expired_rows():
    g = crr_greeks(np.array([110.0, 90.0]), np.array([100.0, 100.0]), np.zeros(2), np.full(2, 0.05),
                   np.full(2, 0.2), np.zeros(2), np.array(["C", "C"]), steps=200)
    np.testing.assert_array_equal(g.price, [10.0, 0.0])
    np.testing.assert_array_equal(g.delta, [1.0, 0.0])
    for field in ("gamma", "vega", "rho", "theta"):
        np.testing.assert_array_equal(getattr(g, field), [0.0, 0.0], err_msg=field)


def test_price_and_greeks_routes_by_style():
    S = np.array([100.0, 100.0, 60.0, 100.0]); K = np.array([100.0, 100.0, 100.0, 105.0])
    T = np.array([1.0, 1.0, 1.0, 0.25]); r = np.full(4, 0.05); s = np.full(4, 0.2); q = np.zeros(4)
    R = np.array(["C", "P", "P", "C"]); am = np.array([False, True, True, False])
    g = price_and_greeks(S, K, T, r, s, q, R, am, steps=200)
    eu = bs_greeks(S[~am], K[~am], T[~am], r[~am], s[~am], q[~am], R[~am])
    tr = crr_greeks(S[am], K[am], T[am], r[am], s[am], q[am], R[am], steps=200)
    for field in ("price", "delta", "gamma", "theta", "vega", "rho"):
        np.testing.assert_allclose(getattr(g, field)[~am], getattr(eu, field), rtol=1e-12, err_msg=field)
        np.testing.assert_allclose(getattr(g, field)[am], getattr(tr, field), rtol=1e-12, err_msg=field)


def test_vectorized_speed():
    m = 10_000
    rng = np.random.default_rng(7)
    args = (np.full(m, 100.0), rng.uniform(80, 120, m), np.full(m, 0.5), np.full(m, 0.03), np.full(m, 0.25),
            np.full(m, 0.01), np.where(np.arange(m) % 2 == 0, "C", "P"))
    t0 = time.perf_counter()
    out = crr_price(*args, steps=200, american=True)
    elapsed = time.perf_counter() - t0
    print(f"crr_price 10k rows x 200 steps: {elapsed:.2f}s")
    assert out.shape == (m,) and elapsed < 4.0


def test_crr_greeks_single_batch_speed(monkeypatch):
    m = 1_000
    rng = np.random.default_rng(8)
    args = (np.full(m, 100.0), rng.uniform(80, 120, m), np.full(m, 0.5), np.full(m, 0.03), np.full(m, 0.25),
            np.full(m, 0.01), np.where(np.arange(m) % 2 == 0, "C", "P"))
    t0 = time.perf_counter()
    g = crr_greeks(*args, steps=200)
    elapsed = time.perf_counter() - t0
    print(f"crr_greeks 1k rows x 200 steps: {elapsed:.2f}s")
    assert g.price.shape == (m,) and elapsed < 2.0
