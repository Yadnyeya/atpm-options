#!/usr/bin/env python3
"""Report the app's own numbers to one CSV (task T23).

Call the same service functions the API uses — no HTTP server — on the default
settings for `class USATECH` and the default preset book, then save every number
the report needs as one CSV: replay stats, VaR rows, the limit check, the stress
table and the in/out-of-sample sweeps.

Run from the project root:
    .venv/bin/python scripts/report_results.py
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.options.service import meta, replay, var, sweep  # noqa: E402
from backend.app.options.schemas import (  # noqa: E402
    Book, RunRequest, SweepRequest, RunStats,
)
from src.config import TABLES  # noqa: E402


def _row(section: str, name: str, metric: str, value: float) -> dict:
    """One report row: section, name, metric, value (value always a float)."""
    return {"section": section, "name": name, "metric": metric, "value": float(value)}


def build_rows(settings=None) -> list[dict]:
    """Run every engine on the default settings and return the report rows."""
    settings = settings or meta("class", "USATECH").defaults
    settings.replay.start = settings.replay.start or settings.replay.is_start   # the user picks the start in the app (D100)
    m = meta("class", "USATECH")
    book = Book(legs=m.presets[m.default_preset], as_of=None)
    run = RunRequest(settings=settings, book=book)

    rows: list[dict] = []

    # replay: one row per RunStats field, for the hedged and unhedged runs.
    rep = replay(run)
    for stat_name in RunStats.model_fields:
        rows.append(_row("replay", "hedged", stat_name, rep.stats_hedged.model_dump()[stat_name]))
        rows.append(_row("replay", "unhedged", stat_name, rep.stats_unhedged.model_dump()[stat_name]))

    # var: two rows per VarRowOut (var_usd, es_usd), named per method/book/level.
    out = var(run)
    for r in out.rows:
        name = f"{r.method}_{r.book}_{int(r.level * 100)}"
        rows.append(_row("var", name, "var_usd", r.var_usd))
        rows.append(_row("var", name, "es_usd", r.es_usd))

    # limit: var_pct plus the breach flag as 1.0 / 0.0.
    rows.append(_row("limit", "limit", "var_pct", out.limit.var_pct))
    rows.append(_row("limit", "limit", "breach", float(out.limit.breach)))

    # stress: pnl_unhedged and pnl_hedged per scenario, on the backtest's final position (D107).
    for s in rep.stress:
        rows.append(_row("stress", s.name, "pnl_unhedged", s.pnl_unhedged))
        rows.append(_row("stress", s.name, "pnl_hedged", s.pnl_hedged))

    # sweep in sample over every_n, then the winning value re-run out of sample.
    isweep = sweep(SweepRequest(
        run=run, param="rebalance.every_n", values=[1, 2, 5, 10, 21],
        objective="hedge_error", window="in_sample",
    ))
    for row in isweep.rows:
        for metric in ("hedge_error", "total_costs", "total_pnl"):
            rows.append(_row("sweep_in_sample", f"every_n={row.value}", metric, getattr(row, metric)))
    rows.append(_row("sweep_in_sample", "best_value", "every_n", isweep.best_value))

    oosweep = sweep(SweepRequest(
        run=run, param="rebalance.every_n", values=[isweep.best_value],
        objective="hedge_error", window="out_of_sample",
    ))
    for row in oosweep.rows:
        for metric in ("hedge_error", "total_costs", "total_pnl"):
            rows.append(_row("sweep_out_of_sample", f"every_n={row.value}", metric, getattr(row, metric)))

    return rows


def main(out: Path = TABLES / "app_results.csv") -> Path:
    """Write the report rows to `out` and return its path."""
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = build_rows()
    pd.DataFrame(rows).to_csv(out, index=False)
    print(f"Wrote {len(rows)} rows to {out}")
    return out


if __name__ == "__main__":
    main()
