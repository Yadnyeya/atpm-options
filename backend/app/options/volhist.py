"""Implied, realized and used vol history with the implied-vol rank (02-pages §5.2)."""
import numpy as np
import pandas as pd

from backend.app.options import service as sv, vol
from backend.app.options.schemas import VolHistory, VolRequest

LOOKBACK_ROWS = 504
RANK_DAYS = 252
RANK_MIN = 20


def _out(s: pd.Series) -> list[float | None]:
    """Series as a list with NaN → None."""
    return s.astype(object).where(s.notna(), None).tolist()


def vol_history(req: VolRequest) -> VolHistory:
    """The last 504 days of implied, realized and used σ up to as-of, plus the implied rank."""
    settings = req.settings
    frame, _, used = sv._frame_kind_sigma(settings)
    as_of, _ = sv.resolve_as_of(frame, req.as_of)
    end = frame.index.searchsorted(pd.Timestamp(as_of), side="right")
    cut = slice(max(0, end - LOOKBACK_ROWS), end)
    realized = vol.vol_series(frame, "realized", realized_window=settings.vol.realized_window,
                              ewma_lambda=settings.vol.ewma_lambda, manual=settings.vol.manual, shift_pts=0)
    implied, realized, used = (_out(s.iloc[cut]) for s in (frame.vxn, realized, used))
    implied_now = implied[-1]
    recent = frame.vxn.iloc[:end].dropna().iloc[-RANK_DAYS:].to_numpy()
    rank = (100.0 * np.count_nonzero(recent <= implied_now) / len(recent)
            if implied_now is not None and len(recent) >= RANK_MIN else None)
    return VolHistory(as_of=as_of, dates=frame.index[cut].date.tolist(), implied=implied, realized=realized,
                      used=used, implied_now=implied_now, realized_now=realized[-1], used_now=used[-1],
                      implied_rank_pct=rank, lookback_days=RANK_DAYS)
