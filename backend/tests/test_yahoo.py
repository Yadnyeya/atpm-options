"""Tests for the Yahoo feed ``backend/app/options/yahoo.py`` (task T51t).

Contract: docs/plans/options-lab/02-pages.md §10.1. The feature does not exist yet, so every
test in this file fails. No test reaches the network: ``yahoo._ticker`` is replaced by a FakeTicker
that looks like ``yfinance.Ticker`` (``.options``, ``.option_chain(date_str)``).
"""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

try:
    from backend.app.options import yahoo
    _IMPORT_ERROR = None
except ImportError as _e:            # the feature is not built yet
    yahoo = None
    _IMPORT_ERROR = _e

UTC = timezone.utc
COLUMNS = ["contractSymbol", "lastTradeDate", "strike", "lastPrice", "bid", "ask", "change", "percentChange",
           "volume", "openInterest", "impliedVolatility", "inTheMoney"]
UNDERLYING = {"shortName": "Amazon.com, Inc.", "regularMarketPrice": 254.12, "regularMarketChange": 9.69,
              "regularMarketChangePercent": 3.9643, "regularMarketTime": 1795802401, "marketState": "CLOSED"}
EXPIRIES = ["2026-12-04", "2026-12-18", "2026-12-24", "2027-01-15"]
STRIKES = [240, 245, 250, 252.5, 255, 257.5, 260, 265, 270]
TRADE = "2026-11-27 17:59:36+00:00"
D1224 = date(2026, 12, 24)


@pytest.fixture(autouse=True)
def _yahoo():
    """The feature must import; every test starts and ends with an empty cache and breaker."""
    assert yahoo is not None, f"backend/app/options/yahoo.py is missing: {_IMPORT_ERROR!r}"
    yahoo.reset()
    yield
    yahoo.reset()


class FakeTicker:
    """Looks like yfinance.Ticker and counts how often the library is read."""

    def __init__(self, expiries, chains):
        self._expiries = tuple(expiries)
        self.chains = chains
        self.chain_reads = 0
        self.options_reads = 0
        self.error = None

    @property
    def options(self):
        self.options_reads += 1
        return self._expiries

    def option_chain(self, date_str):
        self.chain_reads += 1
        if self.error is not None:
            raise self.error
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


def _amzn_chain(exp: date, state="CLOSED", underlying=None):
    """(calls, puts, underlying) for one AMZN expiry: no call at 240, no put at 270."""
    calls = [_row(exp, "C", k) for k in STRIKES if k != 240]
    puts = [_row(exp, "P", k) for k in STRIKES if k != 270]
    if exp == D1224:
        calls = [_row(exp, "C", k, lastPrice=5.25, bid=5.5, ask=5.7, change=2.69, percentChange=105.08, volume=5790.0,
                      openInterest=1664, impliedVolatility=0.435919) if k == 255
                 else _row(exp, "C", k, lastPrice=0.2, bid=0.0, ask=0.0, impliedVolatility=0.00001) if k == 270
                 else _row(exp, "C", k) for k in STRIKES if k != 240]
        puts = [_row(exp, "P", k, lastPrice=6.10, bid=6.0, ask=6.2, volume=float("nan"), openInterest=0,
                     impliedVolatility=0.41) if k == 255 else _row(exp, "P", k) for k in STRIKES if k != 270]
    und = dict(UNDERLYING, marketState=state) if underlying is None else underlying
    return _frame(calls), _frame(puts), und


def _amzn(state="CLOSED", underlying=None):
    """FakeTicker for AMZN with four expiries."""
    chains = {e: _amzn_chain(date.fromisoformat(e), state, underlying) for e in EXPIRIES}
    return FakeTicker(EXPIRIES, chains)


def _use(monkeypatch, ticker):
    """Make ``yahoo._ticker`` return ``ticker``."""
    monkeypatch.setattr(yahoo, "_ticker", lambda symbol: ticker)
    return ticker


def _contract(contracts, right, strike):
    return next(c for c in contracts if c["right"] == right and c["strike"] == strike)


def test_symbol_mapping():
    assert yahoo.symbol("I:NDX") == "^NDX"
    assert yahoo.symbol("BRK.B") == "BRK-B"
    assert yahoo.symbol("aapl") == "AAPL"
    assert yahoo.symbol("QQQ") == "QQQ"


def test_expiries_sorted_dates(monkeypatch):
    _use(monkeypatch, FakeTicker(["2027-01-15", "2026-12-04", "2026-12-24", "2026-12-18"], {}))
    assert yahoo.fetch_expiries("AMZN") == [date(2026, 12, 4), date(2026, 12, 18), date(2026, 12, 24),
                                            date(2027, 1, 15)]


def test_no_listed_options_raises(monkeypatch):
    _use(monkeypatch, FakeTicker((), {}))
    with pytest.raises(RuntimeError, match="Yahoo has no listed options for ZZZ"):
        yahoo.fetch_expiries("ZZZ")


def test_chain_quote_fields(monkeypatch):
    _use(monkeypatch, _amzn())
    q = yahoo.fetch_chain("AMZN", D1224)["quote"]
    assert q["name"] == "Amazon.com, Inc."
    assert q["price"] == 254.12
    assert q["change"] == 9.69
    assert q["change_pct"] == 3.9643
    assert q["time"] == datetime(2026, 11, 27, 18, 0, 1, tzinfo=UTC)
    assert q["market_state"] == "closed"


def test_market_state_mapping(monkeypatch):
    for raw, want in [("REGULAR", "open"), ("PRE", "pre"), ("PREPRE", "pre"), ("POST", "post"),
                      ("POSTPOST", "post"), ("CLOSED", "closed"), ("SOMETHING_NEW", "closed")]:
        yahoo.reset()
        _use(monkeypatch, _amzn(state=raw))
        assert yahoo.fetch_chain("AMZN", D1224)["quote"]["market_state"] == want, raw


def test_contract_fields(monkeypatch):
    _use(monkeypatch, _amzn())
    contracts = yahoo.fetch_chain("AMZN", D1224)["contracts"]
    c = _contract(contracts, "call", 255.0)
    assert c["right"] == "call"
    assert c["strike"] == 255.0
    assert c["contract"] == "AMZN261224C00255000"
    assert c["last"] == 5.25
    assert c["bid"] == 5.5
    assert c["ask"] == 5.7
    assert c["change"] == 2.69
    assert c["change_pct"] == 105.08
    assert c["volume"] == 5790
    assert c["open_interest"] == 1664
    assert c["iv"] == 0.435919
    assert c["last_trade"] == datetime(2026, 11, 27, 17, 59, 36, tzinfo=UTC)
    rights = [x["right"] for x in contracts]
    assert rights == ["call"] * 8 + ["put"] * 8                    # calls before puts


def test_cleaning(monkeypatch):
    calls, puts, und = _amzn_chain(D1224)
    calls.loc[calls.strike == 245.0, ["lastPrice", "change", "percentChange"]] = [0.0, 1.5, 2.0]
    _use(monkeypatch, FakeTicker(EXPIRIES, {"2026-12-24": (calls, puts, und)}))
    contracts = yahoo.fetch_chain("AMZN", D1224)["contracts"]
    p = _contract(contracts, "put", 255.0)
    assert p["volume"] is None
    assert p["open_interest"] == 0
    c = _contract(contracts, "call", 270.0)
    assert c["bid"] is None
    assert c["ask"] is None
    assert c["iv"] is None
    assert c["last"] == 0.2
    z = _contract(contracts, "call", 245.0)
    assert z["last"] is None
    assert z["change"] is None
    assert z["change_pct"] is None


def test_no_price_raises(monkeypatch):
    for und in ({k: v for k, v in UNDERLYING.items() if k != "regularMarketPrice"},
                dict(UNDERLYING, regularMarketPrice=0)):
        yahoo.reset()
        _use(monkeypatch, _amzn(underlying=und))
        with pytest.raises(RuntimeError, match="Yahoo has no price for AMZN"):
            yahoo.fetch_chain("AMZN", D1224)


def test_library_error_wrapped(monkeypatch):
    t = _use(monkeypatch, _amzn())
    t.error = ValueError("boom")
    with pytest.raises(RuntimeError, match="Yahoo did not answer for AMZN"):
        yahoo.fetch_chain("AMZN", D1224)


def test_cache_ttl_closed(monkeypatch):
    t = _use(monkeypatch, _amzn(state="CLOSED"))
    yahoo.fetch_chain("AMZN", D1224, now=0)
    yahoo.fetch_chain("AMZN", D1224, now=299)
    assert t.chain_reads == 1
    yahoo.fetch_chain("AMZN", D1224, now=301)
    assert t.chain_reads == 2


def test_cache_ttl_open(monkeypatch):
    t = _use(monkeypatch, _amzn(state="REGULAR"))
    yahoo.fetch_chain("AMZN", D1224, now=0)
    yahoo.fetch_chain("AMZN", D1224, now=9)
    assert t.chain_reads == 1
    yahoo.fetch_chain("AMZN", D1224, now=11)
    assert t.chain_reads == 2


def test_refresh_skips_cache(monkeypatch):
    t = _use(monkeypatch, _amzn())
    yahoo.fetch_chain("AMZN", D1224, now=0)
    yahoo.fetch_chain("AMZN", D1224, refresh=True, now=1)
    assert t.chain_reads == 2


def test_expiries_cached(monkeypatch):
    t = _use(monkeypatch, _amzn())
    yahoo.fetch_expiries("AMZN", now=0)
    yahoo.fetch_expiries("AMZN", now=299)
    assert t.options_reads == 1
    yahoo.fetch_expiries("AMZN", now=301)
    assert t.options_reads == 2


def test_circuit_breaker(monkeypatch):
    t = _use(monkeypatch, _amzn())
    t.error = ValueError("boom")
    with pytest.raises(RuntimeError, match="Yahoo did not answer for AMZN") as first:
        yahoo.fetch_chain("AMZN", D1224, now=100)
    reads = (t.chain_reads, t.options_reads)
    assert t.chain_reads >= 1
    with pytest.raises(RuntimeError) as second:
        yahoo.fetch_chain("AMZN", D1224, now=130)
    assert str(second.value) == str(first.value)
    assert (t.chain_reads, t.options_reads) == reads                 # no library call inside 60 s
    with pytest.raises(RuntimeError):
        yahoo.fetch_chain("AMZN", D1224, now=161)
    assert t.chain_reads == reads[0] + 1                             # the library is called again


def test_trip_false_does_not_open_breaker(monkeypatch):
    t = _use(monkeypatch, _amzn())
    t.error = ValueError("boom")
    with pytest.raises(RuntimeError, match="Yahoo did not answer for AMZN"):
        yahoo.fetch_chain("AMZN", D1224, trip=False, now=100)
    reads = t.chain_reads
    t.error = None
    assert yahoo.fetch_chain("AMZN", D1224, now=101)["quote"]["price"] == 254.12
    assert t.chain_reads == reads + 1                                # the library was reached again


def test_reset_clears(monkeypatch):
    t = _use(monkeypatch, _amzn())
    yahoo.fetch_chain("AMZN", D1224, now=0)
    yahoo.fetch_chain("AMZN", D1224, now=1)
    assert t.chain_reads == 1
    yahoo.reset()
    yahoo.fetch_chain("AMZN", D1224, now=2)
    assert t.chain_reads == 2
