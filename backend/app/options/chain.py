"""Option chain ladder and model quotes for /chain (task T36, D54, D57).

Strike ladder on a nice step, one vectorised pricing call per side. No FastAPI here.
"""
import re
from datetime import date, timedelta
from math import floor, ceil, log10

import httpx
import numpy as np
import pandas as pd

from backend.app.options import market, polygon, pricing, yahoo
from backend.app.options import service as sv
from backend.app.options.book import DEFAULT_STYLE, is_american
from backend.app.options.schemas import ChainExpiry, ChainQuote, ChainRequest, ChainResult, ChainRow, ChainUnderlying


def nice_step(raw: float) -> float:
    """Smallest of {1, 2, 2.5, 5} x 10^k that is at least `raw`."""
    k = floor(log10(raw))
    return min(m * 10.0 ** e for e in (k - 1, k, k + 1) for m in (1, 2, 2.5, 5) if m * 10.0 ** e >= raw)


def ladder(spot: float, width_pct: float, max_strikes: int) -> np.ndarray:
    """Multiples of the nice step inside spot +/- width_pct, at most `max_strikes` of them."""
    w = width_pct / 100
    step = nice_step(2 * w * spot / (max_strikes - 1))
    return step * np.arange(ceil(spot * (1 - w) / step), floor(spot * (1 + w) / step) + 1)


def _quotes(g: pricing.GreeksArr, itm: np.ndarray) -> list[ChainQuote]:
    """One ChainQuote per strike from a Greeks block; `itm` flags the in-the-money strikes."""
    return [ChainQuote(model=float(p), delta=float(d), gamma=float(ga), theta=float(t), vega=float(v), rho=float(r),
                       itm=bool(i))
            for p, d, ga, t, v, r, i in zip(g.price, g.delta, g.gamma, g.theta, g.vega, g.rho, itm)]


def _entry(q: ChainQuote) -> ChainQuote:
    """Fill buy/sell price and source (D89): live ask/bid, else the last or close, else the model."""
    if q.ask and q.ask > 0:
        buy, sell = (q.ask, "ask"), (q.bid or 0.0, "bid")
    elif q.market and q.market > 0:
        buy = sell = (q.market, "last")
    else:
        buy = sell = (q.model, "model")
    return q.model_copy(update=dict(buy_price=buy[0], buy_source=buy[1], sell_price=sell[0], sell_source=sell[1]))


_reloaded: set[tuple[str, date]] = set()   # (symbol, session) whose stale bars were already reloaded (D81, D82)


class _Unavailable(Exception):
    """A Polygon call failed; chain() answers once more with the model prices."""


def _call(fn, *args, **kw):
    """Run a Polygon call; any failure becomes _Unavailable."""
    try:
        return fn(*args, **kw)
    except (RuntimeError, httpx.HTTPError) as e:
        raise _Unavailable(str(e))


def _standard(contracts: list[dict], sym: str) -> list[dict]:
    """Standard contracts only: adjusted tickers (e.g. O:B1QQQ...) are dropped."""
    pat = re.compile(rf"O:{re.escape(sym)}\d{{6}}[CP]\d{{8}}")
    return [c for c in contracts if pat.fullmatch(c.get("details", {}).get("ticker", ""))
            and {"contract_type", "strike_price", "expiration_date"} <= c["details"].keys()]


def _term_structure(strip: list[dict], as_of: date, S: float) -> list[ChainExpiry]:
    """One entry per listed expiry; atm_iv = mean call/put IV at the strip strike nearest spot."""
    by: dict[str, list[dict]] = {}
    for c in strip:
        by.setdefault(c["details"]["expiration_date"], []).append(c)
    out = []
    for exp in sorted(by):
        k = min({c["details"]["strike_price"] for c in by[exp]}, key=lambda k: (abs(k - S), k))
        ivs = [c["implied_volatility"] for c in by[exp]
               if c["details"]["strike_price"] == k and c.get("implied_volatility") is not None]
        e = date.fromisoformat(exp)
        out.append(ChainExpiry(expiry=e, tenor_days=(e - as_of).days, atm_iv=float(np.mean(ivs)) if ivs else None))
    return out


def _refresh_bars(req: ChainRequest, mi: sv.MarketInputs, session: date, keep_stale: bool = False) -> sv.MarketInputs:
    """Bars end before `session`: reload them once per symbol and session and rebuild the inputs (D58, D81, D82);
    a warning stays if still stale.

    A failed reload raises _Unavailable, or with `keep_stale` keeps the old inputs (the Yahoo path keeps its quotes)."""
    new = mi
    key = (market.market_symbol(req.settings.market.source, req.settings.market.ticker), session)
    if key not in _reloaded:
        try:
            _call(polygon.load_or_fetch, key[0], refresh=True)
            _reloaded.add(key)
            market.clear_cache()
            new = sv.market_inputs(req.settings, None, live=False)
        except _Unavailable:
            if not keep_stale:
                raise
    if new.as_of < session:
        new.warnings.append(f"Price bars end {new.as_of.isoformat()}; the chain is from {session.isoformat()}")
    return new


def _strip(req: ChainRequest, mi: sv.MarketInputs, sym: str) -> tuple[list[dict], date, sv.MarketInputs]:
    """Strip contracts, their session date and the inputs; stale bars are refreshed once (D58)."""
    def fetch(m: sv.MarketInputs) -> tuple[list[dict], date | None]:
        strip = _standard(_call(polygon.fetch_chain_strip, sym, m.S, m.as_of,
                                m.as_of + timedelta(days=max(req.tenors) + 15), refresh=req.refresh), sym)
        return strip, max((pd.Timestamp(c["day"]["last_updated"], tz="UTC").tz_convert("America/New_York").date()
                           for c in strip if (c.get("day") or {}).get("last_updated")), default=None)

    strip, session = fetch(mi)
    if session and mi.as_of < session:
        new = _refresh_bars(req, mi, session)
        if new.S != mi.S:
            strip, session = fetch(new)
        mi = new
    if session is None:
        raise _Unavailable(f"no priced contracts for {sym}")
    return strip, session, mi


def _half(req: ChainRequest, S: float) -> float:
    """Half-width of the strike range in dollars: `width_usd` when given, else `width_pct` of spot."""
    return req.width_usd or S * req.width_pct / 100


def _pick_tab(expiries: list[ChainExpiry], expiry: date | None, strict: bool) -> ChainExpiry:
    """The tab for `expiry`, else the one nearest 30 days (tie: the earlier); `strict` makes an unlisted expiry a 400."""
    tab = next((e for e in expiries if e.expiry == expiry), None)
    if tab is None and expiry is not None and strict:
        raise sv.DomainError("Expiry must be one of: " + ", ".join(e.expiry.isoformat() for e in expiries))
    return tab or min(expiries, key=lambda e: abs(e.tenor_days - 30))


IV_STRIKE_WINDOW = 0.05   # a leg's vol ratio only uses a quote within this fraction of spot of the leg's strike (D103)


def contract_iv(ticker: str, kind: str, target: date, strike: float, spot: float, today: date | None = None) -> float | None:
    """Yahoo `iv` of the contract of `kind` ("call" | "put") at the listed expiry (on or after today) nearest `target`
    (tie: the earlier) and the listed strike nearest `strike`, among contracts with an iv, a two-sided quote
    (bid > 0 and ask > 0) and a strike within IV_STRIKE_WINDOW x `spot` of `strike`, from the cached chain; None when
    there is none. Never trips the Yahoo breaker (D98, D103)."""
    today = today or date.today()
    try:
        expiries = [d for d in yahoo.fetch_expiries(ticker, trip=False) if d >= today]
        if not expiries:
            return None
        e = min(expiries, key=lambda d: (abs((d - target).days), d))
        cs = [c for c in yahoo.fetch_chain(ticker, e, trip=False)["contracts"]
              if c["right"] == kind and c["iv"] and c["bid"] and c["ask"]
              and abs(c["strike"] - strike) <= IV_STRIKE_WINDOW * spot]
    except RuntimeError:
        return None
    return min(cs, key=lambda c: (abs(c["strike"] - strike), c["strike"]))["iv"] if cs else None


_SAFETY_CAP = 201
_YAHOO_FIELDS = ("bid", "ask", "change", "change_pct", "volume", "open_interest", "iv", "last_trade", "contract")


def _live(req: ChainRequest, mi: sv.MarketInputs, ticker: str) -> tuple:
    """Yahoo path (D67-D69): spot, tabs, listed strikes, market fields, term structure and the live result fields.

    Every listed strike in range is kept (at most 201 nearest spot, then capped=True); `max_strikes` is ignored.
    Any RuntimeError means the caller falls back to Polygon."""
    dates = yahoo.fetch_expiries(ticker, refresh=req.refresh)

    def listed(as_of: date) -> list[ChainExpiry]:
        out = [ChainExpiry(expiry=e, tenor_days=max((e - as_of).days, 1)) for e in dates if e >= as_of]
        if not out:
            raise RuntimeError(f"Yahoo has no listed options for {ticker} after {as_of.isoformat()}")
        return out

    expiries = listed(mi.as_of)
    tab = _pick_tab(expiries, req.expiry, False)
    data = yahoo.fetch_chain(ticker, tab.expiry, refresh=req.refresh)
    q, contracts = data["quote"], data["contracts"]
    session = pd.Timestamp(q["time"]).tz_convert("America/New_York").date() if q["time"] else None
    if session and mi.as_of < session:
        mi = _refresh_bars(req, mi, session, keep_stale=True)
        expiries = listed(max(mi.as_of, session))
        new_tab = _pick_tab(expiries, req.expiry, False)
        if new_tab.expiry != tab.expiry:
            data = yahoo.fetch_chain(ticker, new_tab.expiry, refresh=req.refresh)
            q, contracts = data["quote"], data["contracts"]
        tab = new_tab
    S, w = q["price"], _half(req, q["price"])
    near = sorted({c["strike"] for c in contracts if abs(c["strike"] - S) <= w}, key=lambda k: (abs(k - S), k))
    if not near:
        raise RuntimeError(f"Yahoo lists no strike within {w:.2f} of {S:.2f}")
    capped = len(near) > _SAFETY_CAP
    strikes = np.array(sorted(near[:_SAFETY_CAP]))
    mkt = {(c["right"], round(c["strike"], 4)): {"market": c["last"], **{f: c[f] for f in _YAHOO_FIELDS}}
           for c in contracts}

    term = []
    if req.with_term:
        n = len(expiries)
        for i in range(n) if n <= 12 else sorted(set(np.linspace(0, n - 1, 12).round().astype(int))):
            e = expiries[i]
            try:
                cs = (data if e is tab else yahoo.fetch_chain(ticker, e.expiry, refresh=req.refresh, trip=False))["contracts"]
            except RuntimeError:
                continue
            k = min({c["strike"] for c in cs}, key=lambda k: (abs(k - S), k), default=None)
            ivs = [c["iv"] for c in cs if c["strike"] == k and c["iv"] is not None]
            term.append(ChainExpiry(expiry=e.expiry, tenor_days=e.tenor_days, atm_iv=float(np.mean(ivs)) if ivs else None))

    extra = dict(provider="yahoo", quote=ChainUnderlying(**q), delayed_minutes=15, fetched_at=data["fetched_at"],
                 refresh_seconds=15 if q["market_state"] == "open" else None, market_session=session)
    return S, expiries, tab, strikes, term, mkt, extra | {"capped": capped}, mi


def _polygon_market(req: ChainRequest, sym: str, tab: ChainExpiry, strikes: np.ndarray) -> dict:
    """Polygon fields by (side, strike) for the chosen expiry."""
    out = {}
    for c in _standard(_call(polygon.fetch_chain_expiry, sym, tab.expiry, float(strikes[0]), float(strikes[-1]),
                             refresh=req.refresh), sym):
        d = c.get("day") or {}
        out[(c["details"]["contract_type"], round(c["details"]["strike_price"], 4))] = {
            "market": d.get("close"), "volume": d.get("volume"), "iv": c.get("implied_volatility"),
            "open_interest": c.get("open_interest")}
    return out


def chain(req: ChainRequest) -> ChainResult:
    """Strike ladder for one expiry with model and, for a Polygon ticker on its latest date, Yahoo or Polygon quotes."""
    try:
        return _build(req)
    except _Unavailable as e:
        return _build(req, f"Market chain unavailable: {e}. Prices come from the model.", True)


def _build(req: ChainRequest, note: str | None = None, yahoo_tried: bool = False) -> ChainResult:
    """The chain; `note` set means model-only with that note; `yahoo_tried` means the Yahoo path already ran."""
    try:
        s = req.settings
        is_class = s.market.source == "class"
        ticker = market.market_symbol(s.market.source, s.market.ticker)
        sym = ticker.removeprefix("I:")
        mi = sv.market_inputs(s, req.as_of, live=False)
        strip, session, live, provider_note = [], None, None, None
        if note is None:
            if mi.as_of < mi.frame.index[-1].date():
                note = "Market prices exist for the latest session only. Prices come from the model."
            else:
                yahoo_tried = True
                try:
                    live = _live(req, mi, ticker)
                    mi = live[-1]
                except RuntimeError as e:
                    provider_note = f"Live quotes unavailable: {e}. Showing end-of-day prices."
                    strip, session, mi = _strip(req, mi, sym)
        as_of, sigma, r, q = mi.as_of, mi.vol, mi.r, s.market.q
        american = is_american(DEFAULT_STYLE, mi.kind)

        if live:
            S, expiries, tab, strikes, term, mkt, extra, _ = live
            if is_class:
                extra["quote"] = extra["quote"].model_copy(update={"name": market.CLASS_NAME})
        else:
            S = mi.S
            term = _term_structure(strip, as_of, S)
            listed = term or [ChainExpiry(expiry=as_of + timedelta(days=t), tenor_days=t) for t in set(req.tenors)]
            tabs = {e.expiry: e for e in (min(listed, key=lambda e: abs(e.tenor_days - t)) for t in req.tenors)}
            expiries = sorted(tabs.values(), key=lambda e: e.expiry)
            tab = _pick_tab(expiries, req.expiry, not yahoo_tried)
            strikes = ladder(S, 100 * req.width_usd / S if req.width_usd else req.width_pct, req.max_strikes)
            mkt = _polygon_market(req, sym, tab, strikes) if term else {}
            extra = dict(provider="polygon" if term else None, provider_note=provider_note if term else None,
                         market_session=session)

        T = tab.tenor_days / 365.0
        calls, puts = (_quotes(pricing.price_and_greeks(S, strikes, T, r, sigma, q, right, american,
                                                        steps=s.pricing.tree_steps), itm)
                       for right, itm in (("C", strikes < S), ("P", strikes > S)))
        atm = int(np.argmin(np.abs(strikes - S)))
        rows = [ChainRow(strike=float(k), moneyness_pct=float(100 * k / S), atm=i == atm,
                         call=_entry(calls[i].model_copy(update=mkt.get(("call", round(float(k), 4)), {}))),
                         put=_entry(puts[i].model_copy(update=mkt.get(("put", round(float(k), 4)), {}))))
                for i, k in enumerate(strikes)]
        w = _half(req, S)
    except (ValueError, RuntimeError) as e:
        raise sv.DomainError(str(e))

    return ChainResult(as_of=as_of, spot=S, sigma=sigma, rate=r, q=q, american=american,
                       source="market" if live or term else "model", note=note, expiries=expiries,
                       term_structure=term, expiry=tab.expiry, tenor_days=tab.tenor_days, rows=rows,
                       warnings=list(mi.warnings), range_usd=w, range_pct=100 * w / S, **extra)
