"""A few figures of each stock you hold or watch, for the small tables that your_stocks.js puts where a section is still empty."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime

from fastapi import APIRouter, HTTPException

from backend.common import currencies
from backend.common.shared import add_script, num
from backend.news.upcoming import fetch_calendar, next_earnings, remember
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.risk.metrics import volatility
from backend.trade.stock import company, details

MOST = 12               # one or two requests to Yahoo for each
KEEP_SECONDS = 15 * 60
FEWEST_DAYS = 60        # of prices, to say how much a stock swings
MONTH = 21              # trading days

# What stock.py calls a figure -> its name here
FACTS = {"Market value": "value", "P/E": "pe", "Forward P/E": "forward_pe", "Price to book": "book", "Gross margin": "gross", "Profit margin": "margin",
         "Sales growth": "growth", "Debt to equity": "debt", "Dividend yield": "yield", "Payout ratio": "payout", "Price change": "year",
         "Yearly fee": "fee", "Yield": "income"}


def look_up(symbol, history):
    """Everything known about one stock. A figure that is missing or doesn't suit the stock is None."""
    data = history(symbol, "1y", adjust=False)
    found = details(symbol, data)
    facts = {f["name"]: f["value"] for g in found["groups"] for f in g["facts"]}
    moves = data.Close.pct_change().dropna()
    info = company(symbol) or {}
    report = None
    if not found["fund"]:
        dates, _ = remember(("calendar", symbol), lambda: fetch_calendar(symbol))
        report = next_earnings(dates or {}, datetime.now(MARKET_TIME).date())
    return {
        "symbol": symbol, "fund": found["fund"], "currency": currencies.currency_of(symbol), "price": found["price"], "day": found["percent"],
        **{key: facts.get(name) for name, key in FACTS.items()},
        "swings": volatility(moves) if len(moves) >= FEWEST_DAYS else None,
        "month_swings": volatility(moves.iloc[-MONTH:]) if len(moves) >= MONTH else None,
        "short": num(info.get("shortPercentOfFloat")), "short_days": num(info.get("shortRatio")), "report": report,
    }


def your_stocks_router(connect, portfolio, history):
    """history(symbol, period, adjust=False) downloads daily prices."""
    router = APIRouter()

    add_script(router, "research/your_stocks.js")

    @router.get("/api/your-stocks")
    def listing():
        """The largest holdings first, then the watchlist. A stock that Yahoo doesn't answer for is left out."""
        with closing(connect()) as con:
            watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
        try:
            held = [h["symbol"] for h in sorted(portfolio()["holdings"], key=lambda h: -h["value"])]
        except HTTPException:
            held = []    # the watchlist is still worth showing
        symbols = list(dict.fromkeys([*held, *watched]))[:MOST]
        with ThreadPoolExecutor(4) as pool:
            found = pool.map(lambda s: remember(("your stocks", s), lambda: look_up(s, history), KEEP_SECONDS)[0], symbols)
            return [{**row, "held": row["symbol"] in held} for row in found if row]

    return router
