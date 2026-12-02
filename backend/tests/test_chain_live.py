"""Tests for the live Yahoo chain in ``POST /api/v1/options/chain`` (task T51t).

Contract: docs/plans/options-lab/02-pages.md §10.2 (§5.1 and §7 for the paths that stay). The feature
(``backend/app/options/yahoo.py`` and the Yahoo path in ``chain.py``) does not exist yet, so every test in
this file fails. No test reaches the network: ``yahoo._ticker`` returns a FakeTicker and the Polygon
chain fetches are recorders that fail the test when called.
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.options import market as mk
from backend.app.options import polygon as pg
from backend.app.options import pricing
from backend.app.options.schemas import Settings

try:
    from backend.app.options import yahoo
    _IMPORT_ERROR = None
except ImportError as _e:            # the feature is not built yet
    yahoo = None
    _IMPORT_ERROR = _e

client = TestClient(app)

COLUMNS = ["contractSymbol", "lastTradeDate", "strike", "lastPrice", "bid", "ask", "change", "percentChange",
           "volume", "openInterest", "impliedVolatility", "inTheMoney"]
UNDERLYING = {"shortName": "Amazon.com, Inc.", "regularMarketPrice": 254.12, "regularMarketChange": 9.69,
              "regularMarketChangePercent": 3.9643, "regularMarketTime": 1795802401, "marketState": "CLOSED"}
EXPIRIES = ["2026-12-04", "2026-12-18", "2026-12-24", "2027-01-15"]
STRIKES = [240, 245, 250, 252.5, 255, 257.5, 260, 265, 270]
TRADE = "2026-11-27 17:59:36+00:00"
SPOT = 254.12
CLOSE = 250.00


@pytest.fixture(autouse=True)
def _yahoo_present():
    """The feature must import; every test starts and ends with an empty Yahoo cache and breaker."""
    assert yahoo is not None, f"backend/app/options/yahoo.py is missing: {_IMPORT_ERROR!r}"
    yahoo.reset()
    yield
    yahoo.reset()


def _chain(settings=None, **body):
    """POST /chain with the given settings plus any body overrides."""
    body.setdefault("settings", (settings or Settings()).model_dump(mode="json"))
    return client.post("/api/v1/options/chain", json=body)


def _bars(end: str, last_close: float, n: int = 300) -> pd.DataFrame:
    """Fake Polygon daily bars: n business days ending ``end`` at ``last_close``."""
    idx = pd.bdate_range(end=end, periods=n, name="date")
    rng = np.random.default_rng(1)
    step = rng.standard_normal(n)
    step[0] = 0.0
    close = np.exp(np.cumsum(0.005 * step))
    close = close * (last_close / close[-1])
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": 1.0}, index=idx)


class FakeTicker:
    """Looks like yfinance.Ticker and counts how often the library is read."""

    def __init__(self, expiries, chains):
        self._expiries = tuple(expiries)
        self.chains = chains
        self.chain_reads = 0
        self.chain_dates: list[str] = []
        self.options_reads = 0

    @property
    def options(self):
        self.options_reads += 1
        return self._expiries

    def option_chain(self, date_str):
        self.chain_reads += 1
        self.chain_dates.append(date_str)
        calls, puts, underlying = self.chains[date_str]
        return SimpleNamespace(calls=calls.copy(), puts=puts.copy(), underlying=dict(underlying))


def _frame(rows):
    """DataFrame with the yfinance option columns; ``lastTradeDate`` is a tz-aware UTC Timestamp."""
    df = pd.DataFrame(rows, columns=COLUMNS)
    df["lastTradeDate"] = pd.to_datetime(df["lastTradeDate"], utc=True)
    return df


def _row(exp, right, k, **kw):
    """One option row with plain positive defaults; ``kw`` overrides any column."""
    iv = 0.40 if right == "C" else 0.42
    row = dict(contractSymbol=f"AMZN{exp:%y%m%d}{right}{round(k * 1000):08d}", lastTradeDate=TRADE, strike=float(k),
               lastPrice=3.0, bid=2.9, ask=3.1, change=1.0, percentChange=50.0, volume=100.0, openInterest=50,
               impliedVolatility=iv, inTheMoney=False)
    row.update(kw)
    return row


def _amzn_chain(exp: date, state="CLOSED"):
    """(calls, puts, underlying) for one AMZN expiry: no call at 240, no put at 270."""
    calls = [_row(exp, "C", k) for k in STRIKES if k != 240]
    puts = [_row(exp, "P", k) for k in STRIKES if k != 270]
    if exp == date(2026, 12, 24):
        calls = [_row(exp, "C", k, lastPrice=5.25, bid=5.5, ask=5.7, change=2.69, percentChange=105.08, volume=5790.0,
                      openInterest=1664, impliedVolatility=0.435919) if k == 255
                 else _row(exp, "C", k, lastPrice=0.2, bid=0.0, ask=0.0, impliedVolatility=0.00001) if k == 270
                 else _row(exp, "C", k) for k in STRIKES if k != 240]
        puts = [_row(exp, "P", k, lastPrice=6.10, bid=6.0, ask=6.2, volume=float("nan"), openInterest=0,
                     impliedVolatility=0.41) if k == 255 else _row(exp, "P", k) for k in STRIKES if k != 270]
    return _frame(calls), _frame(puts), dict(UNDERLYING, marketState=state)


def _amzn(expiries=EXPIRIES, state="CLOSED"):
    """FakeTicker for AMZN with a chain for every listed expiry."""
    return FakeTicker(expiries, {e: _amzn_chain(date.fromisoformat(e), state) for e in expiries})


def _polygon_contract(exp: str, right: str, k: float, close: float) -> dict:
    """One standard Polygon snapshot contract for AMZN, last traded in the 2026-11-27 session."""
    ns = int(pd.Timestamp("2026-11-27 21:00:00", tz="UTC").value)
    sym = f"O:AMZN{date.fromisoformat(exp):%y%m%d}{right[0].upper()}{round(k * 1000):08d}"
    return {"details": {"contract_type": right, "exercise_style": "american", "expiration_date": exp,
                        "strike_price": k, "ticker": sym},
            "day": {"close": close, "volume": 100, "last_updated": ns},
            "implied_volatility": 0.35, "open_interest": 500}


def _polygon_amzn(monkeypatch):
    """Patch the Polygon chain fetches with small hand-built AMZN chains (strikes 240-260, three expiries)."""
    exps = ["2026-12-04", "2026-12-18", "2026-12-24"]
    contracts = [_polygon_contract(e, right, float(k), round(max(CLOSE - k, 0) + 4.0, 2) if right == "call"
                                   else round(max(k - CLOSE, 0) + 4.0, 2))
                 for e in exps for k in (240, 245, 250, 255, 260) for right in ("call", "put")]

    def strip(symbol, spot, start, end, *, client=None, cache_dir=None, refresh=False, today=None):
        return list(contracts)

    def expiry(symbol, expiry, lo, hi, *, client=None, cache_dir=None, refresh=False, today=None):
        return [c for c in contracts if c["details"]["expiration_date"] == expiry.isoformat()]

    monkeypatch.setattr(pg, "fetch_chain_strip", strip, raising=False)
    monkeypatch.setattr(pg, "fetch_chain_expiry", expiry, raising=False)


@pytest.fixture
def live(monkeypatch):
    """AMZN on the Polygon source: bars end 2026-11-27 at 250.00, Yahoo served by a FakeTicker (spot 254.12),
    Polygon chain fetches that fail the test when called."""
    ticker = _amzn()
    polygon_calls: list[str] = []

    def no_strip(*a, **k):
        polygon_calls.append("strip")
        pytest.fail("Polygon chain strip was called")

    def no_expiry(*a, **k):
        polygon_calls.append("expiry")
        pytest.fail("Polygon chain expiry was called")

    bars = _bars("2026-11-27", CLOSE)
    monkeypatch.setattr(yahoo, "_ticker", lambda symbol: ticker)
    monkeypatch.setattr(pg, "fetch_chain_strip", no_strip, raising=False)
    monkeypatch.setattr(pg, "fetch_chain_expiry", no_expiry, raising=False)
    monkeypatch.setattr(mk.polygon, "load_or_fetch", lambda t, refresh=False, **kw: bars)
    monkeypatch.setattr(mk.fred, "load",
                        lambda name: pd.Series(4.34 if name == "DGS3MO" else 38.5,
                                               index=pd.bdate_range("2026-06-01", "2026-12-31")))
    mk.clear_cache()
    settings = Settings()
    settings.market.source = "polygon"
    settings.market.ticker = "AMZN"
    try:
        yield SimpleNamespace(settings=settings, ticker=ticker, polygon_calls=polygon_calls, bars=bars)
    finally:
        mk.clear_cache()
    assert polygon_calls == []


def _instant(s: str) -> datetime:
    """An ISO-8601 string (``Z`` or offset) as an aware datetime."""
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _row_at(j, strike):
    return next(r for r in j["rows"] if r["strike"] == strike)


def _fail_yahoo(monkeypatch):
    """Yahoo does not answer: the library raises an ordinary error."""
    def down(symbol):
        raise ConnectionError("no network")
    monkeypatch.setattr(yahoo, "_ticker", down)


def test_live_chain_fields(live):
    r = _chain(live.settings)
    assert r.status_code == 200
    j = r.json()
    assert j["provider"] == "yahoo"
    assert j["source"] == "market"
    assert j["note"] is None
    assert j["provider_note"] is None
    assert j["delayed_minutes"] == 15
    assert j["spot"] == 254.12
    assert j["refresh_seconds"] is None
    assert j["market_session"] == "2026-11-27"
    assert j["warnings"] == []
    assert j["fetched_at"] is not None
    q = dict(j["quote"])
    assert _instant(q.pop("time")) == _instant("2026-11-27T18:00:01Z")
    assert q == {"name": "Amazon.com, Inc.", "price": 254.12, "change": 9.69, "change_pct": 3.9643,
                 "market_state": "closed"}


def test_default_expiry_nearest_30_days(live):
    j = _chain(live.settings).json()
    assert j["expiry"] == "2026-12-24"
    assert j["tenor_days"] == 27


def test_expiries_are_all_listed(live):
    j = _chain(live.settings).json()
    assert [e["expiry"] for e in j["expiries"]] == EXPIRIES
    assert [e["tenor_days"] for e in j["expiries"]] == [7, 21, 27, 49]
    assert [e["atm_iv"] for e in j["expiries"]] == [None] * 4


def test_unlisted_expiry_gives_default(live):
    r = _chain(live.settings, expiry="2026-12-25")
    assert r.status_code == 200
    j = r.json()
    assert j["provider"] == "yahoo"
    assert j["expiry"] == "2026-12-24"


def test_rows_are_listed_strikes_in_range(live):
    j = _chain(live.settings, width_pct=3).json()
    assert [r["strike"] for r in j["rows"]] == [250, 252.5, 255, 257.5, 260]
    assert _row_at(j, 255)["moneyness_pct"] == pytest.approx(100 * 255 / 254.12, abs=1e-9)
    assert j["range_usd"] == pytest.approx(7.6236, abs=1e-9)
    assert j["range_pct"] == pytest.approx(3.0, abs=1e-9)


def test_width_usd_wins(live):
    j = _chain(live.settings, width_usd=3, width_pct=12).json()
    assert [r["strike"] for r in j["rows"]] == [252.5, 255]
    assert j["range_usd"] == pytest.approx(3.0, abs=1e-9)
    assert j["range_pct"] == pytest.approx(100 * 3 / 254.12, abs=1e-9)


def test_all_strikes_in_range_listed(live):
    j = _chain(live.settings, width_pct=12, max_strikes=5).json()
    assert [r["strike"] for r in j["rows"]] == [240, 245, 250, 252.5, 255, 257.5, 260, 265, 270]
    assert j["capped"] is False


def test_safety_cap_201(live, monkeypatch):
    exp = date(2026, 12, 24)                                  # 300 strikes 105..404; range 54.12..454.12 holds all
    strikes = range(105, 405)
    chains = {"2026-12-24": (_frame([_row(exp, "C", k) for k in strikes]), _frame([_row(exp, "P", k) for k in strikes]),
                             dict(UNDERLYING))}
    monkeypatch.setattr(yahoo, "_ticker", lambda symbol: FakeTicker(["2026-12-24"], chains))
    j = _chain(live.settings, width_usd=200, max_strikes=5).json()
    # nearest 254.12 by distance, ties lower: 254 (0.12), 255 (0.88), 253, 256, ...: 101 below incl. 254, 100 above
    assert [r["strike"] for r in j["rows"]] == [float(k) for k in range(154, 355)]
    assert len(j["rows"]) == 201
    assert j["capped"] is True


def test_capped_false_on_other_paths(live, monkeypatch):
    assert _chain(Settings()).json()["capped"] is False
    _fail_yahoo(monkeypatch)
    _polygon_amzn(monkeypatch)
    j = _chain(live.settings).json()
    assert j["provider"] == "polygon"
    assert j["capped"] is False


def test_atm_row(live):
    j = _chain(live.settings).json()
    atm = [r["strike"] for r in j["rows"] if r["atm"]]
    assert atm == [255]


def test_market_fields_merged(live):
    j = _chain(live.settings).json()
    row = _row_at(j, 255)
    c, p = row["call"], row["put"]
    assert c["market"] == 5.25
    assert c["bid"] == 5.5
    assert c["ask"] == 5.7
    assert c["change"] == 2.69
    assert c["change_pct"] == 105.08
    assert c["volume"] == 5790
    assert c["open_interest"] == 1664
    assert c["iv"] == 0.435919
    assert c["contract"] == "AMZN261224C00255000"
    assert _instant(c["last_trade"]) == _instant("2026-11-27T17:59:36Z")
    assert p["bid"] == 6.0
    assert p["ask"] == 6.2
    assert p["volume"] is None
    assert p["open_interest"] == 0


def test_unlisted_side_is_none(live):
    j = _chain(live.settings, width_pct=12).json()
    for strike, side in ((270, "put"), (240, "call")):
        q = _row_at(j, strike)[side]
        for f in ("market", "bid", "ask", "iv"):
            assert q[f] is None, (strike, side, f)
        assert q["model"] > 0


def test_itm_flags(live):
    j = _chain(live.settings).json()
    assert _row_at(j, 250)["call"]["itm"] is True
    assert _row_at(j, 255)["call"]["itm"] is False
    assert _row_at(j, 250)["put"]["itm"] is False
    assert _row_at(j, 255)["put"]["itm"] is True


def test_model_priced_at_live_spot(live):
    j = _chain(live.settings).json()
    steps = Settings().pricing.tree_steps

    def price(spot):
        return float(pricing.price_and_greeks(spot, [255.0], 27 / 365, j["rate"], j["sigma"], j["q"], "C",
                                              j["american"], steps=steps).price[0])

    model = _row_at(j, 255)["call"]["model"]
    assert model == pytest.approx(price(254.12), abs=1e-9)
    assert model != pytest.approx(price(250.00), abs=1e-9)


def test_refresh_seconds_when_open(live, monkeypatch):
    monkeypatch.setattr(yahoo, "_ticker", lambda symbol: _amzn(state="REGULAR"))
    j = _chain(live.settings).json()
    assert j["refresh_seconds"] == 15
    assert j["quote"]["market_state"] == "open"


def test_term_structure_off_by_default(live):
    j = _chain(live.settings).json()
    assert j["term_structure"] == []
    assert live.ticker.chain_reads == 1
    assert live.ticker.chain_dates == ["2026-12-24"]


def test_term_structure_with_term(live):
    j = _chain(live.settings, with_term=True).json()
    ts = j["term_structure"]
    assert [t["expiry"] for t in ts] == EXPIRIES
    by = {t["expiry"]: t["atm_iv"] for t in ts}
    assert by["2026-12-24"] == pytest.approx((0.435919 + 0.41) / 2, abs=1e-9)
    for e in ("2026-12-04", "2026-12-18", "2027-01-15"):
        assert by[e] == pytest.approx(0.41, abs=1e-9)


def test_term_structure_caps_at_12(live, monkeypatch):
    weekly = [(date(2026, 12, 4) + timedelta(days=7 * i)).isoformat() for i in range(30)]
    monkeypatch.setattr(yahoo, "_ticker", lambda symbol: _amzn(expiries=weekly))
    j = _chain(live.settings, with_term=True).json()
    got = [t["expiry"] for t in j["term_structure"]]
    assert len(got) == 12
    assert got == sorted(got)
    assert weekly[0] in got and weekly[-1] in got
    assert set(got) <= set(weekly)


def test_term_failure_does_not_break_main_chain(live):
    del live.ticker.chains["2027-01-15"]                      # option_chain for this far expiry raises KeyError
    j = _chain(live.settings, with_term=True).json()
    assert j["provider"] == "yahoo"
    assert [t["expiry"] for t in j["term_structure"]] == EXPIRIES[:3]
    assert _chain(live.settings).json()["provider"] == "yahoo"


def test_refresh_flag_reaches_yahoo(live, monkeypatch):
    seen = {"chain": [], "expiries": []}
    real_chain, real_expiries = yahoo.fetch_chain, yahoo.fetch_expiries

    def chain(*a, **k):
        seen["chain"].append(k.get("refresh"))
        return real_chain(*a, **k)

    def expiries(*a, **k):
        seen["expiries"].append(k.get("refresh"))
        return real_expiries(*a, **k)

    monkeypatch.setattr(yahoo, "fetch_chain", chain)
    monkeypatch.setattr(yahoo, "fetch_expiries", expiries)
    assert _chain(live.settings, refresh=True).status_code == 200
    assert seen["chain"] and seen["expiries"]
    assert all(f is True for f in seen["chain"] + seen["expiries"])


def test_falls_back_to_polygon(live, monkeypatch):
    _fail_yahoo(monkeypatch)
    _polygon_amzn(monkeypatch)
    r = _chain(live.settings)
    assert r.status_code == 200
    j = r.json()
    assert j["provider"] == "polygon"
    assert j["source"] == "market"
    assert j["provider_note"] == "Live quotes unavailable: Yahoo did not answer for AMZN. Showing end-of-day prices."
    assert j["quote"] is None
    assert j["delayed_minutes"] is None
    for row in j["rows"]:
        for side in ("call", "put"):
            assert row[side]["bid"] is None and row[side]["ask"] is None
            assert isinstance(row[side]["itm"], bool)


def test_falls_back_to_model(live, monkeypatch):
    _fail_yahoo(monkeypatch)

    def boom(*a, **k):
        raise RuntimeError("Your Polygon plan does not cover AMZN (403)")

    monkeypatch.setattr(pg, "fetch_chain_strip", boom, raising=False)
    r = _chain(live.settings)
    assert r.status_code == 200
    j = r.json()
    assert j["provider"] is None
    assert j["source"] == "model"
    assert j["note"] == ("Market chain unavailable: Your Polygon plan does not cover AMZN (403). "
                         "Prices come from the model.")


def test_fallback_ignores_yahoo_expiry(live, monkeypatch):
    _fail_yahoo(monkeypatch)
    _polygon_amzn(monkeypatch)
    default = _chain(live.settings).json()
    r = _chain(live.settings, expiry="2027-01-15")
    assert r.status_code == 200
    j = r.json()
    assert j["provider"] == "polygon"
    assert j["expiry"] == default["expiry"]
    assert "2027-01-15" not in [e["expiry"] for e in j["expiries"]]

    def boom(*a, **k):
        raise RuntimeError("Your Polygon plan does not cover AMZN (403)")

    monkeypatch.setattr(pg, "fetch_chain_strip", boom, raising=False)
    default = _chain(live.settings).json()
    r = _chain(live.settings, expiry="2027-01-15")
    assert r.status_code == 200
    j = r.json()
    assert j["source"] == "model"
    assert j["expiry"] == default["expiry"]


def test_no_strike_in_range_falls_back(live, monkeypatch):
    _polygon_amzn(monkeypatch)
    r = _chain(live.settings, width_usd=0.5)
    assert r.status_code == 200
    assert r.json()["provider"] == "polygon"


def test_class_source_past_date_untouched(live):
    r = _chain(Settings(), as_of="2024-06-03")
    assert r.status_code == 200
    j = r.json()
    assert j["provider"] is None
    assert j["source"] == "model"
    assert j["quote"] is None
    assert live.ticker.chain_reads == 0 and live.ticker.options_reads == 0
    for row in j["rows"]:
        for side in ("call", "put"):
            assert isinstance(row[side]["itm"], bool)
    assert j["range_pct"] == pytest.approx(12.0, abs=1e-9)
    assert j["range_usd"] == pytest.approx(12 * j["spot"] / 100, abs=1e-9)


def test_past_as_of_no_yahoo(live):
    past = str(live.bars.index[-31].date())
    r = _chain(live.settings, as_of=past)
    assert r.status_code == 200
    assert live.ticker.chain_reads == 0 and live.ticker.options_reads == 0
    assert r.json()["provider"] is None


def test_validation(live):
    assert _chain(live.settings, width_usd=0).status_code == 422
    assert _chain(live.settings, max_strikes=202).status_code == 422
    assert _chain(live.settings, max_strikes=201).status_code == 200


# ---- USATECH on NDX (task T56t; contract 02-pages.md section 11.2; no network) ----
@pytest.fixture
def usatech(monkeypatch):
    """Class source, USATECH, splice on (NDX bars end 2026-11-27). Yahoo answers for ``^NDX`` only; Polygon chain
    fetches fail the test when called."""
    ticker = _amzn()
    seen: list[str] = []
    polygon_calls: list[str] = []

    def only_ndx(symbol):
        seen.append(symbol)
        if symbol != "^NDX":
            raise ConnectionError(f"Yahoo is off for {symbol}")
        return ticker

    def no_polygon(*a, **k):
        polygon_calls.append("chain")
        pytest.fail("Polygon chain was called")

    bars = _bars("2026-11-27", 25000.0, n=400)
    monkeypatch.setattr(mk, "_ndx_bars", lambda: bars, raising=False)
    monkeypatch.setattr(yahoo, "_ticker", only_ndx)
    monkeypatch.setattr(pg, "fetch_chain_strip", no_polygon, raising=False)
    monkeypatch.setattr(pg, "fetch_chain_expiry", no_polygon, raising=False)
    monkeypatch.setattr(mk.fred, "load",
                        lambda name: pd.Series(4.34 if name == "DGS3MO" else 38.5,
                                               index=pd.bdate_range("2025-06-02", "2026-12-31")))
    mk.clear_cache()
    try:
        yield SimpleNamespace(settings=Settings(), ticker=ticker, seen=seen, polygon_calls=polygon_calls)
    finally:
        mk.clear_cache()


def test_usatech_latest_uses_ndx_yahoo(usatech):
    r = _chain(usatech.settings)
    assert r.status_code == 200
    j = r.json()
    assert j["provider"] == "yahoo"
    assert j["source"] == "market"
    assert j["quote"]["name"] == "US Tech 100"
    assert [e["expiry"] for e in j["expiries"]] == EXPIRIES
    assert set(usatech.seen) == {"^NDX"}
    assert usatech.polygon_calls == []


def test_usatech_past_date_model_only(usatech):
    r = _chain(usatech.settings, as_of="2024-06-03")
    assert r.status_code == 200
    j = r.json()
    assert j["source"] == "model"
    assert j["provider"] is None
    assert j["note"] == "Market prices exist for the latest session only. Prices come from the model."
    assert usatech.ticker.chain_reads == 0 and usatech.ticker.options_reads == 0
    assert usatech.polygon_calls == []


def test_usatech_polygon_fallback_uses_indx(usatech, monkeypatch):
    _fail_yahoo(monkeypatch)
    symbols: list[str] = []
    exps = ["2026-12-04", "2026-12-18", "2026-12-24"]
    contracts = []
    for e in exps:
        for k in (24500, 24750, 25000, 25250, 25500):
            for right in ("call", "put"):
                c = _polygon_contract(e, right, float(k), 100.0)
                c["details"]["ticker"] = c["details"]["ticker"].replace("O:AMZN", "O:NDX")
                contracts.append(c)

    def strip(symbol, spot, start, end, **kw):
        symbols.append(symbol)
        return list(contracts)

    def expiry(symbol, expiry, lo, hi, **kw):
        symbols.append(symbol)
        return [c for c in contracts if c["details"]["expiration_date"] == expiry.isoformat()]

    monkeypatch.setattr(pg, "fetch_chain_strip", strip, raising=False)
    monkeypatch.setattr(pg, "fetch_chain_expiry", expiry, raising=False)
    r = _chain(usatech.settings)
    assert r.status_code == 200
    j = r.json()
    assert j["provider"] == "polygon"
    assert j["source"] == "market"
    assert symbols and set(symbols) == {"NDX"}


DEC1 = 1796148001                    # 2026-12-01 18:00:01 UTC, the Dec 1 session


def _dec1_session(ticker):
    """Move every quote of a FakeTicker to the Dec 1 session."""
    for _, _, underlying in ticker.chains.values():
        underlying["regularMarketTime"] = DEC1


def _bar_feed(monkeypatch, stale, fresh):
    """Polygon bars: `stale` until a refresh is asked for, then `fresh` (as the parquet cache would). Returns the
    list of `refresh` flags seen."""
    seen = []

    def load(t, refresh=False, **kw):
        seen.append(refresh)
        return fresh if True in seen else stale

    monkeypatch.setattr(mk.polygon, "load_or_fetch", load)
    mk.clear_cache()
    return seen


def test_yahoo_path_refreshes_stale_bars_once(live, monkeypatch):
    _dec1_session(live.ticker)
    seen = _bar_feed(monkeypatch, live.bars, _bars("2026-12-01", 255.0))
    r = _chain(live.settings)
    assert r.status_code == 200, r.text
    j = r.json()
    assert seen.count(True) == 1
    assert j["as_of"] == "2026-12-01"
    assert j["market_session"] == "2026-12-01"
    assert j["warnings"] == []
    assert next(e for e in j["expiries"] if e["expiry"] == "2026-12-04")["tenor_days"] == 3


def test_yahoo_path_tenor_days_from_session_when_bars_stay_stale(live, monkeypatch):
    ticker = _amzn(expiries=["2026-12-02", "2026-12-18", "2026-12-24"])
    _dec1_session(ticker)
    monkeypatch.setattr(yahoo, "_ticker", lambda symbol: ticker)
    seen = _bar_feed(monkeypatch, live.bars, live.bars)
    r = _chain(live.settings, expiry="2026-12-02")
    assert r.status_code == 200, r.text
    j = r.json()
    assert seen.count(True) == 1
    assert j["as_of"] == "2026-11-27"
    assert j["expiry"] == "2026-12-02" and j["tenor_days"] == 1
    assert next(e for e in j["expiries"] if e["expiry"] == "2026-12-02")["tenor_days"] == 1
    assert "Price bars end 2026-11-27; the chain is from 2026-12-01" in j["warnings"]


def test_yahoo_path_no_refresh_when_bars_current(live, monkeypatch):
    seen = _bar_feed(monkeypatch, live.bars, live.bars)
    r = _chain(live.settings)
    assert r.status_code == 200, r.text
    assert True not in seen
    assert r.json()["warnings"] == []


def test_yahoo_path_keeps_quotes_when_refresh_fails(live, monkeypatch):
    ticker = _amzn(expiries=["2026-12-02", "2026-12-18", "2026-12-24"])
    _dec1_session(ticker)
    monkeypatch.setattr(yahoo, "_ticker", lambda symbol: ticker)

    def load(t, refresh=False, **kw):
        if refresh:
            raise RuntimeError("Polygon is down")
        return live.bars

    monkeypatch.setattr(mk.polygon, "load_or_fetch", load)
    mk.clear_cache()
    r = _chain(live.settings, expiry="2026-12-02")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["provider"] == "yahoo" and j["source"] == "market" and j["note"] is None
    assert j["as_of"] == "2026-11-27"
    assert j["tenor_days"] == 1
    assert "Price bars end 2026-11-27; the chain is from 2026-12-01" in j["warnings"]


# ---- entry prices (T74, D89, 02-pages.md §13) ----
def test_chain_quote_buy_at_ask_sell_at_bid(live):
    j = _chain(live.settings).json()
    c = _row_at(j, 255)["call"]
    assert (c["buy_price"], c["buy_source"]) == (5.7, "ask")
    assert (c["sell_price"], c["sell_source"]) == (5.5, "bid")
    p = _row_at(j, 255)["put"]
    assert (p["buy_price"], p["buy_source"], p["sell_price"], p["sell_source"]) == (6.2, "ask", 6.0, "bid")
    from backend.app.options.chain import _entry
    q = _row_at(j, 255)["call"] | {"bid": 0.0, "ask": 0.5}
    from backend.app.options.schemas import ChainQuote
    e = _entry(ChainQuote(**q))
    assert (e.buy_price, e.buy_source, e.sell_price, e.sell_source) == (0.5, "ask", 0.0, "bid")


def test_chain_quote_falls_back_to_last_then_model(live, monkeypatch):
    j = _chain(live.settings, width_pct=12).json()
    c = _row_at(j, 270)["call"]                       # ask 0, last 0.2
    assert (c["buy_price"], c["buy_source"], c["sell_price"], c["sell_source"]) == (0.2, "last", 0.2, "last")
    for strike, side in ((270, "put"), (240, "call")):   # unlisted: the model price
        q = _row_at(j, strike)[side]
        assert (q["buy_price"], q["buy_source"]) == (q["model"], "model")
        assert (q["sell_price"], q["sell_source"]) == (q["model"], "model")
    yahoo.reset()
    _fail_yahoo(monkeypatch)                            # Polygon close only: last
    _polygon_amzn(monkeypatch)
    jp = _chain(live.settings).json()
    q = _row_at(jp, 250)["call"]
    assert (q["buy_price"], q["buy_source"], q["sell_price"], q["sell_source"]) == (q["market"], "last", q["market"], "last")
    m = _chain(Settings()).json()                       # class source, model only
    for row in m["rows"]:
        for side in ("call", "put"):
            q = row[side]
            assert q["buy_price"] == q["sell_price"] == q["model"]
            assert q["buy_source"] == q["sell_source"] == "model"
