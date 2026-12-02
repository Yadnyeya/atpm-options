"""Sweep engine (01-architecture §7.8, spec G4/A4).

Run the hedge replay once per value of one setting over the in-sample or
out-of-sample window, report each run's hedged stats, and pick the best value
by the objective.
"""
from dataclasses import replace
from datetime import date
from typing import Literal

import pandas as pd

from backend.app.options.hedge import run_replay

PARAM_FIELD: dict[str, str] = {
    "rebalance.every_n": "every_n",
    "rebalance.band_units": "band_units",
    "costs.hedge_bp": "hedge_bp",
    "rebalance.trigger": "trigger",
}
STAT_KEYS = ("hedge_error", "total_pnl", "sharpe", "total_costs", "n_hedge_trades")


def validate_values(param: str, values: list) -> list:
    """Clean values for param, raising ValueError on any rule break."""
    if not (1 <= len(values) <= 12):
        raise ValueError("A sweep needs 1 to 12 values")
    if param == "rebalance.every_n":
        out: list = []
        for v in values:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError("every_n values must be whole numbers of at least 1")
            if v != int(v) or v < 1:
                raise ValueError("every_n values must be whole numbers of at least 1")
            out.append(int(v))
        return out
    if param in ("rebalance.band_units", "costs.hedge_bp"):
        for v in values:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise ValueError(f"{param} values must be numbers of at least 0")
        return list(values)
    if param == "rebalance.trigger":
        for v in values:
            if v not in ("schedule", "band", "either"):
                raise ValueError("trigger values must be schedule, band or either")
        return list(values)
    raise ValueError(f"Unknown sweep parameter: {param}")


def best_value(rows: list[dict], objective: str):
    """Best row value: smallest hedge_error, largest total_pnl/sharpe; first on tie."""
    target = min(rows, key=lambda r: r["hedge_error"]) if objective == "hedge_error" else max(
        rows, key=lambda r: r[objective])
    return target["value"]


def run_sweep(frame: pd.DataFrame, sigma: pd.Series, base, kind: str, param: str, values: list,
              objective: str, window: str, is_range: tuple[date, date], oos_range: tuple[date, date]) -> dict:
    """Replay base per value of param over the window, return sweep report."""
    if objective not in ("hedge_error", "total_pnl", "sharpe"):
        raise ValueError(f"Unknown objective: {objective}")
    if window not in ("in_sample", "out_of_sample"):
        raise ValueError(f"Unknown window: {window}")
    values = validate_values(param, values)
    (start, end) = is_range if window == "in_sample" else oos_range
    field = PARAM_FIELD[param]
    rows = []
    for v in values:
        cfg = replace(base, **{field: v, "start": start, "end": end})
        out = run_replay(frame, sigma, cfg, kind)
        st = out.hedged.stats
        rows.append({"value": v, "hedge_error": st["hedge_error"], "total_pnl": st["total_pnl"],
                     "sharpe": st["sharpe"], "total_costs": st["total_costs"],
                     "n_hedge_trades": st["n_hedge_trades"]})
    return {"window": window, "start": start, "end": end, "param": param,
            "objective": objective, "rows": rows, "best_value": best_value(rows, objective)}
