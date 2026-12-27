"""Where the latest prices come from: when each was made, on which exchange, and how late it can be.

Yahoo tells this next to a quote. The page asks for it once it has your stocks, so the prices themselves never wait for it.
"""
import logging
import time
from contextlib import closing
from datetime import datetime

import yfinance as yf
from fastapi import APIRouter, HTTPException

from backend.common.shared import TICKER, add_script, num
from backend.common.yahoo import Together
from backend.portfolio.performance import MARKET_TIME
from backend.trade.extended_hours import QUOTES
from backend.trails import DELAYED, MISSING, PRICE, YAHOO, detail, figure
from backend.trails.company import glance

LATE = 5 * 60          # seconds. In market hours, a price older than this gets a mark
MOST = 100

log = logging.getLogger("uvicorn.error")
quotes = Together(60)


def fetch(symbols):
    """{symbol: {"at", "exchange", "delay", "real_time", "open"}}. Without the ones Yahoo doesn't know."""
    reply = yf.data.YfData().get_raw_json(QUOTES, params={"symbols": ",".join(symbols)})
    return {q["symbol"]: {"at": num(q.get("regularMarketTime")), "exchange": q.get("fullExchangeName") or "", "delay": num(q.get("exchangeDataDelayedBy")),
                          "real_time": "Real Time" in (q.get("quoteSourceName") or ""), "open": q.get("marketState") == "REGULAR"}
            for q in reply["quoteResponse"]["result"]}


def clock_time(seconds):
    at = datetime.fromtimestamp(seconds, MARKET_TIME)
    return f"{at:%b} {at.day}, {at:%H:%M} New York"


def how_late(q):
    """One sentence on how late a price can be."""
    if not q["open"]:
        return "The market is closed, so this is the price of its last trade in market hours."
    if q["real_time"]:
        return "Yahoo calls this a real-time price. The app can be up to 3 minutes behind, because it asks again that often."
    if q["delay"]:
        return f"Yahoo gets prices of this exchange about {q['delay']:.0f} minutes late, and the app asks again every 3 minutes."
    return "Yahoo calls this price delayed, without saying by how much. The app asks again every 3 minutes."


def price_row(q, now):
    if q is None or not q["at"]:
        return detail(mark=MISSING, why="Yahoo didn't say when this price was made.")
    old = q["open"] and now - q["at"] > LATE
    return detail([("Last trade", clock_time(q["at"]), "text", PRICE, q["exchange"], None)], source=f"{q['exchange']}, through {YAHOO}" if q["exchange"] else YAHOO,
                  mark=DELAYED if old else None, why=f"This price is {(now - q['at']) / 60:.0f} minutes old." if old else "", notes=[how_late(q)])


def price_trail(symbols, found, now):
    rows = {s: price_row(found.get(s), now) for s in symbols}
    gone = "Without a price from Yahoo, the stock shows a message instead of a number. A price of zero or below is left out as a mistake."
    changed = {s: {k: v for k, v in r.items() if k != "inputs"} for s, r in rows.items()}
    return [
        figure("Price", "The last trade in market hours, or the closing price", kind=PRICE, source=YAHOO, missing=gone, rows=rows),
        figure("Change", "Latest price − closing price of the trading day before", source=YAHOO, rows=changed, notes=["Not adjusted for dividends."],
               missing="With fewer than two days of prices, it shows n/a."),
        figure("Change %", "Change ÷ closing price of the trading day before", source=YAHOO, rows=changed, missing="With fewer than two days of prices, it shows n/a."),
        figure("Past month", "Closing prices of the past month", kind=PRICE, source=YAHOO), *glance(),
    ]


def sources_router(connect):
    """connect: app.py's, passed in because app.py imports this file."""
    router = APIRouter()
    add_script(router, "common/sources.js")

    @router.get("/api/sources/prices")
    def prices(chart: str = ""):
        """For the stocks you have traded and watch, and the one on the chart."""
        with closing(connect()) as con:
            own = [s for (s,) in con.execute("SELECT symbol FROM watchlist UNION SELECT symbol FROM trades")]
        symbols = tuple(dict.fromkeys([*([chart] if TICKER.fullmatch(chart) else []), *own]))[:MOST]
        if not symbols:
            return {"trail": []}
        try:
            found = quotes.get(symbols, lambda: fetch(symbols))
        except Exception as e:
            log.warning("Yahoo didn't say where its prices are from: %s", e)
            raise HTTPException(502, "Yahoo didn't say where its prices are from, try again shortly")
        return {"trail": price_trail(symbols, found, time.time())}

    return router
