"""Finds stocks and funds by company name or ticker, using Yahoo's search. Each box only gets what its own section can open."""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.error import HTTPError
from urllib.parse import quote

import yfinance as yf
from fastapi import HTTPException

from backend.alternatives import real_estate
from backend.common.currencies import currency_of, keeps_new_york_hours
from backend.common.shared import TICKER, num
from backend.common.yahoo import get_json, is_old
from backend.options import options
from backend.portfolio.performance import MARKET_TIME
from backend.trade.stock import FUNDS

KINDS = {"EQUITY": "Stock", "ETF": "ETF", "MUTUALFUND": "Fund"}
QUOTES = "https://query1.finance.yahoo.com/v7/finance/quote"
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=1d&interval=1d"
CACHE_SECONDS = 3600
UNSURE_SECONDS = 300    # for an answer without all that Yahoo could tell
CACHE_SIZE = 500
LONGEST = 60    # characters sent to Yahoo
SHOWN = 8
CHECKED = 30    # matches whose price is looked up, all in one request

cache = {}    # (text, whether funds or REITs are added) -> (time until it is kept, matches with all that the rules below need)
with_options = {}    # symbol -> (time, whether it has options)


class Unavailable(Exception):
    """Yahoo's search didn't answer."""


# ------------------------------------------------------------------ what a box can use
def plain_company(m):
    return m["type"] == "EQUITY"


def in_dollars(m):
    """Whether a company trades and reports in US dollars. Without an answer about its reports, it gets the benefit of the doubt."""
    return plain_company(m) and m["currency"] == "USD" and m["reports_in"] in (None, "USD")


def suits_dcf(m):
    """The kinds of company that dcf.py refuses by their industry."""
    industry = m["industry"].lower()
    return in_dollars(m) and "bank" not in industry and ("insurance" not in industry or "brokers" in industry) and not real_estate.kind_of(m["industry"])


def has_options(symbol):
    hit = with_options.get(symbol)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        found = bool(options.get_expiries(symbol, datetime.now(MARKET_TIME)))
    except HTTPException as e:
        if e.status_code != 404:
            return True    # Yahoo didn't answer, which says nothing about the stock
        found = False
    with_options[symbol] = (time.time(), found)
    return found


# data-for of a box -> which matches it can use. "" is for the boxes that take any stock or ETF
USES = {
    "": lambda m: m["type"] in ("EQUITY", "ETF"),
    "north america": lambda m: m["type"] in ("EQUITY", "ETF") and keeps_new_york_hours(m["symbol"]),
    "usd": lambda m: m["type"] in ("EQUITY", "ETF") and m["currency"] == "USD",
    "company": plain_company,
    "usd company": lambda m: plain_company(m) and m["currency"] == "USD",
    "dollar reports": in_dollars,
    "dcf": suits_dcf,
    "fund": lambda m: m["type"] in FUNDS,
    "reit": lambda m: bool(real_estate.kind_of(m["industry"])),
    "options": lambda m: m["type"] in ("EQUITY", "ETF") and m["currency"] == "USD",    # and then has_options, which takes a request
}


# ------------------------------------------------------------------ finding
def usable(symbol, text):
    """Tickers on US and Canadian markets. Others need their full ticker, or a name would bring up too many of them.

    Yahoo gives foreign listings a dot, as in SHOP.TO.
    """
    return bool(TICKER.fullmatch(symbol)) and (keeps_new_york_hours(symbol) or symbol == text.upper())


def match(symbol, name, kind, exchange="", industry=""):
    return {"symbol": symbol, "name": name or symbol, "type": kind, "exchange": exchange or "", "industry": industry or "", "currency": currency_of(symbol) if "." in symbol else "USD", "reports_in": None}


def from_search(text):
    return [match(q["symbol"], q.get("longname") or q.get("shortname"), q["quoteType"], q.get("exchDisp"), q.get("industry"))
            for q in yf.Search(text, max_results=20, news_count=0).quotes if q.get("quoteType") in KINDS]


def more_funds(text):
    """Yahoo's search gives few funds among the companies, so its list of ETFs is asked too."""
    try:
        found = yf.Lookup(text).get_etf(count=20)
        return [match(symbol, row.get("shortName"), "ETF") for symbol, row in found.to_dict("index").items()]
    except Exception:
        return []


def more_reits(text):
    """The larger US REITs whose ticker starts with the text, or with the text at the start of a word of their name."""
    text = text.lower()
    in_name = not "reit".startswith(text)    # which is in most of their names
    found = [r for r in real_estate.reit_list().values() if r["symbol"].lower().startswith(text) or in_name and f" {text}" in f" {r['name'].lower()}"]
    found.sort(key=lambda r: (not r["symbol"].lower().startswith(text), -r["cap"]))
    return [match(r["symbol"], r["name"], "EQUITY", industry="REIT") for r in found]


def quotes_of(symbols):
    """({symbol: Yahoo's quote}, whether they are complete). Yahoo sometimes refuses this list for a while. The chart of each stock
    still has all but the currency of its reports then."""
    try:
        reply = yf.data.YfData().get_raw_json(QUOTES, params={"symbols": ",".join(symbols)})
        return {q["symbol"]: q for q in reply["quoteResponse"]["result"]}, True
    except Exception:
        pass

    def one(symbol):
        try:
            about = get_json(CHART.format(quote(symbol)), timeout=8)["chart"]["result"][0]["meta"]
            return symbol, {**about, "quoteType": about.get("instrumentType")}
        except HTTPError as e:
            return symbol, {} if e.code == 404 else None    # Yahoo knows no such ticker, or didn't answer
        except Exception:
            return symbol, None
    with ThreadPoolExecutor(8) as pool:
        return {symbol: found for symbol, found in pool.map(one, symbols) if found is not None}, False


def check(matches):
    """(the matches that have a recent price, with what Yahoo knows about each, and whether it told everything).

    Yahoo's search also names stocks that were bought up or renamed, and calls some Canadian ETFs stocks.
    """
    if not matches:
        return [], True
    quotes, complete = quotes_of([m["symbol"] for m in matches])
    if not quotes:
        return matches, False    # Yahoo didn't answer at all. Better unchecked than nothing to pick
    good = []
    for m in matches:
        q = quotes.get(m["symbol"], {})
        at = num(q.get("regularMarketTime"))
        if q.get("quoteType") not in KINDS or not num(q.get("regularMarketPrice")) or not at or is_old(datetime.fromtimestamp(at, MARKET_TIME).date()):
            continue
        good.append({**m, "type": q["quoteType"], "name": q.get("longName") or m["name"], "exchange": m["exchange"] or q.get("fullExchangeName") or "",
                     "currency": q.get("currency") or m["currency"], "reports_in": q.get("financialCurrency")})
    return good, complete


def candidates(text, use):
    """Everything that matches the text and can be opened at all."""
    more = {"fund": more_funds, "reit": more_reits}.get(use)
    key = text.lower(), use if more else ""
    hit = cache.get(key)
    if hit and time.time() < hit[0]:
        return hit[1]
    with ThreadPoolExecutor(2) as pool:
        searched, added = pool.submit(from_search, text), pool.submit(more, text) if more else None
        extra = added.result() if added else []
        try:
            found = searched.result()
        except Exception:
            if not extra:
                raise Unavailable
            found = []
    unique = {}
    for m in found + extra:
        if usable(m["symbol"], text):
            unique.setdefault(m["symbol"], m)
    found, complete = check(list(unique.values())[:CHECKED])
    if len(cache) >= CACHE_SIZE:
        cache.clear()
    cache[key] = (time.time() + (CACHE_SECONDS if complete else UNSURE_SECONDS), found)
    return found


def find(text, use=""):
    """Up to 8 matches that a box can use, in Yahoo's order, except that an exact ticker comes first and Canadian listings come last."""
    text = " ".join(text.split())[:LONGEST]
    if not text:
        return []
    text = re.sub(r"(?i)^([a-z]{1,4})[./]([ab])$", r"\1-\2", text)    # Yahoo writes BRK.B as BRK-B
    found = [m for m in candidates(text, use) if USES[use](m)]
    found.sort(key=lambda m: (m["symbol"] != text.upper(), "." in m["symbol"]))    # keeps the order of the rest. Canadian ones go last
    if use == "options":
        with ThreadPoolExecutor(4) as pool:
            found = [m for m, has in zip(found, pool.map(has_options, [m["symbol"] for m in found])) if has]
    return [{"symbol": m["symbol"], "name": m["name"], "kind": KINDS[m["type"]], "exchange": m["exchange"]} for m in found[:SHOWN]]
