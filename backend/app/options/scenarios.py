"""Spot × vol P&L grid valued by the stress engine (02-pages §5.3)."""
import numpy as np

from backend.app.options import service as sv
from backend.app.options.book import LegSpec, open_legs, value_book
from backend.app.options.schemas import ScenarioRequest, ScenarioResult
from backend.app.options.var import run_stress


def _axis(half_range: float, steps: int) -> np.ndarray:
    """Ascending `steps` points from −range to +range; `[0]` for one step."""
    return np.linspace(-half_range, half_range, steps) if steps > 1 else np.zeros(1)


def scenario_grid(req: ScenarioRequest) -> ScenarioResult:
    """Unhedged and hedged P&L for every (vol move, spot move) cell, as `/var` stress rows."""
    try:
        settings = req.settings
        mi = sv.market_inputs(settings, req.book.as_of)
        legs = open_legs([LegSpec(**leg.model_dump()) for leg in req.book.legs], mi.price_date, mi.S, mi.kind)
        cfg = sv.var_config(settings)
        now = value_book(legs, mi.S, mi.vol, mi.r, cfg.q, mi.price_date, mult=cfg.mult, steps=cfg.steps,
                         decay_years=0.0, greeks=True)
        hedge_units = -now.net["delta_units"].item() if cfg.hedge_mode == "delta" else 0.0
        spot_moves = _axis(req.spot_range_pct, req.spot_steps)
        vol_moves = _axis(req.vol_range_pts, req.vol_steps)
        cells = [{"name": "", "spot_pct": float(s), "vol_pts": float(v), "days": req.days}
                 for v in vol_moves for s in spot_moves]
        rows = run_stress(legs, mi.S, mi.vol, mi.r, hedge_units, cells, cfg.mult, cfg.q, cfg.steps, mi.price_date, now.value[0])
        shape = (len(vol_moves), len(spot_moves))
        grid = lambda key: np.array([r[key] for r in rows]).reshape(shape).tolist()
        return ScenarioResult(as_of=mi.price_date, spot=mi.S, spot_source=mi.spot_source, sigma=mi.vol,
                              hedge_units=hedge_units, days=req.days,
                              spot_moves_pct=spot_moves.tolist(), spot_levels=(mi.S * (1 + spot_moves / 100)).tolist(),
                              vol_moves_pts=vol_moves.tolist(), pnl_unhedged=grid("pnl_unhedged"),
                              pnl_hedged=grid("pnl_hedged"), warnings=list(mi.warnings))
    except (ValueError, RuntimeError) as e:
        raise sv.DomainError(str(e))
