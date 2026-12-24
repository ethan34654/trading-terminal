"""The thin bar above everything: indexes, the 10-year yield, a currency, oil and gold, and whether the US market is open."""
import time
from concurrent.futures import ThreadPoolExecutor

import yfinance as yf
from fastapi import APIRouter

from shared import add_script
from upcoming import remember
from yahoo import sound

KEEP_SECONDS = 150    # the page asks again every 3 minutes
INDEX = "^GSPC"       # its trading hours are those of US stocks, with holidays and half days
# Yahoo's name -> (name on the page, the tab with more about it, digits)
ITEMS = {INDEX: ("S&P 500", "market", 2), "^IXIC": ("Nasdaq", "market", 2), "^GSPTSE": ("TSX", "market", 2),
         "^VIX": ("VIX", "market", 2), "^TNX": ("US 10Y", "bonds", 2), "CAD=X": ("USD/CAD", "currencies", 4),
         "CL=F": ("Oil", "commodities", 2), "GC=F": ("Gold", "commodities", 2),
         "^DJI": ("Dow", "market", 2)}    # a narrow window shows as many as fit, from the first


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
    add_script(router, "terminal.js")

    @router.get("/api/tape")
    def tape():
        with ThreadPoolExecutor(len(ITEMS)) as pool:
            found = dict(zip(ITEMS, pool.map(lambda s: remember(("tape", s), lambda: fetch(s), KEEP_SECONDS)[0], ITEMS)))
        items = []
        for symbol, (name, tab, digits) in ITEMS.items():
            if f := found[symbol]:
                # A yield is a percentage itself, so its change is in percentage points
                points = symbol == "^TNX"
                items.append({"name": name, "tab": tab, "digits": digits, "price": f["price"], "date": f["date"], "yield": points,
                              "change": f["price"] - f["before"] if points else f["price"] / f["before"] - 1})
        return {"items": items, **session((found[INDEX] or {}).get("hours"), time.time())}

    return router
