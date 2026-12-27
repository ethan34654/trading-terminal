"""Trading journal: why you made each trade, and how each buy turned out.

Notes are kept in their own table in trades.db, by trade id, and nothing here changes a trade. A note is always
added to a trade that is already saved, so writing one can't hold up a trade.
"""
import time
from contextlib import closing
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common.shared import add_script
from backend.portfolio.journal_patterns import HISTORY_DAYS, INDEX, matched, patterns, shift
from backend.portfolio.performance import MARKET_TIME, fetch_from, trading_date
from backend.portfolio.reinvest import purchases
from backend.portfolio.transactions import has

# A fixed list, so that trades made for the same reason can be compared. The words are saved with each note.
REASONS = {
    "buy": ["Looks cheap", "Price is rising", "Strong company", "News or earnings", "Dividends", "Spread my risk",
            "Stock idea from this app", "Just testing", "Other"],
    "sell": ["Take a profit", "Limit a loss", "My reason to own it changed", "News or earnings", "Need the cash",
             "Spread my risk", "Just testing", "Other"],
}


class Note(BaseModel):
    reason: str = ""
    note: str = Field("", max_length=2000)


def results(trades, splits, closes):
    """{id of each buy: its profit so far}, where a sell uses up the oldest shares first.

    trades: (date, symbol, side, qty, price, id), oldest first. The rest is as in splits.py.
    """
    found = {}
    for lot in matched(trades, splits, closes)[0]:
        rows = closes[lot["symbol"]]
        if lot["left"] and not rows:
            found[lot["id"]] = {"error": "No price"}
            continue
        profit = float(lot["back"] - lot["cost"] + (lot["left"] * rows[-1][1] if lot["left"] else 0))
        state = "sold" if not lot["left"] else "partly sold" if lot["back"] else "still held"
        found[lot["id"]] = {"profit": profit, "cost": float(lot["cost"]), "state": state}
    return found


class Journal:
    def __init__(self, connect, closes_and_splits):
        self.connect_trades = connect
        self.closes_and_splits = closes_and_splits
        self.router = APIRouter()
        add_script(self.router, "portfolio/journal.js")
        add_script(self.router, "portfolio/journal_patterns.js")
        self.router.add_api_route("/api/journal", self.listing, methods=["GET"])
        self.router.add_api_route("/api/journal/results", self.results, methods=["GET"])
        self.router.add_api_route("/api/journal/patterns", self.patterns, methods=["GET"])
        self.router.add_api_route("/api/journal/{trade_id}", self.save, methods=["PUT"])

    def connect(self):
        con = self.connect_trades()
        con.execute("CREATE TABLE IF NOT EXISTS journal (trade_id INTEGER PRIMARY KEY, reason TEXT, note TEXT, updated REAL)")
        return con

    def listing(self):
        """Every trade with its note, newest first. Needs no prices, so notes work when Yahoo doesn't."""
        with closing(self.connect()) as con:
            rows = con.execute("SELECT id, ts, symbol, side, qty, local_price, currency, COALESCE(reason, ''), COALESCE(note, '') "
                               "FROM trades LEFT JOIN journal ON trade_id = id ORDER BY id DESC").fetchall()
        names = ("id", "ts", "symbol", "side", "qty", "price", "currency", "reason", "note")
        return {"trades": [dict(zip(names, row)) for row in rows], "reasons": REASONS}

    def results(self):
        with closing(self.connect()) as con:
            rows = con.execute("SELECT ts, symbol, side, qty, price, id FROM trades ORDER BY id").fetchall()
        if not rows:
            return {}
        trades = [(trading_date(ts), *rest) for ts, *rest in rows]
        closes, splits = self.closes_and_splits(sorted({t[1] for t in trades}), fetch_from(trades[0][0]))
        return results(trades, splits, closes)

    def patterns(self):
        """How your sales went, habits that may cost you money, and your buys by reason. See journal_patterns.py."""
        with closing(self.connect()) as con:
            rows = con.execute("SELECT ts, symbol, side, qty, price, id FROM trades ORDER BY id").fetchall()
            reasons = dict(con.execute("SELECT trade_id, reason FROM journal WHERE reason != ''"))
            automatic = {number for (number,) in con.execute("SELECT trade_id FROM option_trades WHERE trade_id IS NOT NULL")}
            automatic |= purchases(con) if has(con, "reinvested") else set()
        if not rows:
            return {}
        trades = [(trading_date(ts), *rest) for ts, *rest in rows]
        closes, splits = self.closes_and_splits(sorted({INDEX, *(t[1] for t in trades)}), shift(trades[0][0], -HISTORY_DAYS))
        if not closes[INDEX]:
            raise HTTPException(503, "The prices of the S&P 500 are unavailable right now, and your trades are compared with them")
        return patterns(trades, splits, closes, datetime.now(MARKET_TIME).date().isoformat(), automatic, reasons, REASONS["buy"])

    def save(self, trade_id: int, note: Note):
        """Saves the note of a trade, or removes it if there is no reason and no text."""
        text = note.note.strip()
        with closing(self.connect()) as con:
            trade = con.execute("SELECT side FROM trades WHERE id = ?", (trade_id,)).fetchone()
            if not trade:
                raise HTTPException(404, "That trade doesn't exist")
            if note.reason and note.reason not in REASONS[trade[0]]:
                raise HTTPException(400, "Pick a reason from the list")
            if note.reason or text:
                con.execute("INSERT OR REPLACE INTO journal (trade_id, reason, note, updated) VALUES (?, ?, ?, ?)",
                            (trade_id, note.reason, text, time.time()))
            else:
                con.execute("DELETE FROM journal WHERE trade_id = ?", (trade_id,))
        return {"id": trade_id, "reason": note.reason, "note": text}
