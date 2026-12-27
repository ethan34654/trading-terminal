"""Stress test: what past crashes would have done to today's holdings, and how they'd react to a fall you make up.

A stock that wasn't trading in a crash gets the market's fall times its beta, which is marked as an estimate.
Short positions lose when their stock rises, options are priced again after the fall, and bonds after what yields did, which risk_positions.py explains.
Everything is counted in the portfolio's currency at the rate of each day, because exchange rates move a lot in a crash.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.common import currencies
from backend.common.yahoo import RETRY_SECONDS, finished_closes
from backend.economy import economy as statistics
from backend.portfolio import portfolios
from backend.portfolio.performance import SP500
from backend.portfolio.risk.metrics import YEAR, beta
from backend.portfolio.risk.risk import UNKNOWN, sector_of
from backend.portfolio.risk.risk_positions import BOND, MONEY, OPTION, SHORT, bond_returns, bond_shock, described, option_gain, others, shares, underlying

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
CURVE = [x / 20 for x in range(-20, 21)]    # falls and rises of a stock for which the page gets the value of an option
FEWEST_DAYS = 60            # of prices, for a beta. With fewer, a stock counts as moving like the market
START = "1999-12-01"
KEEP_SECONDS = 86400
# The Federal Reserve's exchange rates, because Yahoo's begin after the dot-com crash. True: US dollars for one unit, not the other way round
FED_RATES = {"CAD": ("DEXCAUS", False), "EUR": ("DEXUSEU", True), "GBP": ("DEXUSUK", True), "AUD": ("DEXUSAL", True), "CHF": ("DEXSZUS", False),
             "JPY": ("DEXJPUS", False), "HKD": ("DEXHKUS", False), "INR": ("DEXINUS", False), "SGD": ("DEXSIUS", False),
             "NZD": ("DEXUSNZ", True), "SEK": ("DEXSDUS", False), "NOK": ("DEXNOUS", False), "CNY": ("DEXCHUS", False), "KRW": ("DEXKOUS", False), "MXN": ("DEXMXUS", False),
             "BRL": ("DEXBZUS", False), "ZAR": ("DEXSFUS", False)}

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


def in_currency(symbol, closes, target, source=None):
    """A stock's closes in the portfolio's currency. Days before the first exchange rate are left out, so that no crash gets a made-up one."""
    source = source or currencies.currency_of(symbol)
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


def worth_of(currency, days, own):
    """What one unit of a currency was worth in the portfolio's on each day."""
    return in_currency(None, pd.Series(1.0, days), own, currency)


def other_change(h, start, end, fall, prices, betas, rates):
    """(what one of risk_positions.py's rows would have gained in a crash, whether part of it is an estimate). rates: {currency: what it was worth}"""
    moved_rate = lambda currency: change(rates[currency], start, end)
    if h["kind"] == MONEY:
        moved = moved_rate(h["currency"])
        return h["value"] * (moved or 0), moved is None
    if h["kind"] == BOND:
        (moved, guessed), rate = bond_shock(h, start, end), moved_rate(h["currency"])
        return h["value"] * ((1 + moved) * (1 + (rate or 0)) - 1), guessed or rate is None
    real = None if prices[h["of"]] is None else change(prices[h["of"]], start, end)
    moved = max(betas[h["of"]][0] * fall, -1) if real is None else real
    if h["kind"] == SHORT:
        return h["value"] * moved, real is None
    dollar = moved_rate("USD")
    return float(option_gain(h, (1 + moved) / (1 + (dollar or 0)) - 1, dollar or 0)), real is None or dollar is None


def replay(holdings, total, prices, market, betas, index=None, rates=None):
    """Each crash with the change of every holding. The amounts are what today's money would have gained or lost.

    market: the S&P 500 in the portfolio's currency. index: in US dollars, if that is another one.
    """
    more, holdings = others(holdings), shares(holdings)
    size = sum(h["value"] for h in holdings) + sum(abs(h["value"]) for h in more)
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
        for h in more:
            amount, guessed = other_change(h, start, end, fall, prices, betas, rates)
            stocks.append({"symbol": h["symbol"], "change": amount / abs(h["worth"]) if abs(h["worth"]) > 0.005 else None, "amount": amount, "estimated": guessed})
        lost = sum(s["amount"] for s in stocks)
        found.append({"name": name, "from": start, "to": end, "market": fall, "amount": lost, "account": lost / total if total > 0 else 0,
                      "estimated": sum(abs(h["value"]) for h, s in zip([*holdings, *more], stocks) if s["estimated"]) / size,
                      "back": recovered(market if index is None else index, start, end), "stocks": sorted(stocks, key=lambda s: s["amount"])})
    return found


def stress(holdings, total):
    if total <= 0:
        raise HTTPException(400, "Your account has no money left, so there is nothing to test")
    more, own_shares = others(holdings), shares(holdings)
    symbols = list(dict.fromkeys([*(h["symbol"] for h in own_shares), *underlying(more)]))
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
    rates = {c: worth_of(c, market.index, own) for c in {*(h["currency"] for h in more if "currency" in h), *(["USD"] if any(h["kind"] == OPTION for h in more) else [])}}

    def other(h):
        """What the page needs to work out a made-up fall. curve: what an option gains at each of the falls and rises in CURVE."""
        row = {"symbol": h["symbol"], "value": h["value"], "kind": h["kind"], "stock": h.get("of")}
        if "of" in h:
            row.update(beta=float(betas[h["of"]][0]), measured=betas[h["of"]][1], sector=sectors[h["of"]] or UNKNOWN)
            return {**row, "curve": option_gain(h, np.array(CURVE)).round(2).tolist()} if h["kind"] == OPTION else row
        level = rates[h["currency"]]
        if h["kind"] == BOND:
            level = level * (1 + bond_returns(h, level.index)).cumprod()
        slope, measured = beta_of(level, market) if level.nunique() > 1 else (0.0, True)
        return {**row, "beta": float(slope) if measured else 0.0, "measured": True, "sector": None}

    return {"total": total, "to": market.index[-1].strftime("%Y-%m-%d"), "currency": own, "converted": any(c != own for c in [*map(currencies.currency_of, symbols), *rates]), "others": described(more, {s: "Yahoo had no past prices for it" for s in underlying(more) if prices[s] is None}, full=True), "curve": CURVE,
            "crashes": replay(holdings, total, prices, market, betas, index, rates),
            "holdings": [{"symbol": h["symbol"], "value": h["value"], "beta": float(betas[h["symbol"]][0]), "measured": betas[h["symbol"]][1],
                          "sector": sectors[h["symbol"]] or UNKNOWN, "stock": h["symbol"]} for h in own_shares] + [other(h) for h in more]}
