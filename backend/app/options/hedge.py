"""Hedge replay engine (01-architecture §7.4, spec §5.4).

Hold a book over a window of daily closes, delta-hedge it with the rebalance
rule, settle / roll / early-exercise legs, and return equity, daily P&L,
P&L attribution, events and stats for a hedged and an unhedged run.
"""
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd

from backend.app.options.book import OpenLeg, LegSpec, UnderlyingKind, value_book, open_legs, moneyness
from backend.app.options.pricing import intrinsic, price_and_greeks
from backend.app.options.schedule import rebalance_calendar, should_rebalance, hedge_trade

EXERCISE_TOL = 1e-8
LOOKAHEAD_ROWS = 5      # rule T29: deep-ITM legs exercise within a few days of a roll


@dataclass(frozen=True)
class ReplayConfig:
    specs: list[LegSpec]
    mult: float
    capital: float
    q: float
    rate_mode: str
    rate_manual: float
    steps: int
    hedge_mode: Literal["none", "delta"]
    target: str
    trigger: str
    every_n: int
    unit: str
    band_units: float
    hedge_bp: float
    option_pct: float
    at_expiry: Literal["stop", "roll"]
    start: date
    end: date | None   # None: the last date of the data (D95)
    after_exercise: Literal["wait", "same_day"] = "wait"
    s_asof: float | None = None   # the book's as-of spot; abs strikes become moneyness K / s_asof (D93). None: the first close
    calendar: pd.DatetimeIndex | None = None   # every trading day in the data: a holiday expiry settles on the day before even past the window (D93). None: the window


@dataclass
class ReplayRun:
    equity: np.ndarray
    daily_pnl: np.ndarray
    net_delta_before: np.ndarray
    net_delta_after: np.ndarray
    hedge_units: np.ndarray
    rebalanced: np.ndarray
    attribution: dict[str, np.ndarray]
    stats: dict[str, float]
    events: list[dict]
    warnings: list[str]
    first_legs: list[dict] = field(default_factory=list)   # option legs bought on the start day: leg_index, K, expiry, m_pct, vol_ratio
    trades: list[dict] = field(default_factory=list)       # one row per cash movement except interest and dividends (D96)
    trade_check: dict = field(default_factory=dict)        # the rows + interest + dividends + final positions vs the raw final equity
    end_legs: list[OpenLeg] = field(default_factory=list)  # the legs held after the last day, underlying included (D107)
    end_rate: float = 0.0                                  # the risk-free rate on the last day


@dataclass
class ReplayOutput:
    dates: pd.DatetimeIndex
    spot: np.ndarray
    sigma: np.ndarray
    effective_start: date
    hedged: ReplayRun
    unhedged: ReplayRun
    warnings: list[str]
    exercise_compare: dict | None = None


def _window(frame: pd.DataFrame, sigma: pd.Series, start: date, end: date | None):
    """Rows with start ≤ date ≤ end (None: the last date), leading NaN-vol rows dropped."""
    end = end or frame.index[-1].date()
    wf = frame.loc[(frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end))]
    s = sigma.reindex(wf.index)
    valid = ~s.isna()
    keep = wf.index[valid]
    if len(keep) == 0:
        raise ValueError("Replay window has fewer than 2 trading days")
    eff_start = keep[0].date()
    wf = wf.loc[keep]
    warnings = []
    if eff_start > start:
        warnings.append(f"Replay starts {eff_start}: the vol source has no value before that day")
    if len(wf) < 2:
        raise ValueError("Replay window has fewer than 2 trading days")
    return wf, eff_start, warnings


def _roll_detail(leg: dict, Sd: float, s_asof: float) -> str:
    return (f"new strike {leg['K']:.0f} ({moneyness(leg['spec'], s_asof) * 100:.1f}% of {Sd:.2f}), "
            f"expires {leg['expiry']}")


def _ols(active: list[dict]) -> list[OpenLeg]:
    return [OpenLeg(ins["kind"], ins["qty"], ins["K"], pd.Timestamp(ins["expiry"]),
                    ins["american"], ins["spec"]) for ins in active]


def _detect_exercise(active, legs, Sarr, i, range_end, spot, idx, warnings):
    """Best early-exercise/assignment day inside this segment (rule T24).

    Across the auto D25 rule (deep-ITM long/short puts) and each leg's
    user-chosen date. ``legs`` and ``Sarr`` are this segment's per-leg GreeksArr
    prices and its spots over the same rows -- a short probe or the full segment.
    """
    best = None
    involved = []
    is_user = []
    for k, ins in enumerate(active):
        if not ins["american"] or k >= len(legs) or legs[k] is None:
            continue
        if ins.get("user_day") is not None:
            continue  # user-controlled leg: auto D25 rule off for that leg
        price = np.asarray(legs[k].price)
        K = ins["K"]
        right = "C" if ins["kind"] == "call" else "P"
        # No early exercise on calls: a long call on a non-dividend
        # underlying is never exercised early; short calls are only
        # assigned at expiry, not intrabar. Long/short puts may exercise
        # when deep-in-the-money (price ~= intrinsic).
        if right == "C":
            continue
        intr = np.maximum(K - Sarr, 0.0) if right == "P" else np.maximum(Sarr - K, 0.0)
        m = (intr > 1e-12) & (price <= intr + EXERCISE_TOL * np.maximum(Sarr, 1e-12))
        rels = np.nonzero(m)[0]
        rels = rels[rels >= 1]
        if len(rels):
            d = int(rels[0])
            if best is None or d < best:
                best, involved, is_user = d, [k], [False]
            elif d == best:
                involved.append(k)
                is_user.append(False)
    for k, ins in enumerate(active):
        ud = ins.get("user_day")
        if ud is None or ud <= i or ud >= range_end:
            continue
        Sd = spot[ud]
        K = ins["K"]
        right = "C" if ins["kind"] == "call" else "P"
        intr = float(max((K - Sd) if right == "P" else (Sd - K), 0.0))
        if intr <= 1e-12:
            msg = f"Leg {k + 1}: not exercised on {idx[ud].date()}: option is out of the money"
            if msg not in warnings:
                warnings.append(msg)
            continue
        rel = ud - i
        if best is None or rel < best:
            best, involved, is_user = rel, [k], [True]
        elif rel == best:
            involved.append(k)
            is_user.append(True)
    return best, involved, is_user


def _build_segments(init_ols, idx, spot, sig, r, cfg, kind):
    """Walk the leg lifecycle; price each open-leg segment for all its days once.

    Returns (segments, events, warnings, active): `active` is the legs still held after the last day. Each segment: dict with value/delta/gamma/theta/vega
    arrays over [open, close), underly_qty, and the per-leg GreeksArr in 'legs'.
    Events carry 'intrinsic', 'premium', 'fee' cash deltas plus the test-facing keys.
    """
    n = len(idx)
    active = [{"kind": ol.kind, "qty": ol.qty, "K": ol.K, "expiry": ol.expiry,
               "american": ol.american, "spec": ol.spec, "open_day": 0,
               "user_day": None, "leg_index": k} for k, ol in enumerate(init_ols)]
    segments: list[dict] = []
    events: list[dict] = []
    warnings: list[str] = []

    # Validate user-chosen exercise dates and resolve each leg's exercise day
    # (rule T24 1 & 4): a European leg with a date is rejected; otherwise the
    # day is the first trading day with date >= user_date, strictly after the
    # leg's open day and on/before its expiry, else the date is ignored.
    for k, ol in enumerate(init_ols):
        ud = ol.spec.exercise_on
        if ud is None:
            continue
        if not ol.american:
            raise ValueError(f"Leg {k+1} is European; only American legs can be exercised early")
        j = idx.searchsorted(pd.Timestamp(ud), side="left")
        if j >= n or j <= 0 or idx[j].date() > ol.expiry:
            warnings.append(
                f"Leg {k+1}: exercise date {ud} is outside the leg's life in the replay window; ignored")
            continue
        active[k]["user_day"] = j

    i = 0
    # Legs exercised early in roll mode while waiting (rule T34 D51). Not priced,
    # no Greeks; rolled at their original expiry when the loop reaches it.
    pending: list[dict] = []

    def _roll_pending(day: int) -> tuple[list[dict], list[dict]]:
        """For each pending leg whose original expiry is on/before ``idx[day]``
        emit an expiry (intrinsic 0, detail "already exercised") and a roll (new
        strike, premium, fee) and open the replacement leg. Return (still-pending
        legs, newly-opened active legs)."""
        keep: list[dict] = []
        opened: list[dict] = []
        Sd = spot[day]
        for p in pending:
            if p["original_expiry"] is not None and idx[day] >= pd.Timestamp(p["original_expiry"]):
                leg, premium, fee = _open_replacement(p["spec"], day, Sd)
                leg["leg_index"] = p["leg_index"]
                events.append({"date": idx[day].date(), "type": "expiry", "leg_index": p["leg_index"],
                               "_day": day, "detail": "already exercised", "intrinsic": 0.0})
                events.append({"date": idx[day].date(), "type": "roll", "leg_index": p["leg_index"],
                               "_day": day, "detail": _roll_detail(leg, Sd, cfg.s_asof),
                               "premium": premium, "fee": fee, "_buy_leg": leg})
                opened.append(leg)
            else:
                keep.append(p)
        return keep, opened

    def _open_replacement(spec: LegSpec, day: int, Sd: float):
        """Open a replacement leg at ``day`` and return (leg dict, premium, fee).

        One path for the same-day rebuy, the expiry roll and the pending roll;
        the caller adds its book position as ``leg_index`` so a reopened leg
        keeps the number of the leg it replaces.
        """
        n_ol = open_legs([spec], idx[day].date(), Sd, kind, s_asof=cfg.s_asof, trading_days=cfg.calendar)[0]
        nprice = float(value_book([n_ol], Sd, sig[day], r[day], cfg.q, idx[day].date(),
                                  mult=cfg.mult, steps=cfg.steps).legs[0].price[0])
        leg = {"kind": n_ol.kind, "qty": n_ol.qty, "K": n_ol.K, "expiry": n_ol.expiry,
               "american": n_ol.american, "spec": n_ol.spec, "open_day": day, "user_day": None}
        return leg, n_ol.qty * cfg.mult * nprice, abs(n_ol.qty) * cfg.mult * nprice * cfg.option_pct / 100.0

    def _expire_due(day: int) -> list[dict]:
        """Settle every active leg expired on/before ``idx[day]`` at intrinsic and, in
        roll mode, replace it (same book position). Return the new active list."""
        Sd = spot[day]
        remaining: list[dict] = []
        for ins in active:
            if ins["expiry"] is None or idx[day] < pd.Timestamp(ins["expiry"]):
                remaining.append(ins)
                continue
            K = ins["K"]
            right = "C" if ins["kind"] == "call" else "P"
            intr = float(max((K - Sd) if right == "P" else (Sd - K), 0.0))
            events.append({"date": idx[day].date(), "type": "expiry", "leg_index": ins["leg_index"],
                           "_day": day, "detail": f"settled at intrinsic {intr:.2f}",
                           "intrinsic": ins["qty"] * cfg.mult * intr, "_settle_leg": ins})
            if cfg.at_expiry == "roll":
                leg, premium, fee = _open_replacement(ins["spec"], day, Sd)
                leg["leg_index"] = ins["leg_index"]
                remaining.append(leg)
                events.append({"date": idx[day].date(), "type": "roll", "leg_index": ins["leg_index"],
                               "_day": day, "detail": _roll_detail(leg, Sd, cfg.s_asof),
                               "premium": premium, "fee": fee, "_buy_leg": leg})
        return remaining

    while i < n:
        # An early exercise can land on another leg's expiry day, which the
        # next_day search (strictly after i) would skip: settle it now (T35 D52).
        active = _expire_due(i)

        # Next deterministic expiry day among active option legs and pending legs.
        next_day = None
        for ins in active:
            if ins["expiry"] is None:
                continue
            j = idx.searchsorted(pd.Timestamp(ins["expiry"]), side="left")
            if j >= n:
                continue  # expiry after window: leg stays open at window end
            if j > i and (next_day is None or j < next_day):
                next_day = j
        for p in pending:
            if p["original_expiry"] is None:
                continue
            j = idx.searchsorted(pd.Timestamp(p["original_expiry"]), side="left")
            if j >= n:
                continue  # pending expiry after window: leg stays pending
            if j > i and (next_day is None or j < next_day):
                next_day = j
        range_end = n if next_day is None else next_day

        if active:
            seg_ols = _ols(active)
            underly_qty = sum(o.qty for o in seg_ols if o.kind == "underlying")
            # Rule 4 (T29): deep-ITM legs exercise within a few days of each roll, so
            # price a short probe window first. If the probe finds an early exercise,
            # those rows already hold the answer; only price the leg's full life when
            # no exercise is found in the probe (results are byte-identical).
            span = spot[i:i + LOOKAHEAD_ROWS]
            prober = value_book(seg_ols, span, sig[i:i + LOOKAHEAD_ROWS], r[i:i + LOOKAHEAD_ROWS],
                                cfg.q, idx[i:i + LOOKAHEAD_ROWS], mult=cfg.mult, steps=cfg.steps)
            best, involved, is_user = _detect_exercise(active, prober.legs, span, i, range_end,
                                                        spot, idx, warnings)
            # Only trust the probe when the exercise actually lands inside the probe
            # window (best < LOOKAHEAD_ROWS); a user-date past the window has no price
            # in the probe, so fall through to a full-life valuation instead.
            probe_ok = best is not None and best < LOOKAHEAD_ROWS
            if not probe_ok:
                # No exercise in the probe window: price the leg's full life and
                # re-detect in case it exercises past the window (byte-identical
                # results, just no short-cut here).
                res = value_book(seg_ols, spot[i:range_end], sig[i:range_end], r[i:range_end],
                                 cfg.q, idx[i:range_end], mult=cfg.mult, steps=cfg.steps)
                best, involved, is_user = _detect_exercise(active, res.legs, spot[i:range_end], i,
                                                           range_end, spot, idx, warnings)
            else:
                res = prober
            seg = {
                "value": res.value.copy(), "delta": res.net["delta_units"].copy(),
                "gamma": res.net["gamma"].copy(), "theta": res.net["theta"].copy(),
                "vega": res.net["vega"].copy(), "underly_qty": underly_qty,
                "legs": res.legs, "open": i, "close": range_end,
            }
            # Early exercise handling below truncates seg to best and rolls the leg.
            if best is not None:
                e_day = i + best
                seg["close"] = e_day
                for key in ("value", "delta", "gamma", "theta", "vega"):
                    seg[key] = seg[key][:best]
                segments.append(seg)
                new_active = []
                pending_new: list[dict] = []
                for kk, ins in enumerate(active):
                    if not (ins["american"] and kk in involved):
                        # Not exercised here: stay active unchanged, same book
                        # position (rule T35 D52).
                        new_active.append(ins)
                        continue
                    Sd = spot[e_day]
                    K = ins["K"]
                    right = "C" if ins["kind"] == "call" else "P"
                    intr = float(max((K - Sd) if right == "P" else (Sd - K), 0.0))
                    ev = ({"date": idx[e_day].date(), "type": "user_exercise",
                           "leg_index": ins["leg_index"], "_day": e_day,
                           "detail": f"exercised by user at intrinsic {intr:.2f}"}
                          if is_user[involved.index(kk)]
                          else {"date": idx[e_day].date(), "type": "early_exercise",
                                "leg_index": ins["leg_index"], "_day": e_day,
                                "detail": f"settled at intrinsic {intr:.2f}"})
                    ev["intrinsic"] = ins["qty"] * cfg.mult * intr
                    ev["_settle_leg"] = ins
                    # Roll mode only: same_day reopens the leg at once (intrinsic
                    # + premium + fee); wait drops it, records it pending, and
                    # rolls it at the original expiry (rule T34 D51). Stop mode
                    # drops the leg with only its intrinsic cash (ignored policy).
                    if cfg.at_expiry == "roll":
                        if cfg.after_exercise == "same_day":
                            leg, premium, fee = _open_replacement(ins["spec"], e_day, Sd)
                            leg["leg_index"] = ins["leg_index"]  # keeps book number
                            ev["premium"] = premium
                            ev["fee"] = fee
                            ev["_buy_leg"] = leg
                            new_active.append(leg)
                        else:
                            pending_new.append({"kind": ins["kind"], "spec": ins["spec"],
                                                "original_expiry": ins["expiry"],
                                                "leg_index": ins["leg_index"]})
                    events.append(ev)
                active = new_active
                pending.extend(pending_new)
                i = e_day
                continue

            seg["close"] = range_end
            segments.append(seg)
            if next_day is not None:
                active = _expire_due(range_end)
                # Roll pending legs whose original expiry fell on/before this day.
                pend_keep, pend_open = _roll_pending(range_end)
                pending = pend_keep
                active = active + pend_open
                i = range_end
                continue
            else:
                # No active legs: only pending legs may keep the loop alive.
                if not pending:
                    break
                i = range_end
                continue
        else:
            # No active legs: a pending leg's original expiry may still fall
            # in-window, so roll it there (rule T34 D51) before the loop ends.
            if next_day is not None:
                pend_keep, pend_open = _roll_pending(range_end)
                pending = pend_keep
                active = pend_open
            i = range_end
            continue

    return segments, events, warnings, active


def hedge_label(before: float, after: float) -> str:
    """What an underlying trade does to the short or long, from the shares held before and after it (D114); |x| <= 1e-9 is 0."""
    b = 0.0 if abs(before) <= 1e-9 else before
    a = 0.0 if abs(after) <= 1e-9 else after
    if b == 0:
        return "Sell short" if a < 0 else "Buy"
    if b < 0:
        return "Short more" if a < b else "Cover and go long" if a > 0 else "Buy to cover"
    return "Buy more" if a > b else "Sell and go short" if a < 0 else "Sell"


def _trade(day, idx, spot, action, leg_index, kind, strike, expiry, qty, price, vol, delta, cash, fee, shares, net) -> dict:
    """One trade-record row (D96): the numbers the engine moved cash with."""
    return {"date": idx[day].date(), "action": action, "leg_index": leg_index, "kind": kind, "strike": strike,
            "expiry": expiry, "qty": float(qty), "spot": float(spot[day]), "price": float(price), "vol": vol,
            "delta": delta, "cash": float(cash), "fee": float(fee), "shares_after": float(shares),
            "net_delta_after": float(net), "label": None, "cum_pnl": None}


def run_one(frame: pd.DataFrame, sigma: pd.Series, cfg: ReplayConfig, kind: UnderlyingKind,
            record_trades: bool = False) -> ReplayRun:
    """One run with cfg.hedge_mode as given; record_trades adds the trade rows (D96, the option deltas cost a pricing each)."""
    idx = frame.index
    n = len(idx)
    spot = frame.close.to_numpy(float)
    r = frame.rate.to_numpy(float) if cfg.rate_mode != "manual" else np.full(n, cfg.rate_manual)
    sig = sigma.loc[idx].to_numpy(float)
    cal = np.asarray(rebalance_calendar(idx, cfg.every_n, cfg.unit), dtype=bool)

    equity = np.zeros(n)
    daily_pnl = np.zeros(n)
    net_before = np.zeros(n)
    net_after = np.zeros(n)
    hedge_u = np.zeros(n)
    rebal = np.zeros(n, dtype=bool)
    dh = np.zeros(n)
    carry_arr = np.zeros(n)
    cost_arr = np.zeros(n)

    d0 = idx[0].date()
    S0 = spot[0]
    if cfg.s_asof is None:
        cfg = replace(cfg, s_asof=S0)
    if cfg.calendar is None:
        cfg = replace(cfg, calendar=idx)

    # Day 0: open legs at model value; cash -= premiums paid + fees.
    init_ols = open_legs(cfg.specs, d0, S0, kind, s_asof=cfg.s_asof, trading_days=cfg.calendar)
    cash = cfg.capital
    cost0 = 0.0
    if init_ols:
        v0 = value_book(init_ols, S0, sig[0], r[0], cfg.q, d0, mult=cfg.mult, steps=cfg.steps)
    else:
        v0 = None
    day0_rows: list[dict] = []      # (D96) built from the same terms the cash moves with; shares/net filled below
    for k, ol in enumerate(init_ols):
        if ol.kind == "underlying":
            cash -= ol.qty * S0
            fee0 = abs(ol.qty) * S0 * cfg.hedge_bp / 1e4
            day0_rows.append(_trade(0, idx, spot, "Buy underlying" if ol.qty > 0 else "Sell underlying", None,
                                    "underlying", None, None, ol.qty, S0, None, None, -ol.qty * S0, fee0, 0.0, 0.0))
        else:
            price = float(v0.legs[k].price[0])
            cash -= ol.qty * cfg.mult * price
            fee0 = abs(ol.qty) * cfg.mult * price * cfg.option_pct / 100.0
            day0_rows.append(_trade(0, idx, spot, "Buy option" if ol.qty > 0 else "Sell option", k, ol.kind, ol.K,
                                    ol.expiry, ol.qty, price, float(sig[0]) * ol.spec.vol_ratio, float(v0.legs[k].delta[0]),
                                    -ol.qty * cfg.mult * price, fee0, 0.0, 0.0))
        cost0 += fee0
    cash -= cost0

    segments, events, run_warnings, end_active = _build_segments(init_ols, idx, spot, sig, r, cfg, kind)
    events_by_day: dict[int, list[dict]] = {}
    for ev in events:
        events_by_day.setdefault(ev["_day"], []).append(ev)
    if cfg.unit == "rolls":      # every `every_n`-th date with a roll event (D90); the schedule has day 0 only
        roll_days = sorted(d for d, evs in events_by_day.items() if any(e["type"] == "roll" for e in evs))
        cal[roll_days[cfg.every_n - 1::cfg.every_n]] = True

    book_value = np.zeros(n)
    ndelta = np.zeros(n)
    ngamma = np.zeros(n)
    ntheta = np.zeros(n)
    nvega = np.zeros(n)
    underly = np.zeros(n)
    for seg in segments:
        s = slice(seg["open"], seg["close"])
        book_value[s] = seg["value"]
        ndelta[s] = seg["delta"]
        ngamma[s] = seg["gamma"]
        ntheta[s] = seg["theta"]
        nvega[s] = seg["vega"]
        underly[s] = seg["underly_qty"]

    h = 0.0
    net0 = ndelta[0]
    net_before[0] = net0
    hfee0 = 0.0
    if cfg.hedge_mode == "delta" and should_rebalance(0, cal[0], net0, cfg.trigger, cfg.band_units):
        trade = hedge_trade(net0, cfg.target, cfg.band_units)
        h += trade
        cash -= trade * S0
        hfee0 = abs(trade) * S0 * cfg.hedge_bp / 1e4
        cash -= hfee0
        rebal[0] = True
        dh[0] = trade
    net_after[0] = net0 + dh[0]
    hedge_u[0] = h
    for row in day0_rows:
        row["shares_after"] = float(underly[0])
        row["net_delta_after"] = float(net0)
    trades = day0_rows
    if dh[0]:
        trades.append(_trade(0, idx, spot, "Buy underlying" if dh[0] > 0 else "Sell underlying", None, "underlying",
                             None, None, dh[0], S0, None, None, -dh[0] * S0, hfee0, underly[0] + h, net_after[0]))
    interest_sum = dividends_sum = 0.0
    delta_jobs: list[tuple[dict, dict, int]] = []   # option rows after day 0: delta priced in one batch below
    equity[0] = cash + book_value[0] + h * S0
    cost_arr[0] = -(cost0 + hfee0)

    for i in range(1, n):
        g = (idx[i] - idx[i - 1]).days
        interest = cash * (np.exp(r[i - 1] * g / 365.0) - 1.0)
        dividends = (underly[i - 1] + h) * spot[i - 1] * cfg.q * g / 365.0
        cash += interest + dividends
        interest_sum += interest
        dividends_sum += dividends

        day_fee = 0.0
        evs = events_by_day.get(i, ())
        for ev in evs:
            cash += ev.get("intrinsic", 0.0) - ev.get("premium", 0.0) - ev.get("fee", 0.0)
            day_fee += ev.get("fee", 0.0)

        net_b = ndelta[i] + h
        net_before[i] = net_b
        # Trade rows of the day (D96): settles, then buys, from the same events that moved the cash.
        for ev, role in ([(e, "_settle_leg") for e in evs if "_settle_leg" in e]
                         + [(e, "_buy_leg") for e in evs if "_buy_leg" in e]) if record_trades else ():
            lg = ev[role]
            if role == "_settle_leg":
                cash_row, fee_row = ev["intrinsic"], 0.0
                action = "Settle option" if ev["type"] == "expiry" else "Exercise option"
            else:
                cash_row, fee_row = -ev["premium"], ev["fee"]
                action = "Buy option" if lg["qty"] > 0 else "Sell option"
            unit = abs(cash_row) / (abs(lg["qty"]) * cfg.mult) if lg["qty"] else 0.0
            trades.append(_trade(i, idx, spot, action, lg["leg_index"], lg["kind"], lg["K"], lg["expiry"],
                                 lg["qty"], unit, float(sig[i]) * lg["spec"].vol_ratio, None, cash_row, fee_row, underly[i] + h, net_b))
            delta_jobs.append((trades[-1], lg, i))
        hfee = 0.0
        if cfg.hedge_mode == "delta" and should_rebalance(i, cal[i], net_b, cfg.trigger, cfg.band_units):
            trade = hedge_trade(net_b, cfg.target, cfg.band_units)
            h += trade
            cash -= trade * spot[i]
            hfee = abs(trade) * spot[i] * cfg.hedge_bp / 1e4
            cash -= hfee
            rebal[i] = True
            dh[i] = trade
            trades.append(_trade(i, idx, spot, "Buy underlying" if trade > 0 else "Sell underlying", None,
                                 "underlying", None, None, trade, spot[i], None, None, -trade * spot[i], hfee,
                                 underly[i] + h, net_b + trade))
        net_after[i] = net_b + dh[i]
        hedge_u[i] = h
        equity[i] = cash + book_value[i] + h * spot[i]
        carry_arr[i] = interest + dividends
        cost_arr[i] = -(day_fee + hfee)

    if delta_jobs:
        days = [d for _, _, d in delta_jobs]
        lgs = [lg for _, lg, _ in delta_jobs]
        T = [max((pd.Timestamp(lg["expiry"]) - idx[d]).days / 365.0, 0.0) for lg, d in zip(lgs, days)]
        g = price_and_greeks(spot[days], np.array([lg["K"] for lg in lgs]), np.array(T), r[days], sig[days] * np.array([lg["spec"].vol_ratio for lg in lgs]),
                             np.full(len(days), cfg.q), np.array(["C" if lg["kind"] == "call" else "P" for lg in lgs]),
                             np.array([lg["american"] for lg in lgs]), steps=cfg.steps)
        for (row, _, _), dl in zip(delta_jobs, g.delta):
            row["delta"] = float(dl)

    # Reconcile (D96): every cash movement but interest and dividends is a row; raw equity is before the cash benchmark.
    cash_sum = sum(t["cash"] for t in trades)
    fees_sum = sum(t["fee"] for t in trades)
    final_positions = float(book_value[-1] + h * spot[-1])
    final_equity = cfg.capital + cash_sum - fees_sum + interest_sum + dividends_sum + final_positions
    trade_check = {"cash_sum": float(cash_sum), "fees_sum": float(fees_sum), "interest_sum": float(interest_sum),
                   "dividends_sum": float(dividends_sum), "final_positions_value": final_positions,
                   "capital": float(cfg.capital), "final_equity": float(final_equity), "engine_equity": float(equity[-1]),
                   "difference": float(final_equity - equity[-1])}

    # P&L over cash (D95): subtract the T-bill benchmark B the capital would earn untouched; X starts at capital.
    gaps = np.diff(idx.values).astype("timedelta64[D]").astype(float)
    bench = cfg.capital * np.exp(np.concatenate([[0.0], np.cumsum(r[:-1] * gaps / 365.0)]))
    equity = equity - bench + cfg.capital
    day_of = {d.date(): k for k, d in enumerate(idx)}
    for t in trades:         # (D114) the label of an underlying row, from the shares held before and after it
        if t["kind"] == "underlying":
            t["label"] = hedge_label(t["shares_after"] - t["qty"], t["shares_after"])
    for t in trades:         # (D97) cumulative P&L on settle/exercise rows: the same X as the stats, after that day's trades
        if t["action"] in ("Settle option", "Exercise option"):
            t["cum_pnl"] = float(equity[day_of[t["date"]]] - cfg.capital)
    daily_pnl[0] = equity[0] - cfg.capital
    daily_pnl[1:] = np.diff(equity)
    carry_arr[1:] -= np.diff(bench)

    dS = spot[1:] - spot[:-1]
    dsig = sig[1:] - sig[:-1]
    gg = (idx[1:] - idx[:-1]).days
    delta_attr = np.concatenate([[0.0], ndelta[:-1] * dS])
    gamma_attr = np.concatenate([[0.0], 0.5 * ngamma[:-1] * dS ** 2])
    theta_attr = np.concatenate([[0.0], ntheta[:-1] * gg])
    vega_attr = np.concatenate([[0.0], nvega[:-1] * dsig])
    hedge_attr = np.concatenate([[0.0], hedge_u[:-1] * dS])
    resid = daily_pnl - (delta_attr + gamma_attr + theta_attr + vega_attr
                         + hedge_attr + carry_arr + cost_arr)
    attribution = {
        "delta": delta_attr, "gamma": gamma_attr, "theta": theta_attr, "vega": vega_attr,
        "hedge": hedge_attr, "carry": carry_arr, "costs": cost_arr, "residual": resid,
    }

    p = daily_pnl[1:]
    pnl_std = np.std(p, ddof=1)
    eq = np.concatenate([[cfg.capital], equity])
    peak = np.maximum.accumulate(eq)
    n_rolls = sum(1 for e in events if e["type"] == "roll")
    n_early = sum(1 for e in events if e["type"] == "early_exercise")
    stats = {
        "total_pnl": float(equity[-1] - cfg.capital),
        "pnl_std_ann": float(pnl_std * np.sqrt(252.0)),
        "hedge_error": float(pnl_std),
        "sharpe": float(p.mean() / pnl_std * np.sqrt(252.0)) if pnl_std != 0 else 0.0,
        "max_drawdown_usd": float(np.max(peak - eq)),
        "max_drawdown_pct": float(np.max((peak - eq) / peak) * 100.0),
        "n_hedge_trades": int(np.sum(np.abs(dh) > 1e-12)),
        "total_costs": float(-cost_arr.sum()),
        "turnover": float(np.sum(np.abs(dh) * spot)),
        "n_rolls": int(n_rolls),
        "n_early_exercises": int(n_early),
    }

    return ReplayRun(equity=equity, daily_pnl=daily_pnl, net_delta_before=net_before,
                     net_delta_after=net_after, hedge_units=hedge_u, rebalanced=rebal,
                     attribution=attribution, stats=stats, events=events, warnings=run_warnings,
                     trades=trades, trade_check=trade_check, end_legs=_ols(end_active), end_rate=float(r[-1]),
                     first_legs=[{"leg_index": k, "K": ol.K, "expiry": ol.expiry, "m_pct": moneyness(ol.spec, cfg.s_asof) * 100,
                                  "vol_ratio": ol.spec.vol_ratio}
                                 for k, ol in enumerate(init_ols) if ol.kind != "underlying"])


def run_replay(frame: pd.DataFrame, sigma: pd.Series, cfg: ReplayConfig, kind: UnderlyingKind) -> ReplayOutput:
    """Replay the book hedged and unhedged over the window; arrays length n = window days."""
    wf, eff_start, warnings = _window(frame, sigma, cfg.start, cfg.end)
    spot = wf.close.to_numpy(float)
    sigma_arr = sigma.loc[wf.index].to_numpy(float)
    cfg = replace(cfg, calendar=frame.index)
    hedged = run_one(wf, sigma, cfg, kind, record_trades=True)
    unhedged = run_one(wf, sigma, replace(cfg, hedge_mode="none"), kind)
    # Window warnings first, then the hedged run's warnings; each text once, order kept.
    merged = list(warnings) + list(hedged.warnings)
    deduped: list[str] = []
    for w in merged:
        if w not in deduped:
            deduped.append(w)
    # Compare user-date P&L vs the model's own exercise rule (rule T24 5).
    exercise_compare: dict | None = None
    if any(s.exercise_on is not None for s in cfg.specs):
        model_run = run_one(wf, sigma,
                            replace(cfg, hedge_mode="none",
                                    specs=[replace(s, exercise_on=None) for s in cfg.specs]), kind)
        user_pnl = float(unhedged.stats["total_pnl"])
        model_pnl = float(model_run.stats["total_pnl"])
        exercise_compare = {"total_pnl_user": user_pnl, "total_pnl_model": model_pnl,
                            "difference": user_pnl - model_pnl}
    return ReplayOutput(dates=wf.index, spot=spot, sigma=sigma_arr,
                        effective_start=eff_start, hedged=hedged, unhedged=unhedged,
                        warnings=deduped, exercise_compare=exercise_compare)


def monthly_pnl(dates: list[date], equity_hedged, equity_unhedged, roll_dates: list[date]) -> dict:
    """P&L per option cycle, summed by the month the cycle ended, per calendar year (D94 / 02-pages §12.3).

    Boundaries are the first date and each distinct roll date; the open cycle after the last roll is
    left out. No complete cycle gives empty lists and an empty dict.
    """
    empty = {"cycle_end": [], "pnl_hedged": [], "pnl_unhedged": [], "years": [], "by_year": {}}
    pos = {d: i for i, d in enumerate(dates)}
    ends = sorted({d for d in roll_dates if d in pos and pos[d] > 0})
    if not ends:
        return empty
    starts = [dates[0]] + ends[:-1]
    eq_h, eq_u = np.asarray(equity_hedged, dtype=float), np.asarray(equity_unhedged, dtype=float)
    pnl_h = [float(eq_h[pos[e]] - eq_h[pos[s]]) for s, e in zip(starts, ends)]
    pnl_u = [float(eq_u[pos[e]] - eq_u[pos[s]]) for s, e in zip(starts, ends)]
    if not np.isfinite(pnl_h + pnl_u).all():
        return empty
    years = sorted({e.year for e in ends})
    by_year: dict[str, dict[str, list[float | None]]] = {
        str(y): {"pnl_hedged": [None] * 12, "pnl_unhedged": [None] * 12} for y in years}
    for e, h, u in zip(ends, pnl_h, pnl_u):
        row = by_year[str(e.year)]
        for key, v in (("pnl_hedged", h), ("pnl_unhedged", u)):
            row[key][e.month - 1] = (row[key][e.month - 1] or 0.0) + v
    return {"cycle_end": ends, "pnl_hedged": pnl_h, "pnl_unhedged": pnl_u, "years": years, "by_year": by_year}
