"""What the files that download from Yahoo share: checking prices before anything is worked out from them, one memory of
past prices, and one download for several requests that come at the same moment.

A price that can't be right, such as zero, is left out here and written in the terminal window, so no calculation sees it.
"""
import json
import logging
import time
import urllib.request
from concurrent.futures import Future
from datetime import datetime
from threading import Lock

import numpy as np
import pandas as pd
import yfinance as yf

import currencies
from performance import MARKET_TIME

RETRY_SECONDS = 15 * 60      # after a failed download, so an outage isn't hammered every 3 minutes
OLD_PRICE_DAYS = 7           # without a new price for longer than this, a stock has probably stopped trading
PRICES = ["Open", "High", "Low", "Close"]
BROWSER = {"User-Agent": "Mozilla/5.0"}    # Yahoo refuses programs that don't say they are a browser

log = logging.getLogger("uvicorn.error")
kept = {}                    # symbol -> (New York date, first day asked for, closes)
failed = {}                  # symbol -> time
locks = {}                   # symbol -> Lock, so that two requests share one download


# ------------------------------------------------------------------ checking
def sound(data, columns=PRICES, symbol=""):
    """The days whose prices can be used, oldest first and each day once. data: a table from yfinance.

    Days without a price are normal and dropped quietly. A price of zero or below is a mistake in the data.
    """
    numbers = data[columns].astype(float)
    empty = numbers.isna().any(axis=1)
    wrong = ~empty & ~((numbers > 0) & np.isfinite(numbers)).all(axis=1)
    if wrong.any():
        log.warning("Left out %d impossible price(s) that Yahoo sent for %s, the last on %s", wrong.sum(), symbol or "a stock", f"{data.index[wrong][-1]:%Y-%m-%d}")
    data = data[~empty & ~wrong]
    data = data[~data.index.strftime("%Y-%m-%d").duplicated(keep="last")]    # Yahoo can list today twice. The later one is newer
    return data if data.index.is_monotonic_increasing else data.sort_index()


def plain_days(data):
    """The same prices by date, without a time zone, so that different markets can be put next to each other."""
    data = data.copy()
    data.index = data.index.tz_localize(None).normalize()
    return data


def is_old(day, today=None):
    """Whether a latest price from this day, such as 2026-12-22, is too old to stand for what the stock is worth."""
    today = today or datetime.now(MARKET_TIME).date()
    return (pd.Timestamp(today) - pd.Timestamp(day)).days > OLD_PRICE_DAYS


# ------------------------------------------------------------------ past closes
def finished_closes(symbol, start):
    """Daily closes from start up to the last finished trading day, in the stock's own currency and with splits and dividends
    counted. None if Yahoo doesn't answer.

    Finished days don't change until the next one is finished, so they are kept for the day. A shorter history is cut
    from a longer one that is already here.
    """
    start, today = pd.Timestamp(start).normalize(), datetime.now(MARKET_TIME).date()
    with locks.setdefault(symbol, Lock()):
        day, first, closes = kept.get(symbol, (None, None, None))
        if day != today or first > start:
            if time.time() - failed.get(symbol, 0) < RETRY_SECONDS:
                return None
            first = start if first is None else min(first, start)
            try:
                ticker = yf.Ticker(symbol)
                data = plain_days(sound(ticker.history(start=first.strftime("%Y-%m-%d"), auto_adjust=True), ["Close"], symbol))
                closes = data.Close[data.index < pd.Timestamp(today)]
                if closes.empty:
                    raise ValueError("no prices")
                closes = closes / currencies.learn(symbol, ticker.history_metadata["currency"])[1]
            except Exception as e:
                log.warning("Yahoo didn't send past prices for %s: %s", symbol, e)
                failed[symbol] = time.time()
                return None
            kept[symbol] = today, first, closes
    return closes[closes.index >= start].copy()


# ------------------------------------------------------------------ requests
class Together:
    """Gives requests for the same thing at the same moment one download, and keeps the answer for some seconds.

    Opening a page asks for the account from many sections at once, and each of them needs the same prices.
    """
    def __init__(self, seconds):
        self.seconds, self.lock, self.found = seconds, Lock(), {}    # key -> [answer, when it arrived or None]

    def get(self, key, fetch):
        with self.lock:
            now = time.monotonic()
            self.found = {k: v for k, v in self.found.items() if v[1] is None or now - v[1] < self.seconds}
            entry, first = self.found.get(key), False
            if entry is None:
                entry, first = [Future(), None], True
                self.found[key] = entry
        if first:
            try:
                entry[0].set_result(fetch())
                entry[1] = time.monotonic()
            except BaseException as e:
                with self.lock:
                    self.found.pop(key, None)    # those who already wait get the error too, and the next one tries again
                entry[0].set_exception(e)
        return entry[0].result()


def get_json(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=BROWSER), timeout=timeout) as reply:
        return json.load(reply)
