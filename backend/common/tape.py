"""The thin bar above everything: indexes, the 10-year yield, a currency, oil and gold, and whether the US market is open.

It sometimes shows other prices for a moment: the biggest moves of large US companies, sectors, indexes elsewhere, and more
rates, currencies and commodities. Those take three requests to Yahoo, and the page adds your own stocks itself.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import zip_longest

import yfinance as yf
from fastapi import APIRouter
from yfinance.data import YfData

from backend.common.shared import add_script
from backend.common.yahoo import sound
from backend.market.market import SECTOR_FUNDS
from backend.market.world import QUOTE_URL
from backend.news.upcoming import remember
from backend.portfolio.performance import MARKET_TIME

KEEP_SECONDS = 150    # the page asks again every 3 minutes
INDEX = "^GSPC"       # its trading hours are those of US stocks, with holidays and half days
# Yahoo's name -> (name on the page, the tab with more about it, digits)
ITEMS = {INDEX: ("S&P 500", "market", 2), "^IXIC": ("Nasdaq", "market", 2), "^GSPTSE": ("TSX", "market", 2),
         "^VIX": ("VIX", "market", 2), "^TNX": ("US 10Y", "bonds", 2), "CAD=X": ("USD/CAD", "currencies", 4),
         "CL=F": ("Oil", "commodities", 2), "GC=F": ("Gold", "commodities", 2),
         "^DJI": ("Dow", "market", 2)}    # a narrow window shows as many as fit, from the first

MORE_SECONDS = 10 * 60
SECTORS = "US sectors"
SHORT = {"Communication Services": "Communication", "Consumer Cyclical": "Cyclical", "Consumer Defensive": "Defensive", "Financial Services": "Financials",
         "Basic Materials": "Materials"}    # so that all of them fit
MORE = {    # name of the group: {the same as in ITEMS}
    SECTORS: {fund: (SHORT.get(name, name), "market", None) for name, fund in SECTOR_FUNDS.items()},
    "World": {"^STOXX": ("STOXX 600", "market", 2), "^FTSE": ("FTSE 100", "market", 2), "^GDAXI": ("DAX", "market", 2), "^N225": ("Nikkei", "market", 2),
              "^HSI": ("Hang Seng", "market", 2), "000001.SS": ("Shanghai", "market", 2), "^RUT": ("Russell 2000", "market", 2)},
    "Also": {"^FVX": ("US 5Y", "bonds", 2), "^TYX": ("US 30Y", "bonds", 2), "EURUSD=X": ("EUR/USD", "currencies", 4), "USDJPY=X": ("USD/JPY", "currencies", 2),
             "BTC-USD": ("Bitcoin", "currencies", 0), "SI=F": ("Silver", "commodities", 2), "HG=F": ("Copper", "commodities", 2), "NG=F": ("Natural gas", "commodities", 2)},
}
YIELDS = {"^TNX", "^FVX", "^TYX"}
MOVERS = 4               # up, and as many down
PREFERRED = re.compile(r"-(P[A-Z]?|UN|WT|RI)$")    # not a company's ordinary shares
LARGE = 50_000_000_000   # dollars. Smaller companies jump every day


def item(symbol, name, tab, digits, price, before, date):
    points = symbol in YIELDS    # a yield is a percentage itself, so its change is in percentage points
    return {"name": name, "tab": tab, "digits": digits, "price": price, "date": date, "yield": points,
            "change": price - before if points else price / before - 1}


def traded_on(quote):
    return f"{datetime.fromtimestamp(quote['regularMarketTime'], MARKET_TIME):%Y-%m-%d}"


def fetch_more():
    """The groups of MORE, with one request for all of them."""
    symbols = [s for group in MORE.values() for s in group]
    reply = YfData().get_raw_json(QUOTE_URL, params={"symbols": ",".join(symbols)})
    quotes = {q["symbol"]: q for q in reply["quoteResponse"]["result"]
              if q.get("regularMarketPrice") and q.get("regularMarketPreviousClose") and q.get("regularMarketTime")}
    groups = []
    for name, wanted in MORE.items():
        items = [item(s, *about, quotes[s]["regularMarketPrice"], quotes[s]["regularMarketPreviousClose"], traded_on(quotes[s]))
                 for s, about in wanted.items() if s in quotes]
        groups.append({"name": name, "items": sorted(items, key=lambda i: -abs(i["change"])) if name == SECTORS else items})
    if not any(g["items"] for g in groups):
        raise ValueError("no prices")
    return groups


def fetch_movers():
    """The large US companies that rose and fell the most, as one group."""
    large = yf.EquityQuery("and", [yf.EquityQuery("eq", ["region", "us"]), yf.EquityQuery("is-in", ["exchange", "NMS", "NYQ"]),
                                   yf.EquityQuery("gt", ["intradaymarketcap", LARGE])])
    rows = {}
    for up in (True, False):
        listed = yf.screen(large, sortField="percentchange", sortAsc=not up, size=MOVERS * 4)["quotes"]
        for q in [q for q in listed if not PREFERRED.search(q["symbol"])][:MOVERS]:
            move = q.get("regularMarketChangePercent")
            if move and (move > 0) == up and q.get("regularMarketPrice") and q.get("regularMarketTime"):
                rows[q["symbol"]] = {"name": q["symbol"], "symbol": q["symbol"], "company": q.get("shortName") or q["symbol"], "digits": 2, "price": q["regularMarketPrice"],
                                     "date": traded_on(q), "yield": False, "change": move / 100}
    if not rows:
        raise ValueError("no prices")
    # A rise and a fall in turn, the biggest first, because a narrow window only shows the first ones
    rises, falls = [sorted((r for r in rows.values() if (r["change"] > 0) == up), key=lambda r: -abs(r["change"])) for up in (True, False)]
    return {"name": "Big moves", "items": [r for pair in zip_longest(rises, falls) for r in pair if r]}


def fetch(symbol):
    ticker = yf.Ticker(symbol)
    data = sound(ticker.history(period="5d", auto_adjust=False), ["Close"], symbol)
    if len(data) < 2:
        raise ValueError("no prices")
    hours = (ticker.history_metadata.get("currentTradingPeriod") or {}).get("regular") or {}
    return {"price": float(data.Close.iloc[-1]), "before": float(data.Close.iloc[-2]), "date": f"{data.index[-1]:%Y-%m-%d}",
            "hours": [seconds(hours["start"]), seconds(hours["end"])] if "start" in hours and "end" in hours else None}


def seconds(moment):
    """Yahoo's time as seconds. yfinance gives some versions of it as a number and others as a date."""
    return float(moment.timestamp() if hasattr(moment, "timestamp") else moment)


def session(hours, now):
    """Whether US stocks trade now, and when that changes, or None for what Yahoo hasn't said."""
    if not hours:
        return {"open": None, "until": None}
    start, end = hours
    return {"open": start <= now < end, "until": start if now < start else end if now < end else None}


def tape_router():
    router = APIRouter()
    add_script(router, "common/terminal.js")
    add_script(router, "common/quick.js")

    @router.get("/api/tape")
    def tape():
        with ThreadPoolExecutor(len(ITEMS)) as pool:
            found = dict(zip(ITEMS, pool.map(lambda s: remember(("tape", s), lambda: fetch(s), KEEP_SECONDS)[0], ITEMS)))
        items = []
        for symbol, (name, tab, digits) in ITEMS.items():
            if f := found[symbol]:
                items.append(item(symbol, name, tab, digits, f["price"], f["before"], f["date"]))
        return {"items": items, **session((found[INDEX] or {}).get("hours"), time.time())}

    @router.get("/api/tape/more")
    def more():
        movers, groups = remember(("tape", "movers"), fetch_movers, MORE_SECONDS)[0], remember(("tape", "more"), fetch_more, MORE_SECONDS)[0]
        return {"groups": [g for g in [movers, *(groups or [])] if g and g["items"]]}

    return router
