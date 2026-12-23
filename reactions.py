"""How one stock moved around its past earnings reports: the days and weeks after beats and misses, and how much jumpier it got.

earnings.py has the results of each report. This adds what they did to the price, next to the S&P 500 over the same days.
"""
from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median, stdev

import numpy as np
import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from earnings import MARKET, fetch_reports, surprise, timing
from performance import MARKET_TIME
from stock import FUNDS, company
from upcoming import remember
from valuation import clean

ROOT = Path(__file__).parent
HORIZONS = (1, 5, 20, 60)    # trading days after the last close before the news
BEFORE, AFTER = 10, 20       # trading days on the chart
VOLATILITY_DAYS = 20
FEW = 3                      # reports a group needs before its average is drawn
MIN_LINK = 8                 # reports needed to compare surprises with moves


def fetch_prices(symbol):
    """Every trading day of 10 years as (date, open, close), adjusted for splits and dividends."""
    data = yf.Ticker(symbol).history(period="10y", auto_adjust=True).dropna(subset=["Open", "Close"])
    if data.empty:
        raise ValueError("no prices")
    return [(d.date(), float(o), float(c)) for d, o, c in zip(data.index, data.Open, data.Close)]


def finished(prices, now):
    today = now.date() if now.hour >= 16 else now.date() - timedelta(days=1)
    return [p for p in prices if p[0] <= today]


def around(days, when):
    """The positions of the last close before the news and of the first close after it, or None if there are no prices for them."""
    at = timing(when)
    base = (bisect_right(days, when.date()) if at == "after" else bisect_left(days, when.date())) - 1
    first = base + (2 if at == "unknown" else 1)    # one of these two days had the news
    if base < 0 or first >= len(days) or (days[first] - when.date()).days > 7:
        return None
    return base, first


def measure(reports, prices, market):
    """One row for each past report with prices, newest first. prices and market: (date, open, close), finished days only."""
    days, opens, closes = ([p[i] for p in prices] for i in range(3))
    index = {d: c for d, _, c in market}
    rows = []
    for when, expected, actual in reports:
        if actual is None or not (place := around(days, when)):
            continue
        base, first = place
        back = lambda i: closes[i] / closes[base] - 1 if 0 <= i < len(closes) else None

        def beyond(i):
            """The stock's change minus the S&P 500's over the same days."""
            move = back(i)
            if move is None or days[i] not in index or days[base] not in index:
                return None
            return move - (index[days[i]] / index[days[base]] - 1)

        returns = np.diff(np.log(closes[max(0, base - VOLATILITY_DAYS):base + 1]))
        after = np.diff(np.log(closes[first:first + VOLATILITY_DAYS + 1]))
        jumpy = lambda x: float(np.std(x, ddof=1) * 252 ** 0.5) if len(x) == VOLATILITY_DAYS else None
        known = timing(when) in ("before", "after")
        rows.append({
            "date": when.date().isoformat(), "timing": timing(when), "expected": expected, "actual": actual, "surprise": surprise(actual, expected),
            "result": None if expected is None else "beat" if actual > expected else "miss" if actual < expected else "met",
            "reaction": back(first), "beyond_reaction": beyond(first),
            "gap": opens[base + 1] / closes[base] - 1 if known else None,    # with news during the day, the open came before it
            "rest": closes[base + 1] / opens[base + 1] - 1 if known else None,
            "moves": {n: back(first + n - 1) for n in HORIZONS}, "beyond": {n: beyond(first + n - 1) for n in HORIZONS},
            "path": [beyond(i) for i in (*range(base - BEFORE, base + 1), *range(first, first + AFTER))],
            "volatility_before": jumpy(returns), "volatility_after": jumpy(after), "days": (base + 1, first),
        })
    return rows


def group(rows):
    """The average result of a set of reports after each number of days."""
    found = {"count": len(rows)}
    for n in HORIZONS:
        moves = [r["moves"][n] for r in rows if r["moves"][n] is not None]
        beyond = [r["beyond"][n] for r in rows if r["beyond"][n] is not None]
        found[n] = {"count": len(moves), "average": mean(moves) if moves else None, "median": median(moves) if moves else None,
                    "up": sum(m > 0 for m in moves), "beyond": mean(beyond) if beyond else None}
    return found


def path(rows):
    """The average path next to the S&P 500, or None if too few reports have all of it."""
    full = [r["path"] for r in rows if None not in r["path"]]
    return {"count": len(full), "line": np.mean(full, axis=0).tolist()} if len(full) >= FEW else None


def volatility(rows, prices):
    """Report days next to ordinary days in the same years."""
    if not rows:
        return None
    closes = [p[2] for p in prices]
    report_days = {i for r in rows for i in range(r["days"][0], r["days"][1] + 1)}
    first = min(r["days"][0] for r in rows)
    ordinary = [abs(closes[i] / closes[i - 1] - 1) for i in range(max(first, 1), len(closes)) if i not in report_days]
    usual, on_report = mean(ordinary) if ordinary else None, mean(abs(r["reaction"]) for r in rows)
    both = [r for r in rows if r["volatility_before"] and r["volatility_after"]]
    return {"on_report": on_report, "usual": usual, "times": on_report / usual if usual else None,
            "biggest_up": max(({"date": r["date"], "move": r["reaction"]} for r in rows if r["reaction"] > 0), key=lambda m: m["move"], default=None),
            "biggest_down": min(({"date": r["date"], "move": r["reaction"]} for r in rows if r["reaction"] < 0), key=lambda m: m["move"], default=None),
            "before": mean(r["volatility_before"] for r in both) if both else None, "after": mean(r["volatility_after"] for r in both) if both else None,
            "compared": len(both)}


def link(rows):
    """The correlation between how big a surprise was and the first move, by rank so that one odd quarter doesn't decide it."""
    pairs = [(r["surprise"], r["reaction"]) for r in rows if r["surprise"] is not None]
    if len(pairs) < MIN_LINK:
        return None
    def ranks(values):
        order = sorted(values)
        return [(bisect_left(order, v) + bisect_right(order, v)) / 2 for v in values]    # equal values share a rank
    a, b = (ranks(x) for x in zip(*pairs))
    return {"count": len(pairs), "value": float(np.corrcoef(a, b)[0, 1])} if stdev(a) and stdev(b) else None


def reactions_router():
    router = APIRouter()

    @router.get("/reactions.js")
    def script():
        return FileResponse(ROOT / "reactions.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/reactions/{symbol}")
    def reactions(symbol: str):
        symbol = clean(symbol)
        info = company(symbol) or {}
        if info.get("quoteType") in FUNDS:
            raise HTTPException(400, f"{symbol} is a fund, and funds don't report earnings")
        now = datetime.now(MARKET_TIME)
        reports, at = remember(("reports", symbol), lambda: fetch_reports(symbol))
        if reports is None:
            raise HTTPException(502, f"Yahoo has no earnings for {symbol} right now. Check the ticker, or try again in 15 minutes.")
        prices, prices_at = remember(("daily prices", symbol), lambda: fetch_prices(symbol))
        if prices is None:
            raise HTTPException(502, f"Yahoo has no prices for {symbol} right now. Try again in 15 minutes.")
        market = remember(("daily prices", MARKET), lambda: fetch_prices(MARKET))[0] or []
        prices = finished(prices, now)
        rows = measure(reports, prices, finished(market, now))
        sets = {"all": rows, "beat": [r for r in rows if r["result"] == "beat"], "miss": [r for r in rows if r["result"] == "miss"]}
        return {"symbol": symbol, "name": info.get("longName") or symbol, "price": prices[-1][2], "price_date": prices[-1][0].isoformat(),
                "checked_at": min(at, prices_at), "horizons": HORIZONS, "before": BEFORE, "after": AFTER, "few": FEW,
                "groups": {name: group(found) for name, found in sets.items()}, "paths": {name: path(sets[name]) for name in ("beat", "miss")},
                "volatility": volatility(rows, prices), "link": link(rows), "market": bool(market),
                "reports": [{k: v for k, v in r.items() if k not in ("path", "days")} for r in rows]}

    return router
