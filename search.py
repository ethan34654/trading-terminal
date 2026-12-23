"""Finds stocks and funds by company name or ticker, using Yahoo's search."""
import re
import time

import yfinance as yf

from currencies import keeps_new_york_hours
from shared import TICKER

KINDS = {"EQUITY": "Stock", "ETF": "ETF"}
CACHE_SECONDS = 3600
CACHE_SIZE = 500
LONGEST = 60    # characters sent to Yahoo

cache = {}    # text -> (time, matches)


class Unavailable(Exception):
    """Yahoo's search didn't answer."""


def usable(quote, text):
    """Stocks and ETFs on US and Canadian markets. Others need their full ticker, or a name would bring up too many of them.

    Yahoo gives foreign listings a dot, as in SHOP.TO.
    """
    symbol = quote["symbol"]
    if quote.get("quoteType") not in KINDS or not TICKER.fullmatch(symbol):
        return False
    return keeps_new_york_hours(symbol) or symbol == text.upper()


def find(text):
    """Up to 8 matches, in Yahoo's order, except that an exact ticker comes first and Canadian listings come last."""
    text = " ".join(text.split())[:LONGEST]
    if not text:
        return []
    text = re.sub(r"(?i)^([a-z]{1,4})[./]([ab])$", r"\1-\2", text)    # Yahoo writes BRK.B as BRK-B
    key = text.lower()
    hit = cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        quotes = yf.Search(text, max_results=20, news_count=0).quotes
    except Exception:
        raise Unavailable
    found = [{"symbol": q["symbol"], "name": q.get("longname") or q.get("shortname") or q["symbol"],
              "kind": KINDS[q["quoteType"]], "exchange": q.get("exchDisp") or ""} for q in quotes if usable(q, text)]
    found.sort(key=lambda m: (m["symbol"] != text.upper(), "." in m["symbol"]))    # keeps the order of the rest. Canadian ones go last
    if len(cache) >= CACHE_SIZE:
        cache.clear()
    cache[key] = (time.time(), found[:8])
    return found[:8]
