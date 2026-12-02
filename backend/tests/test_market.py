import pandas as pd
import pytest

from backend.app.options import market


def test_class_frame_shape_and_columns():
    f = market.load_market("class", "USATECH")
    assert list(f.columns) == ["close", "log_return", "vxn", "rate"]
    assert f.index.name == "date"
    assert pd.api.types.is_datetime64_any_dtype(f.index)
    assert f.index.is_monotonic_increasing and f.index.is_unique
    assert len(f) == 1255
    assert f.index[0] == pd.Timestamp("2020-07-01") and f.index[-1] == pd.Timestamp("2025-06-30")


def test_class_frame_values():
    f = market.load_market("class", "USATECH")
    last = f.loc["2025-06-30"]
    assert last.close == pytest.approx(22669.665, abs=1e-3)
    assert last.vxn == pytest.approx(0.1956, abs=1e-4)
    assert last.rate == pytest.approx(0.0441, abs=1e-4)
    assert f.vxn.max() == pytest.approx(0.4339, abs=1e-4)
    assert f.log_return.isna().sum() == 1


def test_returns_copy_not_cache():
    f = market.load_market("class", "USATECH")
    f.loc[f.index[0], "close"] = -1.0
    g = market.load_market("class", "USATECH")
    assert g.close.iloc[0] > 0


def test_class_other_ticker_raises():
    with pytest.raises(ValueError, match="The class file holds USATECH only"):
        market.load_market("class", "AAPL")


def test_unknown_source_raises():
    with pytest.raises(ValueError, match="Unknown data source: yahoo"):
        market.load_market("yahoo", "USATECH")


@pytest.mark.parametrize("source,ticker,kind", [
    ("class", "USATECH", "index"), ("polygon", "I:NDX", "index"),
    ("polygon", "QQQ", "stock"), ("polygon", "AAPL", "stock"),
])
def test_underlying_kind(source, ticker, kind):
    assert market.underlying_kind(source, ticker) == kind


# ---- stress defaults: the crashes since 2000 from FRED (D106, T92; no network: fred is faked) ----
from backend.app.options.market import load_config

CRASHES = load_config()["stress"]["crashes"]
CRASH_NAMES = ["Dot-com crash", "9/11 reopening", "Global financial crisis", "2011 US downgrade", "Aug 2015 China selloff",
               "Feb 2018 Volmageddon", "Q4 2018 selloff", "COVID crash", "2022 bear", "Apr 2025 tariff selloff"]


def _fake_fred(monkeypatch, missing=()):
    """NDX start 100, end 100 - (i+1) so spot = -(i+1)%; VXN / VIX start 20, end 20 + (i+1)/2 points, per window i."""
    days = pd.bdate_range("2000-01-03", "2026-01-30")
    ndx, vxn, vix = (pd.Series(100.0 if k == "n" else 20.0, index=days) for k in "nxv")
    for i, c in enumerate(CRASHES):
        s, e = pd.Timestamp(c["start"]), pd.Timestamp(c["end"])
        ndx[e] = 100.0 - (i + 1)
        vxn[e] = vix[e] = 20.0 + (i + 1) / 2
    series = {"NASDAQ100": ndx, "VXNCLS": vxn[vxn.index >= "2001-02-02"], "VIXCLS": vix}

    def load(name):
        if name in missing:
            raise IndexError("no cached file")
        return series[name]

    def download(name):
        raise OSError("no network in tests")

    monkeypatch.setattr(market.fred, "load", load)
    monkeypatch.setattr(market.fred, "download", download)


def test_stress_defaults_crash_list_order_and_names(monkeypatch):
    _fake_fred(monkeypatch)
    warns: list[str] = []
    s = market.stress_defaults(market.load_market("class", "USATECH"), warns)
    assert [x["name"] for x in s] == [n + (" (VIX)" if n == "Dot-com crash" else "") for n in CRASH_NAMES] + ["Custom"]
    assert [c["name"] for c in CRASHES] == CRASH_NAMES
    assert s[-1] == {"name": "Custom", "spot_pct": -10.0, "vol_pts": 15.0, "days": 1}
    assert all(x["days"] == 1 for x in s) and warns == []
    assert all(type(x["spot_pct"]) is float and type(x["vol_pts"]) is float for x in s)


def test_stress_defaults_spot_and_vol_from_fred(monkeypatch):
    _fake_fred(monkeypatch)
    s = market.stress_defaults(market.load_market("class", "USATECH"))
    for i, row in enumerate(s[:-1]):
        assert row["spot_pct"] == -(i + 1.0)                  # 100 x (NDX_end / NDX_start - 1), rounded to 0.1
        assert row["vol_pts"] == (i + 1) / 2                  # (v_end - v_start) in points
    # the same list for any ticker frame
    assert s == market.stress_defaults(market.load_market("class", "USATECH").iloc[:5])


def test_stress_defaults_uses_vix_before_vxn(monkeypatch):
    _fake_fred(monkeypatch)
    s = {x["name"]: x for x in market.stress_defaults(market.load_market("class", "USATECH"))}
    assert "Dot-com crash (VIX)" in s and "9/11 reopening" in s and "Dot-com crash" not in s   # 2000-03-10 < VXN's 2001-02-02
    assert s["Dot-com crash (VIX)"]["vol_pts"] == 0.5


def test_stress_defaults_last_close_on_or_before(monkeypatch):
    _fake_fred(monkeypatch)
    real = market.fred.load
    first = CRASHES[7]                                        # COVID crash: drop its end-day NDX value, the day before has 100
    def load(name):
        s = real(name)
        return s.drop(pd.Timestamp(first["end"])) if name == "NASDAQ100" else s
    monkeypatch.setattr(market.fred, "load", load)
    s = {x["name"]: x for x in market.stress_defaults(market.load_market("class", "USATECH"))}
    assert s["COVID crash"]["spot_pct"] == 0.0


def test_stress_defaults_fallback_when_ndx_missing(monkeypatch):
    _fake_fred(monkeypatch, missing={"NASDAQ100"})
    warns: list[str] = []
    f = market.load_market("class", "USATECH")
    s = market.stress_defaults(f, warns)
    assert [x["name"] for x in s] == ["2022 bear", "Apr 2025 sell-off", "Custom"]
    assert s[0]["spot_pct"] == pytest.approx(-35.25, abs=0.01) and s[0]["vol_pts"] == pytest.approx(7.21, abs=0.01)
    assert s[1]["spot_pct"] == pytest.approx(-12.64, abs=0.01) and s[1]["vol_pts"] == pytest.approx(15.91, abs=0.01)
    assert warns == ["Crash history unavailable; showing only windows in this ticker's data"]
    assert [x["name"] for x in market.stress_defaults(f.loc[:"2024-12-31"])] == ["2022 bear", "Custom"]


def test_stress_defaults_real_cached_numbers():
    try:
        ndx = market.fred.load("NASDAQ100")
    except IndexError:
        pytest.skip("no cached NASDAQ100 file")
    if ndx.index[-1] < pd.Timestamp("2025-04-08"):
        pytest.skip("cached NASDAQ100 file is too old")
    s = {x["name"]: x for x in market.stress_defaults(market.load_market("class", "USATECH"))}
    assert (s["COVID crash"]["spot_pct"], s["COVID crash"]["vol_pts"]) == (-27.8, 61.5)
    assert (s["Dot-com crash (VIX)"]["spot_pct"], s["Dot-com crash (VIX)"]["vol_pts"]) == (-82.4, 20.9)


# ---- Polygon source (task T16; no network: polygon and fred are monkeypatched) ----
import numpy as np


def _bars(start="2024-01-02", n=9, c0=400.0):
    idx = pd.bdate_range(start, periods=n, name="date")
    return pd.DataFrame({"open": c0, "high": c0, "low": c0, "close": c0 + np.arange(n), "volume": 1.0}, index=idx)


@pytest.fixture
def poly(monkeypatch):
    calls = {"fetch": [], "download": []}
    vxn = pd.Series([20.0, 21.0, 22.0], index=pd.to_datetime(["2023-12-29", "2024-01-02", "2024-01-03"]))
    rate = pd.Series([5.0, 5.1, np.nan, 5.2], index=pd.to_datetime(["2023-12-29", "2024-01-02", "2024-01-03", "2024-01-04"]))

    def fetch(ticker, refresh=False, **kw):
        calls["fetch"].append(ticker)
        return _bars()

    def download(series):
        calls["download"].append(series)
        raise OSError("offline")

    monkeypatch.setattr(market.polygon, "load_or_fetch", fetch)
    monkeypatch.setattr(market.fred, "load", lambda s: {"VXNCLS": vxn, "DGS3MO": rate}[s].rename(s))
    monkeypatch.setattr(market.fred, "download", download)
    market.clear_cache()
    yield calls
    market.clear_cache()


def test_polygon_frame_columns(poly):
    f = market.load_market("polygon", "QQQ")
    assert list(f.columns) == ["close", "log_return", "vxn", "rate"]
    assert f.index.name == "date" and len(f) == 9
    assert np.isnan(f.log_return.iloc[0])
    assert f.log_return.iloc[1] == pytest.approx(np.log(401.0 / 400.0))
    assert f.vxn.loc["2024-01-02"] == pytest.approx(0.21)
    assert f.rate.loc["2024-01-03"] == pytest.approx(0.051)      # FRED NaN dropped, previous value carried


def test_polygon_vxn_join_forward_fill_limit(poly):
    f = market.load_market("polygon", "QQQ")
    assert f.vxn.loc["2024-01-08"] == pytest.approx(0.22)          # 5 calendar days after the last value
    assert np.isnan(f.vxn.loc["2024-01-09"])                       # 6 days: beyond fred_max_stale_days
    assert np.isnan(f.vxn.loc["2024-01-12"])
    assert sorted(poly["download"]) == ["DGS3MO", "VXNCLS"]        # FRED older than the bars → one refresh try each


def test_polygon_ticker_uppercased_and_cached(poly):
    market.load_market("polygon", "qqq")
    market.load_market("polygon", "QQQ")
    assert poly["fetch"] == ["QQQ"]
    market.clear_cache("polygon", "QQQ")
    market.load_market("polygon", "QQQ")
    assert poly["fetch"] == ["QQQ", "QQQ"]


def test_polygon_empty_ticker(poly):
    with pytest.raises(ValueError, match="Ticker is required for the Polygon source"):
        market.load_market("polygon", "  ")


# ---- USATECH on NDX (task T56t; contract 02-pages.md section 11.1; no network) ----
def test_market_symbol():
    assert market.market_symbol("class", "USATECH") == "I:NDX"
    assert market.market_symbol("polygon", " aapl ") == "AAPL"
    assert market.market_symbol("polygon", "I:NDX") == "I:NDX"


def test_usatech_spliced_with_ndx(monkeypatch):
    market.clear_cache()
    class_only = market.load_market("class", "USATECH")                  # _ndx_off from conftest: class rows only
    market.clear_cache()
    idx = pd.bdate_range("2025-06-26", periods=6, name="date")
    close = np.array([22600.0, 22650.0, 22700.0, 22750.0, 22800.0, 22850.0])
    bars = pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": 1.0}, index=idx)
    days = pd.bdate_range("2025-06-02", "2025-07-31")
    vxn = pd.Series(20.0 + np.arange(len(days)), index=days)
    rate = pd.Series(4.0 + 0.01 * np.arange(len(days)), index=days)
    monkeypatch.setattr(market, "_ndx_bars", lambda: bars, raising=False)
    monkeypatch.setattr(market.fred, "load", lambda s: {"VXNCLS": vxn, "DGS3MO": rate}[s].rename(s))
    monkeypatch.setattr(market.fred, "download", lambda s: (_ for _ in ()).throw(OSError("offline")))
    try:
        f = market.load_market("class", "USATECH")
    finally:
        market.clear_cache()
    assert list(f.columns) == ["close", "log_return", "vxn", "rate"] and f.index.name == "date"
    assert f.index.is_monotonic_increasing and f.index.is_unique
    pd.testing.assert_frame_equal(f.loc[:"2025-06-30"], class_only, check_freq=False)
    new = f.loc["2025-06-30":].iloc[1:]
    assert list(new.index) == list(pd.to_datetime(["2025-07-01", "2025-07-02", "2025-07-03"]))
    assert list(new.close) == [22750.0, 22800.0, 22850.0]
    last_class = class_only.close.loc["2025-06-30"]
    assert new.log_return.iloc[0] == pytest.approx(np.log(22750.0 / last_class))
    assert new.log_return.iloc[1] == pytest.approx(np.log(22800.0 / 22750.0))
    assert list(new.vxn) == pytest.approx(list(vxn.loc[new.index] / 100))
    assert list(new.rate) == pytest.approx(list(rate.loc[new.index] / 100))
    assert f.index[-1] == pd.Timestamp("2025-07-03")


def test_usatech_class_only_when_ndx_fails(monkeypatch):
    market.clear_cache()
    calls = []

    def boom():
        calls.append(1)
        raise RuntimeError("Polygon did not answer for I:NDX")

    monkeypatch.setattr(market, "_ndx_bars", boom, raising=False)
    try:
        f = market.load_market("class", "USATECH")
    finally:
        market.clear_cache()
    assert calls == [1]                                                   # the splice was tried, once
    assert len(f) == 1255 and f.index[-1] == pd.Timestamp("2025-06-30")
    assert f.close.iloc[-1] == pytest.approx(22669.665, abs=1e-3)
