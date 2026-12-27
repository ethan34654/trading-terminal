"""Who owns a company: institutions, funds and insiders, and how that changes from quarter to quarter.

Yahoo only has the latest reports. So the app saves them for the stocks you trade, watch or look up here, and builds up a history.
"""
import logging
import threading
import time
from contextlib import asynccontextmanager, closing

import yfinance as yf
from fastapi import APIRouter, HTTPException

from backend.common.shared import num, records, words
from backend.news.upcoming import remember
from backend.trails import company as how, traced

from .common import day, head, open_company

CHECK_SECONDS = 24 * 3600
SAVE_SECONDS = 7 * 24 * 3600    # between saves of one stock. Institutions report once a quarter.
MAX_SAVED = 60                  # stocks saved without being opened
QUARTERS = 8                    # in the history


def fetch(symbol):
    ticker = yf.Ticker(symbol)    # all of these come from one request
    major = ticker.major_holders
    found = {"major": {} if major is None or major.empty else {k: num(v) for k, v in major["Value"].items()},
             "institutions": holders(records(ticker.institutional_holders)), "funds": holders(records(ticker.mutualfund_holders)),
             "insiders": insiders(records(ticker.insider_roster_holders)), "half_year": half_year(records(ticker.insider_purchases))}
    if not any(found.values()):
        raise ValueError("no owners")
    return found


def holders(rows):
    """change: how the number of shares changed since the owner's previous report, as a fraction."""
    found = [{"name": words(r.get("Holder")), "reported": day(r.get("Date Reported")), "percent": num(r.get("pctHeld")),
              "shares": num(r.get("Shares")), "value": num(r.get("Value")), "change": num(r.get("pctChange"))} for r in rows]
    return [f for f in found if f["name"] and f["reported"] and f["shares"]]


def insiders(rows):
    found = []
    for r in rows:
        direct, indirect = num(r.get("Shares Owned Directly")), num(r.get("Shares Owned Indirectly"))
        if words(r.get("Name")):
            found.append({"name": words(r["Name"]).title(), "role": words(r.get("Position")), "last": words(r.get("Most Recent Transaction")),
                          "date": day(r.get("Latest Transaction Date")), "shares": None if direct is None and indirect is None else (direct or 0) + (indirect or 0)})
    return sorted(found, key=lambda f: -(f["shares"] or 0))


def half_year(rows):
    """Shares insiders got and sold in the past 6 months."""
    named = {}
    for r in rows:
        label = next((v for k, v in r.items() if str(k).startswith("Insider Purchases")), None)
        named[label] = {"shares": num(r.get("Shares")), "trades": num(r.get("Trans"))}
    got, sold = named.get("Purchases"), named.get("Sales")
    return {"got": got, "sold": sold} if got and sold and (got["trades"] or sold["trades"]) else None


def latest_quarter(found):
    """The quarter most of the largest institutions have reported for, as text."""
    dates = [h["reported"] for h in found["institutions"]]
    return max(set(dates), key=lambda d: (dates.count(d), d)) if dates else None


class Ownership:
    def __init__(self, connect):
        self.connect_trades = connect
        self.stopping = threading.Event()
        self.router = APIRouter(lifespan=self.lifespan)
        self.router.add_api_route("/api/company/{symbol}/ownership", traced(how.ownership)(self.report), methods=["GET"])

    def connect(self):
        con = self.connect_trades()
        # One row for each owner and quarter. holder '' is the total, where percent is all institutions and insiders their own part.
        # Percentages rather than shares, because a stock split doesn't change them.
        con.execute("CREATE TABLE IF NOT EXISTS ownership_history (symbol TEXT, reported TEXT, holder TEXT, percent REAL, insiders REAL, institutions REAL,"
                    "saved REAL, PRIMARY KEY (symbol, reported, holder))")
        return con

    def save(self, con, symbol, found):
        quarter, major, now = latest_quarter(found), found["major"], time.time()
        rows = [(symbol, h["reported"], h["name"], h["percent"], None, None, now) for h in found["institutions"] if h["percent"] is not None]
        if quarter and major.get("institutionsPercentHeld") is not None:
            rows.append((symbol, quarter, "", major["institutionsPercentHeld"], major.get("insidersPercentHeld"), major.get("institutionsCount"), now))
        con.execute("BEGIN IMMEDIATE")
        con.executemany("INSERT OR REPLACE INTO ownership_history VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        con.execute("COMMIT")

    def history(self, con, symbol):
        """{totals: [...], owners: {name: {quarter: percent}}}, quarters oldest first."""
        totals = [dict(zip(("reported", "percent", "insiders", "institutions"), r)) for r in con.execute(
            "SELECT reported, percent, insiders, institutions FROM ownership_history WHERE symbol = ? AND holder = '' ORDER BY reported DESC LIMIT ?",
            (symbol, QUARTERS))][::-1]
        owners = {}
        for name, reported, percent in con.execute("SELECT holder, reported, percent FROM ownership_history WHERE symbol = ? AND holder != ''", (symbol,)):
            owners.setdefault(name, {})[reported] = percent
        return {"totals": totals, "owners": owners}

    # -------------------------------------------------------------- saving in the background
    def save_all(self):
        with closing(self.connect()) as con:
            symbols = [s for (s,) in con.execute(
                "SELECT symbol FROM (SELECT symbol FROM watchlist UNION SELECT symbol FROM trades UNION SELECT symbol FROM ownership_history) "
                "WHERE symbol NOT IN (SELECT symbol FROM ownership_history WHERE saved > ?) LIMIT ?", (time.time() - SAVE_SECONDS, MAX_SAVED))]
        for symbol in symbols:
            if self.stopping.wait(2):    # spread out, so that the page's own requests come first
                return
            found, _ = remember(("owners", symbol), lambda: fetch(symbol))
            if found:
                with closing(self.connect()) as con:
                    self.save(con, symbol, found)

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping.clear()
        threading.Thread(target=self.watch, daemon=True).start()
        yield
        self.stopping.set()

    def watch(self):
        wait = 180
        while not self.stopping.wait(wait):
            wait = CHECK_SECONDS
            try:
                self.save_all()
            except Exception:
                logging.getLogger("uvicorn.error").exception("Saving the ownership figures failed")

    # -------------------------------------------------------------- page
    def report(self, symbol: str):
        symbol, info = open_company(symbol)
        found, checked = remember(("owners", symbol), lambda: fetch(symbol))
        if found is None:
            raise HTTPException(502, f"Yahoo has no ownership data for {symbol} right now. Check the ticker, or try again in 15 minutes.")
        with closing(self.connect()) as con:
            self.save(con, symbol, found)
            history = self.history(con, symbol)
        major = found["major"]
        return {**head(symbol, info, "Yahoo Finance, from reports to the SEC", checked), "quarter": latest_quarter(found),
                "institutions_percent": major.get("institutionsPercentHeld"), "insiders_percent": major.get("insidersPercentHeld"),
                "institutions_count": major.get("institutionsCount"), "institutions": found["institutions"], "funds": found["funds"],
                "insiders": found["insiders"], "half_year": found["half_year"], "history": history}
