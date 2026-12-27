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
from math import log
from threading import Lock

import numpy as np
import pandas as pd
import yfinance as yf

from backend.common import currencies
from backend.portfolio.performance import MARKET_TIME

RETRY_SECONDS = 15 * 60      # after a failed download, so an outage isn't hammered every 3 minutes
SPIKE = log(1.1)
OLD_PRICE_DAYS = 7           # without a new price for longer than this, a stock has probably stopped trading
PRICES = ["Open", "High", "Low", "Close"]
BROWSER = {"User-Agent": "Mozilla/5.0"}    # Yahoo refuses programs that don't say they are a browser

journal = logging.getLogger("uvicorn.error")
kept = {}                    # symbol -> (New York date, first day asked for, closes)
failed = {}                  # symbol -> time
locks = {}                   # symbol -> Lock, so that two requests share one download


# ------------------------------------------------------------------ checking
def sound(data, columns=PRICES, symbol="", daily=True):
    """The days whose prices can be used, oldest first and each day once. data: a table from yfinance. daily: False for shorter candles.

    Days without a price are normal and dropped quietly. A price of zero or below is a mistake in the data.
    """
    numbers = data[columns].astype(float)
    empty = numbers.isna().any(axis=1)
    wrong = ~empty & ~((numbers > 0) & np.isfinite(numbers)).all(axis=1)
    if wrong.any():
        journal.warning("Left out %d impossible price(s) that Yahoo sent for %s, the last on %s", wrong.sum(), symbol or "a stock", f"{data.index[wrong][-1]:%Y-%m-%d}")
    data = data[~empty & ~wrong]
    data = data[~(data.index.strftime("%Y-%m-%d") if daily else data.index).duplicated(keep="last")]    # Yahoo can list today twice. The later one is newer
    return data if data.index.is_monotonic_increasing else data.sort_index()


def with_todays_close(ticker, data):
    """Daily prices, with today's close where Yahoo has emptied it. It does that in the evening, right after trading outside
    market hours ends, while it still names the price next to the table. Otherwise the day before would pass for the latest.

    data: what ticker.history just gave.
    """
    if data.empty or not pd.isna(data.Close.iloc[-1]):
        return data
    about, today = ticker.history_metadata, data.index[-1]
    price, at = about.get("regularMarketPrice"), about.get("regularMarketTime")
    if not price or not at:
        return data
    at = pd.Timestamp(at, unit="s", tz="UTC") if isinstance(at, (int, float)) else pd.Timestamp(at)
    if at.tz_convert(today.tz).date() != today.date():
        return data
    if data.loc[today, ["Open", "High", "Low"]].isna().any():    # with dividends counted, the empty close empties these too
        plain = ticker.history(period="5d", auto_adjust=False)
        if today not in plain.index:
            return data
        data.loc[today, ["Open", "High", "Low"]] = plain.loc[today, ["Open", "High", "Low"]]
    data.loc[today, ["Close"] + ["Adj Close"] * ("Adj Close" in data)] = price
    return data


def without_spikes(bars):
    """One-minute prices without the ones that no other minute agrees with. bars: (start, open, ...), oldest first.

    One wrong price could otherwise set off a stop-loss. After a jump of more than SPIKE from one minute to the next, the new
    price counts once the minute after it is near it too, or if it carries on a fall or a rise that began the minute before.
    So a real crash counts about a minute later, with the prices of the minutes in which it happened.
    """
    moves = [log(b[1] / a[1]) for a, b in zip(bars, bars[1:])]
    far = [abs(m) > SPIKE for m in moves]
    if len(bars) == 2 and far[0]:
        return []    # nothing tells which of the two is right
    left = []
    for i, bar in enumerate(bars):
        if i == 0:
            wrong = len(bars) > 2 and far[0] and not far[1]
        elif i == len(bars) - 1:
            wrong = far[-1] and not (far[-2] and moves[-1] * moves[-2] > 0) and not (far[-2] and abs(moves[-1] + moves[-2]) <= SPIKE)
        else:
            wrong = far[i - 1] and far[i] and abs(moves[i - 1] + moves[i]) <= SPIKE    # there and back again
        if not wrong:
            left.append(bar)
    return left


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
def bill_yield(quote, days=91):
    """The yearly yield of a US Treasury bill. Its quoted rate, such as ^IRX, is a discount from what it pays in the end, on a year of 360 days."""
    return 365 * quote / (360 - days * quote)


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
                journal.warning("Yahoo didn't send past prices for %s: %s", symbol, e)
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
