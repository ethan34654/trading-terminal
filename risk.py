"""How the account is spread over stocks, sectors and cash, and its biggest drop so far.

The account's value and its daily history come from app.py, so these numbers match the rest of the page.
"""
import time
from concurrent.futures import ThreadPoolExecutor

import yfinance as yf

from suggest import RETRY_SECONDS, facts_cache

FUNDS = "Funds"
UNKNOWN = "Unknown sector"    # the same words as in suggest.py

sectors = {}    # symbol -> sector, kept until the app restarts because it hardly ever changes
failed = {}     # symbol -> time, so an outage isn't hammered every 3 minutes


def sector_of(symbol):
    """Yahoo's sector for a stock, or None if Yahoo doesn't answer."""
    if symbol in sectors:
        return sectors[symbol]
    _, facts = facts_cache.get(symbol, (0, {}))    # the stock ideas may have looked it up already
    if facts.get("sector"):
        return facts["sector"]
    if time.time() - failed.get(symbol, 0) < RETRY_SECONDS:
        return None
    try:
        info = yf.Ticker(symbol).info or {}
        kind = info["quoteType"]    # missing when Yahoo doesn't really answer
    except Exception:
        failed[symbol] = time.time()
        return None
    sectors[symbol] = info.get("sector") or (FUNDS if kind in ("ETF", "MUTUALFUND") else UNKNOWN)
    return sectors[symbol]


def spread(holdings, cash, total):
    """Each stock's, each sector's and cash's part of the account, largest first."""
    symbols = [h["symbol"] for h in holdings]
    with ThreadPoolExecutor(4) as pool:
        found = dict(zip(symbols, pool.map(sector_of, symbols)))
    by_sector = {}
    for h in holdings:
        name = found[h["symbol"]] or UNKNOWN
        part = by_sector.setdefault(name, {"name": name, "value": 0, "symbols": []})
        part["value"] += h["value"]
        part["symbols"].append(h["symbol"])

    def largest_first(parts):
        return sorted(({**p, "weight": p["value"] / total} for p in parts), key=lambda p: -p["value"])

    return {
        "total": total, "cash": {"value": cash, "weight": cash / total},
        "stocks": largest_first({"name": h["symbol"], "value": h["value"]} for h in holdings),
        "sectors": largest_first(by_sector.values()),
        "no_sector": [s for s in symbols if found[s] is None],
    }


def biggest_drop(points):
    """The largest fall, in percent, from a high to a later low. points: performance.compare's, oldest first."""
    high = points[0]
    worst = None
    for p in points[1:]:
        if p["account"] >= high["account"]:
            high = p
            continue
        part = 1 - p["account"] / high["account"]
        # Under half a cent is only rounding
        if high["account"] - p["account"] >= 0.005 and (worst is None or part > worst["part"]):
            worst = {"part": part, "amount": high["account"] - p["account"],
                     "from": {"time": high["time"], "value": high["account"]},
                     "to": {"time": p["time"], "value": p["account"]}}
    return {"days": len(points) - 1, "worst": worst, "below_high": 1 - points[-1]["account"] / high["account"]}
