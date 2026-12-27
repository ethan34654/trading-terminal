"""What money without risk earned while something was being measured: the average 3-month government rate of that time, in the
portfolio's own currency.

The Sharpe and Sortino ratios ask what an investment earned beyond that. The 10-year yield isn't the right yardstick for them,
because a 10-year bond can lose money within a year. Models that look years ahead, such as the DCF, still start from it.

A month's rate counts for each of its days. Two currencies have no free rate, and then the US one stands in and says so.
"""
import logging
import time
from threading import Lock

import numpy as np
import pandas as pd

from backend.common.yahoo import bill_yield, finished_closes
from backend.economy import economy as statistics

STAND_IN = 0.04             # when no source answers and nothing was downloaded before
KEEP_SECONDS = 6 * 3600
RETRY_SECONDS = 15 * 60
OLDEST = "1990-01-01"
MONTH_BANK = "3-month rate between banks"
# currency: (what it is, who publishes it, the source's own name). FRED has no current 3-month rate for the pound
OTHERS = {"JPY": (MONTH_BANK, "OECD, through FRED", "IR3TIB01JPM156N"), "AUD": (MONTH_BANK, "OECD, through FRED", "IR3TIB01AUM156N"),
          "CHF": (MONTH_BANK, "OECD, through FRED", "IR3TIB01CHM156N"), "GBP": ("overnight rate between banks (SONIA)", "Bank of England, through FRED", "IUDSOIA")}

log = logging.getLogger("uvicorn.error")
kept, failed = {}, {}       # currency -> (time, its rates by day), and the time of the last failure
loading = Lock()


def read_us():
    closes = finished_closes("^IRX", OLDEST)
    if closes is None:
        raise ValueError("no rates")
    return bill_yield(closes / 100)


def read_canada():
    name = statistics.BOC_CURVE[0.25]
    return by_day(statistics.read_boc(statistics.ask(statistics.BOC_URL.format(ids=name, start="2001-01-01")).json())[name])


def read_euro():
    from backend.currencies.currency_market import fetch_euro
    return by_day(fetch_euro()["EUR"])


def read_india():
    return by_day(statistics.other_sources(["in"])["bis policy"]()["IN"])


def by_day(rows):
    found = pd.Series([value for _, value in rows], pd.DatetimeIndex([day if len(day) > 7 else f"{day}-01" for day, _ in rows])) / 100
    if found.empty:
        raise ValueError("an empty answer")
    return found


SOURCES = {"USD": ("yield of 3-month US Treasury bills", "Yahoo Finance", read_us), "CAD": ("yield of 3-month Canadian Treasury bills", "Bank of Canada", read_canada),
           "EUR": (MONTH_BANK, "Eurostat", read_euro), "INR": ("central bank's rate", "Bank for International Settlements", read_india),
           **{code: (name, source, lambda series=series: by_day(statistics.fetch_fred(series)[series])) for code, (name, source, series) in OTHERS.items()}}


def rates(currency):
    """Yearly rates by day, or None if the source doesn't answer."""
    with loading:
        when, found = kept.get(currency, (0, None))
        now = time.time()
        if now - when < KEEP_SECONDS or now - failed.get(currency, 0) < RETRY_SECONDS:
            return found
        try:
            found = SOURCES[currency][2]()
            kept[currency] = now, found
        except Exception as e:
            log.warning("The short-term rate for %s didn't load: %s", currency, e)
            failed[currency] = now
        return found


def on_days(days, currency):
    """(the yearly rate on each day of a pandas index, what it is, who publishes it, the day of its newest figure or None for a stand-in)"""
    for code in dict.fromkeys([currency if currency in SOURCES else "USD", "USD"]):
        found = rates(code)
        if found is not None:
            name, source, _ = SOURCES[code]
            values = found.reindex(found.index.union(days)).ffill().bfill().reindex(days).to_numpy()
            return values, name, source, min(found.index[-1], days[-1]).strftime("%Y-%m-%d")
    return np.full(len(days), STAND_IN), "stand-in", "Fixed in the app", None


def over(days, currency):
    """The average over some days, in the form that an answer to the page carries."""
    values, name, source, day = on_days(pd.DatetimeIndex(days), currency)
    return {"risk_free": float(np.mean(values)), "risk_free_day": day, "risk_free_name": name, "risk_free_source": source}
