"""Scenario-grid tests (task T38t, 02-pages §5.3). Endpoints do not exist yet: these
fail on the POST to /scenarios with 404."""
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def _default_book():
    meta = client.get("/api/v1/options/meta").json()
    return {"legs": meta["presets"][meta["default_preset"]]}


def _long_call_book():
    return {"legs": [{"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100.0, "tenor_days": 30, "style": "auto"}]}


def post_scenarios(book=None, **over):
    body = {"book": book if book is not None else _default_book()}
    body.update(over)
    return client.post("/api/v1/options/scenarios", json=body)


def test_grid_shape_and_axes():
    j = post_scenarios().json()
    assert j["spot_moves_pct"] == [-20, -15, -10, -5, 0, 5, 10, 15, 20]
    assert j["vol_moves_pts"] == [-10, -5, 0, 5, 10]
    assert len(j["pnl_unhedged"]) == 5 and len(j["pnl_unhedged"][0]) == 9
    assert len(j["pnl_hedged"]) == 5 and len(j["pnl_hedged"][0]) == 9
    spot = j["spot"]
    for i in range(9):
        assert j["spot_levels"][i] == pytest.approx(spot * (1 + j["spot_moves_pct"][i] / 100), abs=1e-9)
    assert j["days"] == 0


def test_centre_cell_zero():
    j = post_scenarios().json()
    assert j["pnl_unhedged"][2][4] == pytest.approx(0, abs=1e-6)
    assert j["pnl_hedged"][2][4] == pytest.approx(0, abs=1e-6)


def test_matches_run_stress():
    """Each grid cell is the one stress function (var.run_stress) on today's book."""
    from backend.app.options import service as sv
    from backend.app.options.book import LegSpec, open_legs, value_book
    from backend.app.options.schemas import Book, Settings
    from backend.app.options.var import run_stress
    for days in (0, 3):
        grid_j = post_scenarios(days=days).json()
        s, book = Settings(), Book(**_default_book())
        mi = sv.market_inputs(s, None)
        legs = open_legs([LegSpec(**lg.model_dump()) for lg in book.legs], mi.price_date, mi.S, mi.kind)
        now = value_book(legs, mi.S, mi.vol, mi.r, s.market.q, mi.price_date, mult=s.market.multiplier,
                         steps=s.pricing.tree_steps, decay_years=0.0, greeks=True)
        h = -now.net["delta_units"].item()
        for spot, vol, ri, ci in ((-10, 5, grid_j["vol_moves_pts"].index(5), grid_j["spot_moves_pct"].index(-10)),
                                  (20, -10, grid_j["vol_moves_pts"].index(-10), grid_j["spot_moves_pct"].index(20))):
            row = run_stress(legs, mi.S, mi.vol, mi.r, h, [{"name": "", "spot_pct": spot, "vol_pts": vol, "days": days}],
                             s.market.multiplier, s.market.q, s.pricing.tree_steps, mi.price_date, now.value[0])[0]
            assert grid_j["pnl_unhedged"][ri][ci] == pytest.approx(row["pnl_unhedged"], abs=1e-6)
            assert grid_j["pnl_hedged"][ri][ci] == pytest.approx(row["pnl_hedged"], abs=1e-6)


def test_long_call_monotone():
    j = post_scenarios(book=_long_call_book()).json()
    unh = j["pnl_unhedged"]
    for row in unh:
        for i in range(1, 9):
            assert row[i] > row[i - 1]
    for c in range(9):
        for r in range(1, 5):
            assert unh[r][c] > unh[r - 1][c]


def test_hedged_smaller_for_spot_moves():
    j = post_scenarios(book=_long_call_book()).json()
    row = j["vol_moves_pts"].index(0)
    for s in (-5, 5):
        c = j["spot_moves_pct"].index(s)
        assert abs(j["pnl_hedged"][row][c]) < abs(j["pnl_unhedged"][row][c])


def test_vol_steps_one():
    j = post_scenarios(vol_steps=1).json()
    assert j["vol_moves_pts"] == [0]
    assert len(j["pnl_unhedged"]) == 1


def test_even_steps_422():
    assert post_scenarios(spot_steps=8).status_code == 422
    assert post_scenarios(vol_steps=4).status_code == 422


def test_empty_book_zeros():
    r = post_scenarios(book={"legs": []})
    assert r.status_code == 200
    j = r.json()
    assert all(v == 0 for row in j["pnl_unhedged"] for v in row)
    assert all(v == 0 for row in j["pnl_hedged"] for v in row)
    assert j["hedge_units"] == 0


def test_hedge_units_match_var():
    var_j = client.post("/api/v1/options/var", json={"book": _default_book()}).json()
    grid_j = post_scenarios().json()
    assert grid_j["hedge_units"] == pytest.approx(var_j["hedge_units"], abs=1e-9)


def test_speed_american():
    book = {"legs": [
        {"kind": "call", "qty": 1, "strike_mode": "pct", "strike": 100.0, "tenor_days": 30, "style": "american"},
        {"kind": "put", "qty": 1, "strike_mode": "pct", "strike": 100.0, "tenor_days": 30, "style": "american"},
    ]}
    t0 = time.time()
    r = post_scenarios(book=book, spot_steps=21, vol_steps=11)
    assert r.status_code == 200
    j = r.json()
    assert len(j["pnl_unhedged"]) == 11 and len(j["pnl_unhedged"][0]) == 21
    assert time.time() - t0 < 5
