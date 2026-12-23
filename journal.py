"""Trading journal: why you made each trade, and how each buy turned out.

Notes are kept in their own table in trades.db, by trade id, and nothing here changes a trade. A note is always
added to a trade that is already saved, so writing one can't hold up a trade.
"""
import time
from collections import deque
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from performance import fetch_from, trading_date
from splits import in_todays_shares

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
    buys = {}
    held = {}    # each stock's buys that aren't fully sold, oldest first
    for _, symbol, side, qty, price, *trade_id in in_todays_shares(trades, splits, closes)[0]:
        lots = held.setdefault(symbol, deque())
        if side == "buy":
            lots.append({"id": trade_id[0], "left": qty, "cost": qty * price, "back": 0})
            buys.setdefault(symbol, []).append(lots[-1])
            continue
        while qty and lots:
            lot = lots[0]
            sold = min(qty, lot["left"])
            lot["left"] -= sold
            lot["back"] += sold * price
            qty -= sold
            if not lot["left"]:
                lots.popleft()
    found = {}
    for symbol, lots in buys.items():
        for lot in lots:
            if lot["left"] and not closes[symbol]:
                found[lot["id"]] = {"error": "No price"}
                continue
            profit = float(lot["back"] - lot["cost"] + (lot["left"] * closes[symbol][-1][1] if lot["left"] else 0))
            state = "sold" if not lot["left"] else "partly sold" if lot["back"] else "still held"
            found[lot["id"]] = {"profit": profit, "cost": float(lot["cost"]), "state": state}
    return found


class Journal:
    def __init__(self, connect, closes_and_splits):
        self.connect_trades = connect
        self.closes_and_splits = closes_and_splits
        self.router = APIRouter()
        self.router.add_api_route("/journal.js", self.script, methods=["GET"])
        self.router.add_api_route("/api/journal", self.listing, methods=["GET"])
        self.router.add_api_route("/api/journal/results", self.results, methods=["GET"])
        self.router.add_api_route("/api/journal/{trade_id}", self.save, methods=["PUT"])

    def connect(self):
        con = self.connect_trades()
        con.execute("CREATE TABLE IF NOT EXISTS journal (trade_id INTEGER PRIMARY KEY, reason TEXT, note TEXT, updated REAL)")
        return con

    def script(self):
        return FileResponse(Path(__file__).parent / "journal.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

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
