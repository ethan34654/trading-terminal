"""Reinvests dividends: once a stock has paid enough for a whole share, buys that share by itself.

This is how most Canadian brokers do it too: whole shares only, and the rest stays in cash until the next dividend.
A background thread does it, so no browser tab has to be open. Each purchase is a normal trade at the latest price.
"""
import logging
import threading
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import currencies
import portfolios
from performance import trading_date

CHECK_SECONDS = 15 * 60
NOTE = "Bought automatically with reinvested dividends."


class Switch(BaseModel):
    on: bool


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def purchases(con):
    """The ids of the trades that reinvested dividends."""
    return {trade_id for (trade_id,) in con.execute("SELECT trade_id FROM reinvested WHERE trade_id IS NOT NULL")}


class Reinvest:
    def __init__(self, connect, load, account):
        """connect: the journal's, so that purchases can have a note. load and account: app.py's."""
        self.connect = connect
        self.load = load
        self.account = account
        self.wake = threading.Event()
        self.stopping = False
        self.problems = {}    # {portfolio id: why its last check failed}
        self.router = APIRouter(lifespan=self.lifespan)
        self.router.add_api_route("/reinvest.js", self.script, methods=["GET"])
        self.router.add_api_route("/api/reinvest", self.status, methods=["GET"])
        self.router.add_api_route("/api/reinvest", self.switch, methods=["PUT"])

    @staticmethod
    def is_on(con):
        # reinvest_periods has when it was on, as New York dates. The last day counts too, and an empty one means it is on now.
        return con.execute("SELECT 1 FROM reinvest_periods WHERE last IS NULL").fetchone() is not None

    @staticmethod
    def waiting(con, latest=None):
        """{symbol: dividends that aren't reinvested yet}, for the ones that arrived while this was on.

        latest: {symbol: the date of its newest price}. A dividend counts only once there is a price from its
        ex-dividend date, because the price before that still includes the dividend.
        """
        periods = con.execute("SELECT first, last FROM reinvest_periods").fetchall()
        found = {}
        for symbol, day, amount in con.execute("SELECT symbol, date, amount FROM dividends"):
            if any(first <= day and (last is None or day <= last) for first, last in periods):
                if latest is None or day <= latest.get(symbol, ""):
                    found[symbol] = found.get(symbol, 0) + amount
        for symbol, amount in con.execute("SELECT symbol, SUM(amount) FROM reinvested GROUP BY symbol"):
            if symbol in found:
                found[symbol] -= amount
        return {s: round(amount, 2) for s, amount in found.items() if amount >= 0.005}

    # Requests from the page

    def script(self):
        return FileResponse(Path(__file__).parent / "reinvest.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    def status(self):
        with closing(self.connect()) as con:
            bought = con.execute("SELECT ts, trades.symbol, qty, price FROM reinvested JOIN trades ON trades.id = trade_id "
                                 "ORDER BY trades.id DESC").fetchall()
            return {"on": self.is_on(con), "waiting": self.waiting(con), "problem": self.problems.get(portfolios.current().id, ""),
                    "bought": [{"date": trading_date(ts), "symbol": s, "qty": qty, "price": price} for ts, s, qty, price in bought]}

    def switch(self, item: Switch):
        today = trading_date(utc_now())
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if item.on and not self.is_on(con):
                con.execute("INSERT INTO main.reinvest_periods (portfolio, first) VALUES (this_portfolio(), ?)", (today,))
            elif not item.on:
                con.execute("UPDATE main.reinvest_periods SET last = ? WHERE portfolio = this_portfolio() AND last IS NULL", (today,))
            con.execute("COMMIT")
        self.problems.pop(portfolios.current().id, None)
        self.wake.set()
        return self.status()

    # The background check

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping = False
        threading.Thread(target=self.run, daemon=True).start()
        yield
        self.stopping = True
        self.wake.set()

    def run(self):
        while not self.stopping:
            self.wake.clear()
            try:
                self.check_all()
            except Exception:
                logging.getLogger("uvicorn.error").exception("Reinvesting dividends failed")
            self.wake.wait(CHECK_SECONDS)

    def check_all(self):
        """Every portfolio in turn. Trouble with one of them doesn't hold up the others."""
        for portfolio in portfolios.every(self.connect):
            with portfolios.use(portfolio):
                try:
                    self.check()
                    self.problems.pop(portfolio.id, None)
                except HTTPException as e:
                    self.problems[portfolio.id] = e.detail
                except Exception:
                    logging.getLogger("uvicorn.error").exception("Reinvesting dividends failed")
                    self.problems[portfolio.id] = "Something went wrong. The terminal window has the details."

    def check(self):
        with closing(self.connect()) as con:
            if not self.is_on(con):
                return
        trades, data = self.load()
        if not trades:
            return
        closes = data[0]
        latest = {s: rows[-1][0] for s, rows in closes.items() if rows}
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")    # nothing else can trade or spend the cash until this is saved
            if not self.is_on(con):
                return
            now = self.account(con, *data)    # also saves any new dividends
            cash = now["cash"]
            for symbol, amount in sorted(self.waiting(con, latest).items()):
                if symbol not in now["positions"]:
                    # Sold since. Without this, buying the stock again later would spend this money by surprise.
                    con.execute("INSERT INTO main.reinvested (portfolio, symbol, amount) VALUES (this_portfolio(), ?, ?)", (symbol, amount))
                    continue
                day, price = closes[symbol][-1]
                qty = int(min(amount, cash) / price)
                if qty < 1:
                    continue
                currency = currencies.currency_of(symbol)
                rate = currencies.rate(currency, portfolios.current().currency, day)
                last = con.execute("SELECT MAX(ts) FROM trades").fetchone()[0]    # trades are kept in order
                trade_id = con.execute("INSERT INTO main.trades (portfolio, ts, symbol, side, qty, price, currency, local_price) "
                                       "VALUES (this_portfolio(), ?, ?, 'buy', ?, ?, ?, ?)",
                                       (max(utc_now(), last), symbol, qty, price, currency, price / rate)).lastrowid
                con.execute("INSERT INTO main.reinvested (portfolio, symbol, amount, trade_id) VALUES (this_portfolio(), ?, ?, ?)", (symbol, qty * price, trade_id))
                con.execute("INSERT INTO journal (trade_id, reason, note, updated) VALUES (?, '', ?, strftime('%s', 'now'))", (trade_id, NOTE))
                cash -= qty * price
            con.execute("COMMIT")
