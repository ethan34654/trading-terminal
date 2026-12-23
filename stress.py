"""Stress test: what past crashes would have done to today's holdings, and how they'd react to a fall you make up.

A stock that wasn't trading in a crash gets the market's fall times its beta, which is marked as an estimate.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Lock

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import HTTPException

from metrics import YEAR, beta
from performance import MARKET_TIME, SP500
from risk import UNKNOWN, sector_of
from suggest import RETRY_SECONDS

# From the S&P 500's high to its low, by closing prices
CRASHES = [
    ("Dot-com crash", "2000-03-24", "2002-10-09"),
    ("Financial crisis", "2007-10-09", "2009-03-09"),
    ("US credit downgrade", "2011-04-29", "2011-10-03"),
    ("Late 2018 selloff", "2018-09-20", "2018-12-24"),
    ("Covid crash", "2020-02-19", "2020-03-23"),
    ("Rate rises of 2022", "2022-01-03", "2022-10-12"),
    ("Tariff selloff of 2025", "2025-02-19", "2025-04-08"),
]
BETA_DAYS = 2 * YEAR
FEWEST_DAYS = 60            # of prices, for a beta. With fewer, a stock counts as moving like the market
START = "1999-12-01"

kept = {}                   # symbol -> (New York date, closes)
failed = {}                 # symbol -> time
loading = Lock()


def load(symbol):
    """Closes since before the first crash, with dividends counted, or None if Yahoo doesn't answer."""
    today = datetime.now(MARKET_TIME).date()
    if symbol in kept and kept[symbol][0] == today:
        return kept[symbol][1]
    if time.time() - failed.get(symbol, 0) < RETRY_SECONDS:
        return None
    try:
        closes = yf.Ticker(symbol).history(start=START, auto_adjust=True)["Close"].dropna()
        closes.index = closes.index.tz_localize(None).normalize()
        closes = closes[closes.index < pd.Timestamp(today)]
        if closes.empty:
            raise ValueError("no prices")
    except Exception:
        failed[symbol] = time.time()
        return None
    kept[symbol] = (today, closes)
    return closes


def change(closes, start, end):
    """The return from one close to another, or None if the stock wasn't trading all that time."""
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    before = closes[closes.index <= first]
    if before.empty or closes.index[-1] < last or (first - before.index[-1]).days > 7:
        return None
    return float(closes[closes.index <= last].iloc[-1] / before.iloc[-1] - 1)


def beta_of(closes, market):
    """(beta, whether it was measured)"""
    if closes is None:
        return 1.0, False
    both = pd.DataFrame({"stock": closes, "market": market}).dropna().pct_change().dropna().tail(BETA_DAYS)
    if len(both) < FEWEST_DAYS:
        return 1.0, False
    return beta(both.stock, both.market), True


def recovered(market, start, end):
    """The first day after a crash that the market closed at its old high again, or None."""
    after = market[market.index > pd.Timestamp(end)]
    back = after[after >= market[market.index <= pd.Timestamp(start)].iloc[-1]]
    return None if back.empty else back.index[0].strftime("%Y-%m-%d")


def replay(holdings, total, prices, market, betas):
    """Each crash with the change of every holding. The amounts are what today's money would have gained or lost."""
    found = []
    for name, start, end in CRASHES:
        fall = change(market, start, end)
        if fall is None:
            continue
        stocks = []
        for h in holdings:
            real = None if prices[h["symbol"]] is None else change(prices[h["symbol"]], start, end)
            moved = max(betas[h["symbol"]][0] * fall, -1) if real is None else real
            stocks.append({"symbol": h["symbol"], "change": moved, "amount": moved * h["value"], "estimated": real is None})
        lost = sum(s["amount"] for s in stocks)
        found.append({"name": name, "from": start, "to": end, "market": fall, "amount": lost, "account": lost / total if total > 0 else 0,
                      "estimated": sum(h["value"] for h, s in zip(holdings, stocks) if s["estimated"]) / sum(h["value"] for h in holdings),
                      "back": recovered(market, start, end), "stocks": sorted(stocks, key=lambda s: s["amount"])})
    return found


def stress(holdings, total):
    symbols = [h["symbol"] for h in holdings]
    with loading, ThreadPoolExecutor(4) as pool:
        prices = dict(zip([SP500, *symbols], pool.map(load, [SP500, *symbols])))
    market = prices.pop(SP500)
    if market is None:
        raise HTTPException(502, "Yahoo didn't send enough past prices. Try again in 15 minutes.")
    with ThreadPoolExecutor(4) as pool:
        sectors = dict(zip(symbols, pool.map(sector_of, symbols)))
    betas = {s: beta_of(prices[s], market) for s in symbols}
    return {"total": total, "to": market.index[-1].strftime("%Y-%m-%d"), "crashes": replay(holdings, total, prices, market, betas),
            "holdings": [{"symbol": h["symbol"], "value": h["value"], "beta": float(betas[h["symbol"]][0]), "measured": betas[h["symbol"]][1],
                          "sector": sectors[h["symbol"]] or UNKNOWN} for h in holdings]}
