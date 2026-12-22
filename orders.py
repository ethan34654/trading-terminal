"""Limit and stop orders: paper orders that wait until the market reaches a price.

A background thread checks once a minute while the app runs, so no browser tab has to be open. It reads Yahoo's
one-minute prices and only fills an order at a price from a minute that began after the order was placed. Prices
that arrive late are still judged by the time they happened, so a delay can't fill an order on an old price.
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from math import log
from pathlib import Path

import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from performance import MARKET_TIME, fetch_from
from splits import in_todays_shares

CHECK_SECONDS = 60
ASLEEP_SECONDS = 5 * 60         # a longer gap between checks means the computer was asleep
SETTLE_SECONDS = 15 * 60        # how often to look for splits when nothing else happens
SPLIT_WAIT_SECONDS = 60 * 60    # how long a price jump waits for Yahoo to report a split
SPLIT_JUMP = 1.2
OPENS, CLOSES = 9 * 60 + 30, 16 * 60    # New York time, in minutes
LATE_MINUTES = 30               # keep checking after the close, for prices that arrive late
WAITING_LIMIT = 20
RECENT_ORDERS = 20

COLUMNS = ("id", "placed", "symbol", "side", "kind", "qty", "price", "status", "since", "basis", "closed", "fill", "note")


class NewOrder(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    kind: str = Field(pattern="^(limit|stop)$")
    qty: int = Field(gt=0, le=1000000)
    price: float = Field(gt=0, le=1000000)


def market_minute(when):
    """Minutes since midnight in New York, or None on a weekend. Yahoo has no new prices on holidays."""
    ny = datetime.fromtimestamp(when, MARKET_TIME)
    return None if ny.weekday() > 4 else ny.hour * 60 + ny.minute


def is_open(when, late=0):
    minute = market_minute(when)
    return minute is not None and OPENS <= minute < CLOSES + late


def opening(day):
    """When the market opens on a date such as 2026-12-22, in seconds."""
    return (datetime.fromisoformat(day).replace(tzinfo=MARKET_TIME) + timedelta(minutes=OPENS)).timestamp()


def minute_prices(symbol):
    """The latest trading day as (start of the minute, open, high, low), regular market hours only."""
    data = yf.Ticker(symbol).history(period="1d", interval="1m", auto_adjust=False)
    if data.empty:
        raise ValueError(f"No minute prices for {symbol}")
    data = data.dropna(subset=["Open", "High", "Low"])
    return [(t.timestamp(), float(r.Open), float(r.High), float(r.Low)) for t, r in data.iterrows() if is_open(t.timestamp())]


def first_hit(order, bars):
    """The first (time, reached after the open of that minute, price) that fills the order, or None.

    A minute that opens past the order's price fills at that open, which is what the market offered.
    Otherwise the order fills at its own price, if the minute traded there.
    """
    falling = (order["side"] == "buy") == (order["kind"] == "limit")    # filled by a price at or below the order's
    want = order["price"]
    for start, first, high, low in bars:
        if start < order["since"]:
            continue
        if first <= want if falling else first >= want:
            return start, False, first
        if low <= want if falling else high >= want:
            return start, True, want
    return None


class OrderBook:
    def __init__(self, connect, clean, closes_and_splits, saved_trades, replay):
        self.connect_trades = connect
        self.clean = clean
        self.closes_and_splits = closes_and_splits
        self.saved_trades = saved_trades
        self.replay = replay
        self.stopping = threading.Event()
        self.checked = None       # when the last check finished
        self.newest = None        # the time of the newest price seen, which shows delays and holidays
        self.problem = ""         # why the last check failed, if it did
        self.symbol_notes = {}    # {symbol: why its orders can't be judged right now}
        self.settled = 0
        self.settled_trade = None
        self.router = APIRouter(lifespan=self.lifespan)
        self.router.add_api_route("/orders.js", self.script, methods=["GET"])
        self.router.add_api_route("/api/orders", self.listing, methods=["GET"])
        self.router.add_api_route("/api/orders", self.place, methods=["POST"])
        self.router.add_api_route("/api/orders/{order_id}", self.cancel, methods=["DELETE"])

    def connect(self):
        con = self.connect_trades()
        # placed, since, basis and closed are in seconds. Fills only use prices from since onward, and
        # qty and price are in the shares of the day of basis.
        con.execute(
            "CREATE TABLE IF NOT EXISTS orders ("
            "id INTEGER PRIMARY KEY, placed REAL, symbol TEXT, side TEXT, kind TEXT, qty INTEGER, price REAL,"
            "status TEXT DEFAULT 'waiting', since REAL, basis REAL, closed REAL, fill REAL, note TEXT DEFAULT '')"
        )
        return con

    def rows(self, con, where, *values):
        found = con.execute(f"SELECT {', '.join(COLUMNS)} FROM orders WHERE {where}", values)
        return [dict(zip(COLUMNS, row)) for row in found]

    # Requests from the page

    def script(self):
        return FileResponse(Path(__file__).parent / "orders.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    def listing(self):
        with closing(self.connect()) as con:
            waiting = self.rows(con, "status = 'waiting' ORDER BY id DESC")
            closed = self.rows(con, "status != 'waiting' ORDER BY closed DESC, id DESC LIMIT ?", RECENT_ORDERS)
        for order in waiting:
            order["note"] = self.symbol_notes.get(order["symbol"]) or order["note"]
        return {"waiting": waiting, "closed": closed, "checked": self.checked, "newest": self.newest,
                "problem": self.problem, "open": is_open(time.time())}

    def place(self, order: NewOrder):
        symbol = self.clean(order.symbol)
        with closing(self.connect()) as con:
            trades = self.saved_trades(con)
        now = time.time()
        today = datetime.fromtimestamp(now, MARKET_TIME).date().isoformat()
        closes, splits = self.closes_and_splits(sorted({symbol, *(t[1] for t in trades)}),
                                                fetch_from(trades[0][0] if trades else today))
        if not closes[symbol]:
            raise HTTPException(404, f"No data for {symbol}")
        if now < opening(today) and any(day == today for day, _ in splits[symbol]):
            # Until the open it isn't certain whether Yahoo's price is from before or after the split
            raise HTTPException(400, f"{symbol} splits its shares today. Place the order after the market opens at 9:30 AM New York time.")
        latest = closes[symbol][-1][1]
        if order.kind == "stop" and order.side == "sell" and order.price >= latest:
            raise HTTPException(400, f"A stop to sell must be below the latest price, ${latest:,.2f}. To sell at a higher price, use a limit.")
        if order.kind == "stop" and order.side == "buy" and order.price <= latest:
            raise HTTPException(400, f"A stop to buy must be above the latest price, ${latest:,.2f}. To buy at a lower price, use a limit.")
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT COUNT(*) FROM orders WHERE status = 'waiting'").fetchone()[0] >= WAITING_LIMIT:
                raise HTTPException(400, f"Up to {WAITING_LIMIT} orders can wait at once. Cancel one first.")
            cash, held = self.account(con, splits, closes)
            if order.side == "buy" and order.qty * order.price > cash:
                raise HTTPException(400, "Not enough cash")
            if order.side == "sell" and order.qty > held.get(symbol, 0):
                raise HTTPException(400, "Not enough shares")
            now = time.time()
            order_id = con.execute(
                "INSERT INTO orders (placed, symbol, side, kind, qty, price, since, basis) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (now, symbol, order.side, order.kind, order.qty, order.price, now, now)).lastrowid
            con.execute("COMMIT")
        return {"id": order_id, "symbol": symbol, "side": order.side, "kind": order.kind, "qty": order.qty, "price": order.price}

    def cancel(self, order_id: int):
        with closing(self.connect()) as con:
            changed = con.execute("UPDATE orders SET status = 'cancelled', closed = ?, note = 'You cancelled it' "
                                  "WHERE id = ? AND status = 'waiting'", (time.time(), order_id)).rowcount
        if not changed:
            raise HTTPException(409, "That order isn't waiting anymore")
        return {"id": order_id}

    # The background check

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping.clear()
        threading.Thread(target=self.run, daemon=True).start()
        yield
        self.stopping.set()

    def run(self):
        last = 0
        while not self.stopping.is_set():
            now = time.time()
            try:
                if now - last > ASLEEP_SECONDS:
                    self.skip_missed(now)
                last = now
                self.check(now)
                self.problem = ""
                self.checked = time.time()
            except HTTPException as e:
                self.problem = e.detail
            except Exception:
                logging.getLogger("uvicorn.error").exception("Checking the waiting orders failed")
                self.problem = "Something went wrong. The terminal window has the details."
            self.stopping.wait(CHECK_SECONDS)

    def skip_missed(self, now):
        """Orders only work while the app runs, so prices from before now no longer count."""
        with closing(self.connect()) as con:
            con.execute("UPDATE orders SET since = MAX(since, ?) WHERE status = 'waiting'", (now,))

    def check(self, now):
        with closing(self.connect()) as con:
            waiting = self.rows(con, "status = 'waiting'")
            last_trade = con.execute("SELECT MAX(id) FROM trades").fetchone()[0]
        self.symbol_notes = {s: n for s, n in self.symbol_notes.items() if any(o["symbol"] == s for o in waiting)}
        if not waiting:
            return
        bars = {}
        if is_open(now, LATE_MINUTES):
            symbols = sorted({o["symbol"] for o in waiting})
            with ThreadPoolExecutor(8) as pool:
                bars = dict(zip(symbols, pool.map(self.prices_or_none, symbols)))
            self.symbol_notes = {s: "Prices unavailable, trying again every minute" for s, rows in bars.items() if rows is None}
            self.newest = max((rows[-1][0] for rows in bars.values() if rows), default=self.newest)
        hit = any(first_hit(o, bars.get(o["symbol"]) or ()) for o in waiting)
        if hit or last_trade != self.settled_trade or (bars and now - self.settled >= SETTLE_SECONDS):
            self.settle(waiting, bars, now)

    def prices_or_none(self, symbol):
        try:
            return minute_prices(symbol)
        except Exception:
            return None

    def account(self, con, splits, closes):
        """Cash and shares held, in today's shares."""
        cash, _, positions = self.replay(in_todays_shares(self.saved_trades(con), splits, closes)[0])
        return cash, {symbol: qty for symbol, (qty, _) in positions.items()}

    def settle(self, waiting, bars, now):
        """Adjusts orders for splits, fills the ones that reached their price, and drops sells without shares."""
        with closing(self.connect()) as con:
            trades = self.saved_trades(con)
        first = min([t[0] for t in trades[:1]] + [datetime.fromtimestamp(o["basis"], MARKET_TIME).date().isoformat() for o in waiting])
        closes, splits = self.closes_and_splits(sorted({t[1] for t in trades} | {o["symbol"] for o in waiting}), fetch_from(first))

        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")    # nothing else can trade, or cancel an order, until this is saved
            # Orders placed during the download may be for stocks that it didn't include, so they wait for the next check
            waiting = [o for o in self.rows(con, "status = 'waiting'") if closes.get(o["symbol"])]
            waiting = [o for o in waiting if self.adjust_for_splits(con, o, splits[o["symbol"]], now)]

            hits = []
            for order in waiting:
                hit = first_hit(order, bars.get(order["symbol"]) or ())
                if hit and self.may_be_split(hit, closes[order["symbol"]], now):
                    self.symbol_notes[order["symbol"]] = "The price jumped, so this waits up to an hour in case the stock split"
                elif hit:
                    hits.append((hit, order))
            # Oldest price first. If one minute reached both a stop and a limit, nobody knows which came first,
            # so the stop goes first, which is the more careful guess.
            hits.sort(key=lambda h: (h[0][0], h[0][1], h[1]["kind"] == "limit", h[1]["id"]))
            for (when, _, price), order in hits:
                self.fill(con, order, when, price, splits, closes, now)

            _, held = self.account(con, splits, closes)
            for order in self.rows(con, "status = 'waiting' AND side = 'sell'"):
                # Before the open on the day of a split, the shares are restated already but the order isn't
                ahead = any(opening(day) > now for day, _ in splits.get(order["symbol"], ()))
                if closes.get(order["symbol"]) and not ahead and order["qty"] > held.get(order["symbol"], 0):
                    self.close(con, order, now, "You no longer had enough shares")
            last_trade = con.execute("SELECT MAX(id) FROM trades").fetchone()[0]
            con.execute("COMMIT")
        self.settled, self.settled_trade = now, last_trade

    def may_be_split(self, hit, closes, now):
        """Whether the price jumped since the previous close, and Yahoo may still have to report a split."""
        day = datetime.fromtimestamp(hit[0], MARKET_TIME).date().isoformat()
        before = [close for d, close in closes if d < day]
        return bool(before) and abs(log(hit[2] / before[-1])) > log(SPLIT_JUMP) and now - hit[0] < SPLIT_WAIT_SECONDS

    def adjust_for_splits(self, con, order, splits, now):
        """Restates the order in the shares after each split since it was placed. False if nothing is left of it."""
        for day, ratio in splits:
            begins = opening(day)
            if begins <= order["basis"] or begins > now:
                continue
            ratio = Fraction(ratio).limit_denominator(10000)
            order["qty"] = int(order["qty"] * ratio)    # whole shares, as holdings are after a split
            order["price"] /= float(ratio)
            order["basis"] = begins
            order["since"] = max(order["since"], begins)
            order["note"] = f"Adjusted for the {ratio.numerator}-for-{ratio.denominator} split on {day}"
            if not order["qty"]:
                self.close(con, order, now, f"The {ratio.numerator}-for-{ratio.denominator} split on {day} left less than one share")
                return False
            con.execute("UPDATE orders SET qty = ?, price = ?, basis = ?, since = ?, note = ? WHERE id = ?",
                        (order["qty"], order["price"], order["basis"], order["since"], order["note"], order["id"]))
        return True

    def fill(self, con, order, when, price, splits, closes, now):
        cash, held = self.account(con, splits, closes)
        if order["side"] == "buy" and order["qty"] * price > cash:
            return self.close(con, order, now, f"Not enough cash when the price reached ${price:,.2f}")
        if order["side"] == "sell" and order["qty"] > held.get(order["symbol"], 0):
            return self.close(con, order, now, "You no longer had enough shares")
        # The trade gets the time of its price. If you traded since, it gets that time, because trades are kept in order.
        ts = datetime.fromtimestamp(when, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        latest = con.execute("SELECT MAX(ts) FROM trades").fetchone()[0]
        con.execute("INSERT INTO trades (ts, symbol, side, qty, price) VALUES (?, ?, ?, ?, ?)",
                    (max(ts, latest or ts), order["symbol"], order["side"], order["qty"], price))
        con.execute("UPDATE orders SET status = 'filled', closed = ?, fill = ? WHERE id = ?", (when, price, order["id"]))

    def close(self, con, order, now, note):
        con.execute("UPDATE orders SET status = 'cancelled', closed = ?, note = ? WHERE id = ?", (now, note, order["id"]))
