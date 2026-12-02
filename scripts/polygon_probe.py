#!/usr/bin/env python3
"""Probe Polygon endpoints: check what the daily-bar plan covers.

Run once, by hand, where the key lives:
    .venv/bin/python scripts/polygon_probe.py

Makes exactly five calls (~5/min rate limit), with a 13s gap between each, and
prints one line per call: `<name>  <status>  <n results>  <message[:60]>`.
Never exposes the secret or headers; exits 0 even on 403.
"""
import time
from datetime import date, timedelta

import httpx

from backend.app.options import polygon

CALL_GAP = 13
DAYS_BACK = 10


def _window():
    """ISO start/end date strings for the last DAYS_BACK trading days (inclusive)."""
    end = date.today()
    start = end - timedelta(days=DAYS_BACK)
    return start.isoformat(), end.isoformat()


def _call(name, url, params=None):
    """GET url, return (name, status, n results, message[:60]); report any error."""
    try:
        resp = CLIENT.get(url, params=params or {})
    except Exception as exc:  # network error: report and keep going
        return f"{name}  <error>  0  {str(exc)[:60]}"
    body = {}
    try:
        body = resp.json()
    except ValueError:
        body = {}
    results = body.get("results", []) if isinstance(body, dict) else []
    message = (body.get("error") or body.get("message") or "") if isinstance(body, dict) else ""
    return f"{name}  {resp.status_code}  {len(results)}  {str(message)[:60]}"


def main():
    global CLIENT
    key = polygon.api_key()
    CLIENT = httpx.Client(
        base_url=polygon.BASE_URL,
        headers={"Authorization": f"Bearer {key}"},
        timeout=20,
    )
    start, end = _window()
    calls = [
        "AAPL stock daily",
        "I:NDX index daily",
        "QQQ options contracts",
        "AAPL dividends",
        "I:VXN daily",
    ]
    urls = [
        "/v2/aggs/ticker/AAPL/range/1/day/" + start + "/" + end,
        "/v2/aggs/ticker/I:NDX/range/1/day/" + start + "/" + end,
        "/v3/reference/options/contracts?underlying_ticker=QQQ&limit=1",
        "/stocks/v1/dividends?ticker=AAPL&limit=5",
        "/v2/aggs/ticker/I:VXN/range/1/day/" + start + "/" + end,
    ]
    for name, url in zip(calls, urls):
        print(_call(name, url))
        time.sleep(CALL_GAP)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
