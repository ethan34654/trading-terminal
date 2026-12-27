"""How big each sector was in an index on every past day, and what it returned. outperformance.py holds your account against it.

iShares Canada publishes what its funds held at the end of each past month, with the sector of every company. The three
funds here follow the S&P 500, the S&P/TSX 60 and the Nasdaq 100. Between two lists each company moves with its price
from Yahoo, dividends counted. The usual sector funds, such as XLK, can't stand in for that: they cap their largest
companies, so XLK returned 76% in the three years to December 2026 and the technology part of the S&P 500 86%.
"""
import csv
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.common.yahoo import Together, finished_closes
from backend.news.upcoming import remember
from backend.research.fund_companies import exchange_ending, get, ishares_page, number, row, ticker

FIRST_LIST = pd.Timestamp("2019-06-28")    # of the S&P 500 fund with all companies
PAST_SECONDS = 30 * 86400      # the list of a past month doesn't change
HOLIDAYS = 5                   # days to go back from the end of a month to find a list
FEWEST = 30                    # companies. A shorter list is a day without one
LEAST_PRICED = 0.8             # of an index. With less, Yahoo has trouble and the answer would be wrong
OLD_DAYS = 7                   # trading days after which a last price says nothing any more
# The names that iShares gives the sectors -> Yahoo's, which the rest of the app uses
SECTORS = {"Information Technology": "Technology", "Communication": "Communication Services", "Financials": "Financial Services", "Health Care": "Healthcare",
           "Consumer Discretionary": "Consumer Cyclical", "Consumer Staples": "Consumer Defensive", "Materials": "Basic Materials", "Industrials": "Industrials",
           "Energy": "Energy", "Utilities": "Utilities", "Real Estate": "Real Estate"}


@dataclass(frozen=True)
class Index:
    name: str
    symbol: str      # the fund whose return stands for the index, as in the benchmark library
    currency: str
    lists: str       # the iShares fund in Canada that holds the same companies


INDEXES = {"SPY": Index("S&P 500", "SPY", "USD", "XUS"), "XIU": Index("S&P/TSX 60", "XIU.TO", "CAD", "XIU"), "QQQ": Index("Nasdaq 100", "QQQ", "USD", "XQQ")}
tables = Together(600)


# ------------------------------------------------------------------ lists
def read_list(text):
    """{(symbol, sector): value} of the companies on one list. Empty for a day without one."""
    lines = text.lstrip("\ufeff").splitlines()
    head = next((i for i, line in enumerate(lines) if line.startswith("Ticker,")), None)
    found = {}
    for r in csv.DictReader(lines[head:] if head is not None else []):
        value, sector = number(r.get("Market Value")), SECTORS.get(r.get("Sector"))
        if not value or value <= 0 or not sector or r.get("Asset Class") != "Equity":
            continue
        symbol = ticker(r["Ticker"], exchange_ending(r.get("Exchange")))
        if row(r["Name"], value, symbol)["kind"] != "stock":
            continue    # the S&P 500 fund holds the American one, and lists the companies in it too
        key = symbol or r["Name"], sector    # without a ticker it still counts towards the size of its sector
        found[key] = found.get(key, 0) + value
    return found


def month_end(fund, end):
    """(day, companies) of the last list of a month, or None."""
    def load():
        for day in pd.bdate_range(end=end, periods=HOLIDAYS)[::-1]:
            found = read_list(get(f"{ishares_page(fund)}&asOfDate={day:%Y%m%d}").decode("utf-8", "replace"))
            if len(found) >= FEWEST:
                return day, found
        raise ValueError(f"no list of {fund} for {end:%B %Y}")
    return remember(("month end", fund, end), load, PAST_SECONDS)[0]


def lists_since(fund, start, today):
    """The list from the end of the month before start, and all later ones, oldest first."""
    first = max(pd.Timestamp(start) - pd.offsets.BMonthEnd(), FIRST_LIST)
    ends = pd.date_range(first, pd.Timestamp(today) - pd.Timedelta(days=1), freq="BME")
    if not ishares_page(fund):
        return []
    with ThreadPoolExecutor(8) as pool:
        return [found for found in pool.map(lambda end: month_end(fund, end), ends) if found]


# ------------------------------------------------------------------ every day
def daily_sectors(lists, closes):
    """(part of the index at the start of each day, return on that day, how much of it had prices), each by day and sector.

    lists: [(day, {(symbol, sector): value}), ...], oldest first
    closes: a table of prices by day and symbol, which starts on the day of the first list or before it
    A company without a price moves with the others in its sector.
    """
    moves = (closes / closes.shift(1)).to_numpy()
    column = {symbol: i for i, symbol in enumerate(closes.columns)}
    names = sorted({sector for _, companies in lists for _, sector in companies})
    parts, returns, priced = (np.full((len(closes), n), np.nan) for n in (len(names), len(names), 1))
    waiting, value = list(lists), None
    for t in range(1, len(closes)):
        while waiting and waiting[0][0] <= closes.index[t - 1]:
            companies = waiting.pop(0)[1]
            value = np.array(list(companies.values()), dtype=float)
            sector = np.array([names.index(s) for _, s in companies])
            at = np.array([column.get(symbol, -1) for symbol, _ in companies])
        if value is None:
            continue
        move = np.where(at >= 0, moves[t, at], np.nan)
        known = np.isfinite(move)
        size = np.bincount(sector, value, len(names))
        before = np.bincount(sector[known], value[known], len(names))
        after = np.bincount(sector[known], value[known] * move[known], len(names))
        grown = np.divide(after, before, out=np.ones(len(names)), where=before > 0)
        parts[t], priced[t] = size / size.sum(), before.sum() / size.sum()
        returns[t] = np.where(size > 0, grown - 1, np.nan)
        value = value * np.where(known, move, grown[sector])
    return pd.DataFrame(parts, closes.index, names), pd.DataFrame(returns, closes.index, names), pd.Series(priced[:, 0], closes.index)


def load(name, days):
    index = INDEXES[name]
    lists = lists_since(index.lists, days[0], days[-1])
    if not lists or lists[0][0] > days[0]:
        raise HTTPException(502, f"The list of companies in the {index.name} isn't available right now. Try again in a few minutes.")
    start = lists[0][0] - pd.Timedelta(days=OLD_DAYS)
    symbols = sorted({symbol for _, companies in lists for symbol, _ in companies if " " not in symbol})
    with ThreadPoolExecutor(12) as pool:
        own = pool.submit(finished_closes, index.symbol, start).result()
        found = dict(zip(symbols, pool.map(lambda s: finished_closes(s, start), symbols)))
    if own is None:
        raise HTTPException(502, f"Yahoo has no prices for {index.symbol} right now. Try again in a few minutes.")
    calendar = own.index.union(days)
    calendar = calendar[calendar <= days[-1]]
    on_days = lambda closes: closes.reindex(closes.index.union(calendar)).ffill(limit=OLD_DAYS).reindex(calendar)
    prices = pd.DataFrame({s: on_days(c) for s, c in found.items() if c is not None}, index=calendar)
    parts, returns, priced = daily_sectors(lists, prices)
    if not priced.reindex(days[1:]).min() >= LEAST_PRICED:
        raise HTTPException(502, f"Yahoo sent too few prices of the companies in the {index.name}. Try again in 15 minutes.")
    # From one of the asked days to the next, in case the index traded on a day in between
    level = (1 + returns.fillna(0)).cumprod().reindex(days)
    total = on_days(own).reindex(days)
    latest = {}
    for other in (*INDEXES.values(), index):    # its own names last, so that they win
        for _, companies in lists if other is index else filter(None, [month_end(other.lists, lists[-1][0] + pd.offsets.BMonthEnd(0))]):
            latest.update(companies.keys())
    return {"total": (total / total.shift(1) - 1).iloc[1:], "parts": parts.reindex(days[1:]), "returns": (level / level.shift(1) - 1).iloc[1:],
            "sector_of": latest, "list_day": lists[-1][0].date().isoformat()}


def sectors(name, days):
    """For the days after the first one: total, the index's return with dividends in its own currency; parts, how much of it each
    sector was at the start of the day; and returns, what each sector returned. sector_of has the sector of every company in any of the three."""
    return tables.get((name, days[0], days[-1], date.today()), lambda: load(name, days))
