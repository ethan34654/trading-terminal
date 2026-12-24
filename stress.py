"""Stress test: what past crashes would have done to today's holdings, and how they'd react to a fall you make up.

A stock that wasn't trading in a crash gets the market's fall times its beta, which is marked as an estimate.
Everything is counted in the portfolio's currency at the rate of each day, because exchange rates move a lot in a crash.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from fastapi import HTTPException

import currencies
import economy as statistics
import portfolios
from metrics import YEAR, beta
from performance import SP500
from risk import UNKNOWN, sector_of
from yahoo import RETRY_SECONDS, finished_closes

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
KEEP_SECONDS = 86400
# The Federal Reserve's exchange rates, because Yahoo's begin after the dot-com crash. True: US dollars for one unit, not the other way round
FED_RATES = {"CAD": ("DEXCAUS", False), "EUR": ("DEXUSEU", True), "GBP": ("DEXUSUK", True), "AUD": ("DEXUSAL", True), "CHF": ("DEXSZUS", False),
             "JPY": ("DEXJPUS", False), "HKD": ("DEXHKUS", False), "INR": ("DEXINUS", False), "SGD": ("DEXSIUS", False)}

log = logging.getLogger("uvicorn.error")
kept, failed = {}, {}       # currency -> (time, its rates), and the time of the last failure


def load(symbol):
    """Closes since before the first crash, with dividends counted, or None if Yahoo doesn't answer."""
    return finished_closes(symbol, START)


def fed_rates(currency):
    """What one US dollar cost on each day since START, or None if FRED doesn't have it."""
    when, found = kept.get(currency, (0, None))
    now = time.time()
    if currency not in FED_RATES or now - when < KEEP_SECONDS or now - failed.get(currency, 0) < RETRY_SECONDS:
        return found
    name, turned = FED_RATES[currency]
    try:
        rows = statistics.read_fred(statistics.ask(statistics.FRED_URL.format(id=name, start=START)).text)[name]
        found = pd.Series([1 / v if turned else v for _, v in rows], pd.DatetimeIndex([d for d, _ in rows]))
        if found.empty:
            raise ValueError("an empty answer")
        kept[currency] = now, found
    except Exception as e:
        log.warning("Stress test: no exchange rates for %s from FRED: %s", currency, e)
        failed[currency] = now
    return found


def dollar_rates(currency):
    """What one US dollar cost on each day. The Fed's rates come a week late, so Yahoo's follow them."""
    fed = fed_rates(currency)
    days, rates = currencies.per_dollar(currency, START)
    newest = pd.Series(rates, pd.DatetimeIndex(days))
    return newest if fed is None else pd.concat([fed, newest[newest.index > fed.index[-1]]])


def in_currency(symbol, closes, target):
    """A stock's closes in the portfolio's currency. Days before the first exchange rate are left out, so that no crash gets a made-up one."""
    source = currencies.currency_of(symbol)
    if closes is None or source == target:
        return closes

    def on(currency):
        if currency == "USD":
            return 1.0
        rates = dollar_rates(currency)
        return rates.reindex(rates.index.union(closes.index)).ffill().reindex(closes.index)

    return (closes * on(target) / on(source)).dropna()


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


def replay(holdings, total, prices, market, betas, index=None):
    """Each crash with the change of every holding. The amounts are what today's money would have gained or lost.

    market: the S&P 500 in the portfolio's currency. index: in US dollars, if that is another one.
    """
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
                      "back": recovered(market if index is None else index, start, end), "stocks": sorted(stocks, key=lambda s: s["amount"])})
    return found


def stress(holdings, total):
    symbols = [h["symbol"] for h in holdings]
    with ThreadPoolExecutor(4) as pool:
        prices = dict(zip([SP500, *symbols], pool.map(load, [SP500, *symbols])))
    index = prices.pop(SP500)
    if index is None:
        raise HTTPException(502, "Yahoo didn't send enough past prices. Try again in 15 minutes.")
    own = portfolios.current().currency
    market = in_currency(SP500, index, own)
    prices = {s: in_currency(s, closes, own) for s, closes in prices.items()}
    with ThreadPoolExecutor(4) as pool:
        sectors = dict(zip(symbols, pool.map(sector_of, symbols)))
    betas = {s: beta_of(prices[s], market) for s in symbols}
    return {"total": total, "to": market.index[-1].strftime("%Y-%m-%d"), "currency": own, "converted": any(currencies.currency_of(s) != own for s in symbols),
            "crashes": replay(holdings, total, prices, market, betas, index),
            "holdings": [{"symbol": h["symbol"], "value": h["value"], "beta": float(betas[h["symbol"]][0]), "measured": betas[h["symbol"]][1],
                          "sector": sectors[h["symbol"]] or UNKNOWN} for h in holdings]}
