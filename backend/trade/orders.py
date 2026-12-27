"""Limit, stop and stop-limit orders: paper orders that wait until the market reaches a price.

A background thread checks once a minute while the app runs, so no browser tab has to be open. It reads Yahoo's
one-minute prices and only fills an order at a price from a minute that began after the order was placed. Prices
that arrive late are still judged by the time they happened, so a delay can't fill an order on an old price.

placed, since, basis and closed are in seconds. Fills only use prices from since onward, and qty and price are in the
shares of the day of basis. Prices are in the stock's own currency, and a fill turns into a trade in the portfolio's.
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from math import log

import yfinance as yf
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common import currencies
from backend.common.currencies import money
from backend.common.shared import add_script
from backend.common.yahoo import without_spikes
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME, fetch_from
from backend.portfolio.reinvest import purchases

CHECK_SECONDS = 60
ASLEEP_SECONDS = 5 * 60         # a longer gap between checks means the computer was asleep
SETTLE_SECONDS = 15 * 60        # how often to look for splits when nothing else happens
SPLIT_WAIT_SECONDS = 60 * 60    # how long a price jump waits for Yahoo to report a split
SPLIT_JUMP = 1.2
OPENS, CLOSES = 9 * 60 + 30, 16 * 60    # New York time, in minutes
LATE_MINUTES = 30               # keep checking after the close, for prices that arrive late
WAITING_LIMIT = 20
CLOSED_ORDERS = 100             # filled and cancelled ones on the page, each

COLUMNS = ("id", "placed", "symbol", "side", "kind", "qty", "price", "status", "since", "basis", "closed", "fill", "note",
           "limit_price", "triggered", "trade_id", "currency")


class NewOrder(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    kind: str = Field(pattern="^(limit|stop|stop-limit)$")
    qty: int = Field(gt=0, le=1000000)
    price: float = Field(gt=0, le=1000000)
    limit_price: float | None = Field(None, gt=0, le=1000000)    # only for a stop-limit, whose price is the stop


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
    """The latest trading day as (start of the minute, open, high, low), regular market hours only and without impossible prices."""
    data = yf.Ticker(symbol).history(period="1d", interval="1m", auto_adjust=False)
    if data.empty:
        raise ValueError(f"No minute prices for {symbol}")
    data = data.dropna(subset=["Open", "High", "Low"])
    data = data[(data[["Open", "High", "Low"]] > 0).all(axis=1)]
    return without_spikes([(t.timestamp(), float(r.Open), float(r.High), float(r.Low)) for t, r in data.iterrows() if is_open(t.timestamp())])


def reached(bars, since, want, falling):
    """The first (time, reached after the open of that minute, price) at or past the wanted price, or None.

    A minute that opens past it counts at that open, which is what the market offered. Otherwise it counts at the
    wanted price, if the minute traded there. falling: whether lower prices are past it, rather than higher ones.
    """
    for start, first, high, low in bars:
        if start < since:
            continue
        if first <= want if falling else first >= want:
            return start, False, first
        if low <= want if falling else high >= want:
            return start, True, want
    return None


def stop_hit(order, bars):
    """When a stop-limit reaches its stop, in the form of reached(). None for other orders, and once it has."""
    if order["kind"] == "stop-limit" and not order["triggered"]:
        return reached(bars, order["since"], order["price"], order["side"] == "sell")


def first_hit(order, bars):
    """What fills the order first, in the form of reached(), or None.

    A stop-limit turns into a limit order at its stop. Its limit is never better than its stop, so it fills right there,
    unless a minute opened past the limit too. Then it waits for the price to come back, from that open onward.
    """
    buying = order["side"] == "buy"
    if order["kind"] == "stop":
        return reached(bars, order["since"], order["price"], not buying)
    if order["kind"] == "limit":
        return reached(bars, order["since"], order["price"], buying)
    since, limit = order["since"], order["limit_price"]
    if not order["triggered"]:
        stop = stop_hit(order, bars)
        if not stop or (stop[2] <= limit if buying else stop[2] >= limit):
            return stop
        since = stop[0]
    return reached(bars, since, limit, buying)


class OrderBook:
    def __init__(self, connect, clean, market_data, saved_trades, whole_account, why_not):
        self.connect = connect
        self.clean = clean
        self.market_data = market_data
        self.saved_trades = saved_trades
        self.whole_account = whole_account
        self.why_not = why_not    # practice.py's
        self.stopping = threading.Event()
        self.checked = None       # when the last check finished
        self.newest = None        # the time of the newest price seen, which shows delays and holidays
        self.problems = {}        # {portfolio id: why its last check failed}
        self.symbol_notes = {}    # {symbol: why its orders can't be judged right now}
        self.settled = {}         # {portfolio id: (when it was last settled, its newest trade then)}
        self.router = APIRouter(lifespan=self.lifespan)
        add_script(self.router, "trade/orders.js")
        self.router.add_api_route("/api/orders", self.listing, methods=["GET"])
        self.router.add_api_route("/api/orders", self.place, methods=["POST"])
        self.router.add_api_route("/api/orders/{order_id}", self.cancel, methods=["DELETE"])

    def market_orders(self, con):
        """Trades made with the Buy and Sell buttons or by reinvest.py, in the form of filled orders."""
        reinvested = purchases(con)
        by_option = {number for (number,) in con.execute("SELECT trade_id FROM option_trades WHERE trade_id IS NOT NULL")}
        found = con.execute("SELECT id, ts, symbol, side, qty, local_price, currency FROM trades WHERE id NOT IN "
                            "(SELECT trade_id FROM orders WHERE trade_id IS NOT NULL) ORDER BY id DESC LIMIT ?", (CLOSED_ORDERS,))
        return [{"id": None, "trade_id": trade_id, "symbol": symbol, "side": side, "kind": "dividends" if trade_id in reinvested else "option" if trade_id in by_option else "market",
                 "qty": qty, "price": None, "limit_price": None, "status": "filled", "fill": price, "closed": datetime.fromisoformat(ts).replace(tzinfo=timezone.utc).timestamp(), "note": "",
                 "currency": currency}
                for trade_id, ts, symbol, side, qty, price, currency in found]

    def rows(self, con, where, *values):
        found = con.execute(f"SELECT {', '.join(COLUMNS)} FROM orders WHERE {where}", values)
        return [dict(zip(COLUMNS, row)) for row in found]

    # Requests from the page

    def listing(self):
        with closing(self.connect()) as con:
            waiting = self.rows(con, "status = 'waiting' ORDER BY id DESC")
            filled = self.rows(con, "status = 'filled' ORDER BY closed DESC, id DESC LIMIT ?", CLOSED_ORDERS) + self.market_orders(con)
            cancelled = self.rows(con, "status = 'cancelled' ORDER BY closed DESC, id DESC LIMIT ?", CLOSED_ORDERS)
            made = con.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
            dropped = con.execute("SELECT COUNT(*) FROM orders WHERE status = 'cancelled'").fetchone()[0]
        filled.sort(key=lambda o: (-o["closed"], -(o["trade_id"] or 0)))
        for order in waiting:
            order["note"] = self.symbol_notes.get(order["symbol"]) or order["note"]
        return {"waiting": waiting, "filled": filled[:CLOSED_ORDERS], "cancelled": cancelled,
                "counts": {"waiting": len(waiting), "filled": made, "cancelled": dropped}, "checked": self.checked, "newest": self.newest,
                "problem": self.problems.get(portfolios.current().id, ""), "open": is_open(time.time())}

    def place(self, order: NewOrder):
        symbol = self.clean(order.symbol)
        if not currencies.keeps_new_york_hours(symbol):
            raise HTTPException(400, "Orders that wait for a price only work for stocks on US and Canadian markets. You can still buy and sell others with the buttons above.")
        limit = order.limit_price if order.kind == "stop-limit" else None
        if order.kind == "stop-limit":
            if limit is None:
                raise HTTPException(400, "A stop-limit order needs a limit price too")
            if order.side == "sell" and limit > order.price:
                raise HTTPException(400, "To sell, the limit must be at or below the stop. It is the lowest price you accept.")
            if order.side == "buy" and limit < order.price:
                raise HTTPException(400, "To buy, the limit must be at or above the stop. It is the highest price you accept.")
        with closing(self.connect()) as con:
            trades = self.saved_trades(con)
        now = time.time()
        today = datetime.fromtimestamp(now, MARKET_TIME).date().isoformat()
        data = closes, splits, _ = self.market_data(sorted({symbol, *(t[1] for t in trades)}),
                                                    fetch_from(trades[0][0] if trades else today))
        if not closes[symbol]:
            raise HTTPException(404, f"No data for {symbol}")
        if now < opening(today) and any(day == today for day, _ in splits[symbol]):
            # Until the open it isn't certain whether Yahoo's price is from before or after the split
            raise HTTPException(400, f"{symbol} splits its shares today. Place the order after the market opens at 9:30 AM New York time.")
        rate, currency = self.rate(symbol, closes), currencies.currency_of(symbol)
        latest = closes[symbol][-1][1] / rate
        if order.kind != "limit" and order.side == "sell" and order.price >= latest:
            raise HTTPException(400, f"A stop to sell must be below the latest price, {money(latest, currency)}. To sell at a higher price, use a limit.")
        if order.kind != "limit" and order.side == "buy" and order.price <= latest:
            raise HTTPException(400, f"A stop to buy must be above the latest price, {money(latest, currency)}. To buy at a lower price, use a limit.")
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT COUNT(*) FROM orders WHERE status = 'waiting'").fetchone()[0] >= WAITING_LIMIT:
                raise HTTPException(400, f"Up to {WAITING_LIMIT} orders can wait at once. Cancel one first.")
            if problem := self.why_not(self.whole_account(con, *data), symbol, order.side, order.qty, (limit or order.price) * rate):
                raise HTTPException(400, problem)
            now = time.time()
            order_id = con.execute(
                "INSERT INTO main.orders (portfolio, placed, symbol, side, kind, qty, price, limit_price, since, basis, currency) "
                "VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (now, symbol, order.side, order.kind, order.qty, order.price, limit, now, now, currency)).lastrowid
            con.execute("COMMIT")
        return {"id": order_id, "symbol": symbol, "side": order.side, "kind": order.kind, "qty": order.qty, "price": order.price,
                "limit_price": limit, "currency": currency}

    def cancel(self, order_id: int):
        with closing(self.connect()) as con:
            changed = con.execute("UPDATE main.orders SET status = 'cancelled', closed = ?, note = '' "
                                  "WHERE portfolio = this_portfolio() AND id = ? AND status = 'waiting'", (time.time(), order_id)).rowcount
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
                self.check_all(now)
            except Exception:
                logging.getLogger("uvicorn.error").exception("Checking the waiting orders failed")
            self.stopping.wait(CHECK_SECONDS)

    def check_all(self, now):
        """Checks the orders of every portfolio. Trouble with one of them doesn't hold up the others."""
        with closing(self.connect()) as con:
            symbols = sorted(s for (s,) in con.execute("SELECT DISTINCT symbol FROM main.orders WHERE status = 'waiting'"))
        self.symbol_notes = {s: n for s, n in self.symbol_notes.items() if s in symbols}
        bars = {}
        if symbols and is_open(now, LATE_MINUTES):
            with ThreadPoolExecutor(8) as pool:
                bars = dict(zip(symbols, pool.map(self.prices_or_none, symbols)))
            self.symbol_notes = {s: "Prices unavailable, trying again every minute" for s, rows in bars.items() if rows is None}
            self.newest = max((rows[-1][0] for rows in bars.values() if rows), default=self.newest)
        for portfolio in portfolios.every(self.connect):
            with portfolios.use(portfolio):
                try:
                    self.check(now, bars)
                    self.problems.pop(portfolio.id, None)
                except HTTPException as e:
                    self.problems[portfolio.id] = e.detail
                except Exception:
                    logging.getLogger("uvicorn.error").exception("Checking the waiting orders failed")
                    self.problems[portfolio.id] = "Something went wrong. The terminal window has the details."
        self.checked = time.time()

    def skip_missed(self, now):
        """Orders only work while the app runs, so prices from before now no longer count."""
        with closing(self.connect()) as con:
            con.execute("UPDATE main.orders SET since = MAX(since, ?) WHERE status = 'waiting'", (now,))

    def check(self, now, bars):
        """The orders of one portfolio. bars: {symbol: minute_prices, or None if they are unavailable}, empty while the market is closed."""
        with closing(self.connect()) as con:
            waiting = self.rows(con, "status = 'waiting'")
            last_trade = con.execute("SELECT MAX(id) FROM trades").fetchone()[0]
        if not waiting:
            return
        hit = any(find(o, bars.get(o["symbol"]) or ()) for o in waiting for find in (stop_hit, first_hit))
        settled, settled_trade = self.settled.get(portfolios.current().id, (0, None))
        if hit or last_trade != settled_trade or (bars and now - settled >= SETTLE_SECONDS):
            self.settle(waiting, bars, now)

    def prices_or_none(self, symbol):
        try:
            return minute_prices(symbol)
        except Exception:
            return None

    def rate(self, symbol, closes):
        """What one unit of the stock's currency is worth in the portfolio's, on the day of its latest price."""
        return currencies.rate(currencies.currency_of(symbol), portfolios.current().currency, closes[symbol][-1][0])

    def held(self, con, data):
        """Shares held, in today's shares. data: market_data's."""
        return {symbol: qty for symbol, (qty, _) in self.whole_account(con, *data)["positions"].items()}

    def settle(self, waiting, bars, now):
        """Adjusts orders for splits, fills the ones that reached their price, and drops sells without shares."""
        with closing(self.connect()) as con:
            trades = self.saved_trades(con)
        first = min([t[0] for t in trades[:1]] + [datetime.fromtimestamp(o["basis"], MARKET_TIME).date().isoformat() for o in waiting])
        data = closes, splits, _ = self.market_data(sorted({t[1] for t in trades} | {o["symbol"] for o in waiting}), fetch_from(first))

        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")    # nothing else can trade, or cancel an order, until this is saved
            # Orders placed during the download may be for stocks that it didn't include, so they wait for the next check
            waiting = [o for o in self.rows(con, "status = 'waiting'") if closes.get(o["symbol"])]
            waiting = [o for o in waiting if self.adjust_for_splits(con, o, splits[o["symbol"]], now)]

            hits = []
            for order in waiting:
                prices = bars.get(order["symbol"]) or ()
                stop, hit = stop_hit(order, prices), first_hit(order, prices)
                rate = self.rate(order["symbol"], closes)
                if any(h and self.may_be_split(h, rate, closes[order["symbol"]], now) for h in (stop, hit)):
                    self.symbol_notes[order["symbol"]] = "The price jumped, so this waits up to an hour in case the stock split"
                    continue
                if stop and stop != hit:    # it opened past the limit, so from then on only the limit counts
                    order["triggered"] = order["since"] = stop[0]
                    con.execute("UPDATE main.orders SET triggered = ?, since = ? WHERE id = ?", (stop[0], stop[0], order["id"]))
                if hit:
                    hits.append((hit, order))
            # Oldest price first. If one minute reached both a stop and a limit, nobody knows which came first,
            # so the stop goes first, which is the more careful guess.
            hits.sort(key=lambda h: (h[0][0], h[0][1], h[1]["kind"] == "limit", h[1]["id"]))
            for (when, _, price), order in hits:
                self.fill(con, order, when, price, data, now)

            held = self.held(con, data)
            for order in self.rows(con, "status = 'waiting' AND side = 'sell'"):
                # Before the open on the day of a split, the shares are restated already but the order isn't
                ahead = any(opening(day) > now for day, _ in splits.get(order["symbol"], ()))
                if closes.get(order["symbol"]) and not ahead and order["qty"] > held.get(order["symbol"], 0):
                    self.close(con, order, now, "You no longer had enough shares")
            last_trade = con.execute("SELECT MAX(id) FROM trades").fetchone()[0]
            con.execute("COMMIT")
        self.settled[portfolios.current().id] = now, last_trade

    def may_be_split(self, hit, rate, closes, now):
        """Whether the price jumped since the previous close, and Yahoo may still have to report a split."""
        day = datetime.fromtimestamp(hit[0], MARKET_TIME).date().isoformat()
        before = [close for d, close in closes if d < day]
        return bool(before) and abs(log(hit[2] * rate / before[-1])) > log(SPLIT_JUMP) and now - hit[0] < SPLIT_WAIT_SECONDS

    def adjust_for_splits(self, con, order, splits, now):
        """Restates the order in the shares after each split since it was placed. False if nothing is left of it."""
        for day, ratio in splits:
            begins = opening(day)
            if begins <= order["basis"] or begins > now:
                continue
            ratio = Fraction(ratio).limit_denominator(10000)
            order["qty"] = int(order["qty"] * ratio)    # whole shares, as holdings are after a split
            order["price"] /= float(ratio)
            order["limit_price"] = order["limit_price"] and order["limit_price"] / float(ratio)
            order["basis"] = begins
            order["since"] = max(order["since"], begins)
            order["note"] = f"Adjusted for the {ratio.numerator}-for-{ratio.denominator} split on {day}"
            if not order["qty"]:
                self.close(con, order, now, f"The {ratio.numerator}-for-{ratio.denominator} split on {day} left less than one share")
                return False
            con.execute("UPDATE main.orders SET qty = ?, price = ?, limit_price = ?, basis = ?, since = ?, note = ? WHERE id = ?",
                        (order["qty"], order["price"], order["limit_price"], order["basis"], order["since"], order["note"], order["id"]))
        return True

    def fill(self, con, order, when, price, data, now):
        currency, rate = currencies.currency_of(order["symbol"]), self.rate(order["symbol"], data[0])
        if problem := self.why_not(self.whole_account(con, *data), order["symbol"], order["side"], order["qty"], price * rate):
            return self.close(con, order, now, {"Not enough cash": f"Not enough cash when the price reached {money(price, currency)}",
                                                "Not enough shares": "You no longer had enough shares"}.get(problem, problem))
        # The trade gets the time of its price. If you traded since, it gets that time, because trades are kept in order.
        ts = datetime.fromtimestamp(when, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        latest = con.execute("SELECT MAX(ts) FROM trades").fetchone()[0]
        trade_id = con.execute("INSERT INTO main.trades (portfolio, ts, symbol, side, qty, price, currency, local_price) "
                               "VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?, ?)",
                               (max(ts, latest or ts), order["symbol"], order["side"], order["qty"], price * rate, currency, price)).lastrowid
        con.execute("UPDATE main.orders SET status = 'filled', closed = ?, fill = ?, trade_id = ? WHERE id = ?", (when, price, trade_id, order["id"]))

    def close(self, con, order, now, note):
        con.execute("UPDATE main.orders SET status = 'cancelled', closed = ?, note = ? WHERE id = ?", (now, note, order["id"]))
