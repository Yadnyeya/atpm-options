"""T70 (D85): /meta returns presets and `atm_strike` as $ strikes, snapped to the Yahoo chain when it is listed.

No network: the Yahoo calls the meta uses are replaced by fakes; the autouse fixture keeps the rest off.
"""
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.app.options import service as sv
from backend.app.options import yahoo
from backend.app.options.market import load_market

LISTED = [665.0, 670.0, 675.0]


@pytest.fixture
def listed(monkeypatch):
    """Yahoo quote 670.01 (session today) and one expiry 30 days out listing 665/670/675."""
    expiry = date.today() + timedelta(days=30)
    monkeypatch.setattr(yahoo, "quote", lambda t: {"price": 670.01, "time": datetime.now(timezone.utc)})
    monkeypatch.setattr(yahoo, "fetch_expiries", lambda t, **k: [expiry])
    monkeypatch.setattr(yahoo, "fetch_chain", lambda t, e, **k: {"contracts": [
        {"strike": k_, "right": r} for k_ in LISTED for r in ("call", "put")]})


def test_meta_presets_use_price_strikes(listed):
    m = sv.meta("class", "USATECH")
    assert [(lg.kind, lg.strike_mode, lg.strike) for lg in m.presets["short_straddle"]] == [
        ("call", "abs", 670.0), ("put", "abs", 670.0)]
    assert all(lg.strike_mode == "abs" for name, legs in m.presets.items() for lg in legs if lg.kind != "underlying")
    assert [lg.strike for lg in m.presets["short_strangle"]] == [675.0, 665.0]


def test_meta_presets_round_without_chain():
    close = float(load_market("class", "USATECH").close.iloc[-1])
    m = sv.meta("class", "USATECH")
    assert [(lg.strike_mode, lg.strike) for lg in m.presets["short_straddle"]] == [("abs", round(close, 2))] * 2
    bull = m.presets["bull_call_spread"]
    assert [lg.strike for lg in bull] == [round(close * 100 / 100, 2), round(close * 105 / 100, 2)]
    assert m.presets["covered_call"][0].kind == "underlying" and m.presets["covered_call"][0].strike_mode == "pct"


def test_meta_atm_strike(listed, monkeypatch):
    assert sv.meta("class", "USATECH").atm_strike == 670.0
    monkeypatch.setattr(yahoo, "fetch_expiries", lambda t, **k: (_ for _ in ()).throw(RuntimeError("off")))
    monkeypatch.setattr(yahoo, "quote", lambda t: None)
    close = float(load_market("class", "USATECH").close.iloc[-1])
    assert sv.meta("class", "USATECH").atm_strike == round(close, 2)
