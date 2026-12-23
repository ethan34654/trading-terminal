"""The AutoTrader's engine: a background thread that trades by itself while it is switched on and the app is open.

Every half minute it
1. gets the finished daily prices, and the newest one-minute prices while the market is open,
2. asks each active strategy what it wants (strategies.py),
3. checks every limit (risk.py),
4. places a paper order, which fills at the opening price of the first full minute after it, plus spread, slippage and commission,
5. writes down every step.

What keeps it safe:
- Placing and filling an order each happen in one database transaction that first checks that the AutoTrader is still
  running. So Pause and Stop work at once, also in the middle of a check.
- "Running" belongs to the app that Resume was pressed in. After a restart or a crash nothing trades until it is pressed again.
- One event, such as one cross of two averages, has one key, and the database refuses a second order with the same key or a
  second waiting order for the same stock.
- Without fresh prices it doesn't trade, and it carries on once they are back.
"""
import json
import logging
import threading
import time
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from math import inf, log
from uuid import uuid4

import numpy as np
from fastapi import HTTPException

import forecast
import portfolios
from cash import counts_from
from idea_test import SECTOR
from look import day_change
from orders import ASLEEP_SECONDS, CLOSES, LATE_MINUTES, OPENS, SETTLE_SECONDS, SPLIT_JUMP, SPLIT_WAIT_SECONDS, is_open, minute_prices, opening
from performance import MARKET_TIME, fetch_from, trading_date
from risk import sector_of

from . import risk, store
from .strategies import KINDS, as_days, together, told_by

CHECK_SECONDS = 30
STALE_SECONDS = 20 * 60          # Yahoo's minute prices can be some minutes late. Older than this, nothing trades on them
LAST_ORDER_MINUTE = 15 * 60 + 57     # New York time. Later ones couldn't fill before the close
RETRY_SECONDS = 15 * 60          # before asking again for daily prices that weren't there yet
SHOWN_ROWS = 600                 # trading days that the indicators are worked out from
RESTARTED = "The app was closed or restarted while the AutoTrader was running"

Data = namedtuple("Data", "closes splits dividends old", defaults=[frozenset()])    # old: the stocks without a fresh price
journal = logging.getLogger("uvicorn.error")


def ny_day(when):
    return datetime.fromtimestamp(when, MARKET_TIME).date().isoformat()


class Engine:
    def __init__(self, connect, market_data, saved_trades, whole_account):
        self.connect = store.opener(connect)
        self.market_data, self.saved_trades, self.whole_account = market_data, saved_trades, whole_account
        self.token = uuid4().hex         # this run of the app
        self.stopping, self.wake = threading.Event(), threading.Event()
        self.checking = threading.Lock()
        self.status = {"at": None, "kind": "idle", "text": ""}
        self.prepared = {}               # strategy id -> (what it was worked out from, indicators)
        self.forecasts = {}              # (model, days ahead, stock, day) -> (expected return, chance), or why there is none
        self.asked = set()               # the forecasts being worked out
        self.forecaster = ThreadPoolExecutor(1, thread_name_prefix="autotrader-forecast")
        self.daily_tried = {}            # stock -> when its daily prices were last asked for again
        self.kept = None                 # (when, stocks, number of trades, Data)
        self.sectors = {}
        self.no_prices = False           # whether it is holding because of missing prices
        self.looked_back = False         # whether after_restart has worked

    # ------------------------------------------------------------------ running
    def start(self):
        self.stopping.clear()
        self.look_back()
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self.stopping.set()
        self.wake.set()
        self.forecaster.shutdown(wait=False, cancel_futures=True)

    def look_back(self):
        """after_restart, again and again if the file can't be read or written at first. Until it works, nothing trades."""
        try:
            self.after_restart()
            self.looked_back = True
        except Exception:
            journal.exception("The AutoTrader couldn't read its account")
            self.say("problem", "It couldn't read its account, so it isn't trading. It tries again every half minute.")
        return self.looked_back

    def after_restart(self):
        """Trading never starts again by itself, and an order from before is no longer wanted."""
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            now = store.account(con)
            if now and now.owner != self.token:
                if now.state == "running":
                    store.set_state(con, "paused", RESTARTED)
                    store.log(con, "state", f"Paused. {RESTARTED}. It trades again after you press Resume.")
                store.cancel_waiting(con, "the app was closed before it filled", by_hand_too=True)
            con.execute("COMMIT")

    def run(self):
        last = time.time()
        while not self.stopping.is_set():
            self.wake.clear()
            now = time.time()
            try:
                if now - last > ASLEEP_SECONDS:
                    self.after_sleep()
                last = now
                if self.looked_back or self.look_back():
                    self.check(now)
            except HTTPException as e:
                self.trouble(str(e.detail))
            except Exception:
                journal.exception("The AutoTrader's check failed")
                self.say("problem", "Something went wrong in the last check, so it didn't trade. The terminal window has the details.")
            self.wake.wait(CHECK_SECONDS)

    def after_sleep(self):
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if store.account(con):
                store.cancel_waiting(con, "the computer was asleep", by_hand_too=True)
            con.execute("COMMIT")

    def say(self, kind, text):
        self.status = {"at": time.time(), "kind": kind, "text": text}

    def trouble(self, text):
        """A check that couldn't be done. The log gets one line until prices are back."""
        self.say("problem", f"{text.rstrip('.')}. It tries again every half minute.")
        try:
            account = store.read(self.connect)
            if account and self.mine(account) and not self.no_prices:
                self.write("data", f"Trading is on hold: {text.rstrip('.')}. It carries on by itself once there are fresh prices.")
                self.no_prices = True
        except Exception:
            journal.exception("The AutoTrader couldn't write to its log")    # the background thread has to live on

    def write(self, *args, **options):
        with closing(self.connect()) as con:
            store.log(con, *args, **options)

    # ------------------------------------------------------------------ one check
    def check(self, now):
        with self.checking:
            account = store.read(self.connect)
            if account:
                with portfolios.use(account.portfolio):
                    self.check_account(account, now)

    def mine(self, account):
        return account.state == "running" and account.owner == self.token

    def check_account(self, account, now):
        with closing(self.connect()) as con:
            waiting = store.orders(con, "status = 'pending'")
            strategies = {s["id"]: s for s in store.strategies(con, deleted=True)}
            holders = store.holders(con)
        running = self.mine(account)
        if not running and not any(o["by_hand"] for o in waiting):
            return self.say(*(("problem", "Another open copy of the app is running it. To trade from this one, press Pause and then Resume.") if account.state == "running" else ("off", "")))
        trading_hours = is_open(now, LATE_MINUTES)
        if not trading_hours:
            with closing(self.connect()) as con:
                con.execute("BEGIN IMMEDIATE")
                store.cancel_waiting(con, "the market closed before it filled")
                con.execute("COMMIT")

        active = [s for s in strategies.values() if s["status"] == "active"] if running else []
        try:
            (wanted, busy), problem = self.signals(active, holders), None
        except (HTTPException, forecast.Problem) as e:    # without daily prices there are no signals, but the stop-losses still have to work
            wanted, busy, problem = [], "", str(e.detail if isinstance(e, HTTPException) else e).rstrip(".")
            journal.warning("The AutoTrader has no signals: %s", problem)
        except Exception:
            journal.exception("The AutoTrader's signals failed")
            wanted, busy, problem = [], "", "Something went wrong while it looked for signals"
        if not trading_hours:
            return self.say("closed", "The market is closed. It trades again from 9:30 AM to 4:00 PM New York time, on trading days." + busy)

        symbols = {o["symbol"] for o in waiting} | set(holders) | {s.symbol for _, s in wanted}
        bars = self.minutes(symbols | {forecast.MARKET})
        missing = self.price_problem(bars[forecast.MARKET], now)
        if missing:
            return self.hold(*missing, now)
        data = self.data(symbols, bars, now)
        if self.no_prices:
            self.no_prices = False
            self.write("data", "Fresh prices are back, so it trades again.")

        self.learn_sectors(symbols)
        for order in waiting:
            self.try_fill(order, bars.get(order["symbol"]), data, now)
        if running and is_open(now) and self.minute(now) <= LAST_ORDER_MINUTE:
            if self.lost_too_much(data, now):
                return
            self.protect(strategies, bars, data, now)
            # Sells first, so that a buy can use the cash and the free place once they have filled
            for strategy, signal in sorted(wanted, key=lambda w: w[1].action == "buy"):
                self.place(strategy, signal.symbol, signal.action, self.key(strategy, signal.symbol, holders, signal.event if signal.action == "buy" else None),
                           "signal", signal.why, bars, data, now)
        if problem:
            with closing(self.connect()) as con:
                store.log(con, "data", f"No new decisions for now: {problem}. Stop-losses and take-profits still work.", key=f"no signals:{ny_day(now)}")
            return self.say("problem", f"{problem}. So there are no new decisions, but stop-losses and take-profits still work.")
        with closing(self.connect()) as con:
            left, held = len(store.orders(con, "status = 'pending'")), len(store.holders(con))
        count = lambda n, one: f"{n} {one}{'' if n == 1 else 's'}"
        self.say("watching", f"Watching {count(len(active), 'active strategy').replace('strategys', 'strategies')} and {count(held, 'open position')}"
                 + (f", with {count(left, 'order')} waiting for the next minute" if left else "") + "." + busy)

    @staticmethod
    def minute(now):
        ny = datetime.fromtimestamp(now, MARKET_TIME)
        return ny.hour * 60 + ny.minute

    # ------------------------------------------------------------------ prices
    def minutes(self, symbols):
        """{stock: today's one-minute prices, or None}"""
        def load(symbol):
            try:
                return minute_prices(symbol)
            except Exception:
                return None
        with ThreadPoolExecutor(8) as pool:
            found = dict(zip(symbols, pool.map(load, symbols)))
        # A price of zero can only be a mistake
        return {s: [b for b in rows if 0 < b[1] < inf] if rows else None for s, rows in found.items()}

    def price_problem(self, bars, now):
        """Why nothing can be traded right now, as (short code, sentence), or None. bars: the market's."""
        if not bars:
            return "missing", "Yahoo isn't sending prices"
        if ny_day(bars[-1][0]) != ny_day(now):
            return ("early", "Waiting for the first price of the day") if now - opening(ny_day(now)) < 15 * 60 else ("holiday", "There are no prices from today. It is probably a market holiday")
        if self.age(bars, now) > STALE_SECONDS:
            at = datetime.fromtimestamp(bars[-1][0], MARKET_TIME)
            return "stale", f"The newest price is from {at.strftime('%I:%M %p').lstrip('0')} New York time, which is too old to trade on"
        return None

    def hold(self, code, text, now):
        """Stands still until there are fresh prices again."""
        self.say("closed" if code in ("early", "holiday") else "problem", text + ". It doesn't trade until there are fresh prices.")
        if code in ("missing", "stale") and not self.no_prices:
            self.no_prices = True
            self.write("data", f"Trading is on hold: {text}. It carries on by itself once there are fresh prices.")

    def data(self, symbols, bars, now):
        """Closes, splits and dividends of everything held or wanted, with the newest minute as today's price."""
        with closing(self.connect()) as con:
            trades = self.saved_trades(con)
        needed = symbols | {t[1] for t in trades}
        if not self.kept or now - self.kept[0] > SETTLE_SECONDS or not needed <= self.kept[1] or self.kept[2] != len(trades):
            today = ny_day(now)
            try:
                self.kept = now, needed, len(trades), Data(*self.market_data(sorted(needed), fetch_from(trades[0][0] if trades else today)))
            except HTTPException:
                # Today's earlier download does, so that one failed download doesn't switch the stop-losses off
                if not self.kept or ny_day(self.kept[0]) != today or not needed <= self.kept[1]:
                    raise
        closes, splits, dividends, _ = self.kept[3]
        today, fresh, old = ny_day(now), {}, set()
        for symbol, rows in closes.items():
            latest = self.latest(bars.get(symbol), now)
            fresh[symbol] = [r for r in rows if r[0] < today] + [(today, latest)] if latest else rows
            if not latest:
                old.add(symbol)
        return Data(fresh, splits, dividends, frozenset(old))

    @staticmethod
    def age(bars, now):
        """Seconds since the newest price, without the time after the close."""
        return min(now, opening(ny_day(now)) + (CLOSES - OPENS) * 60) - bars[-1][0]

    def latest(self, bars, now):
        """The newest price, or None if it is missing or too old."""
        return bars[-1][1] if bars and self.age(bars, now) <= STALE_SECONDS else None

    def jumped(self, symbol, price, data, now):
        """Whether the price is so far from the last close that the stock may have split without Yahoo having said so yet."""
        before = [close for day, close in data.closes.get(symbol, ()) if day < ny_day(now)]
        return bool(before) and abs(log(price / before[-1])) > log(SPLIT_JUMP) and now - opening(ny_day(now)) < SPLIT_WAIT_SECONDS

    def learn_sectors(self, symbols):
        """Looked up ahead, because nothing may be downloaded during a transaction."""
        missing = [s for s in symbols if s not in self.sectors]
        if not missing:
            return
        with closing(self.connect()) as con:
            self.sectors.update(con.execute("SELECT symbol, sector FROM main.autotrader_sectors").fetchall())
            for symbol in missing:
                if symbol not in self.sectors and (found := sector_of(symbol) or SECTOR.get(symbol)):
                    self.sectors[symbol] = found
                    con.execute("INSERT OR REPLACE INTO main.autotrader_sectors VALUES (?, ?)", (symbol, found))

    def daily(self, symbols):
        """({stock: finished daily prices}, {stock: why it has none}, the market's trading days)"""
        def ask_again(symbol):
            if time.time() - self.daily_tried.get(symbol, 0) > RETRY_SECONDS:
                self.daily_tried[symbol] = time.time()
                forecast.kept.pop(symbol, None)
                return True
            return False

        market = forecast.load(forecast.MARKET)
        # Yahoo can be late with yesterday's close. On the day after a holiday this asks a few times for nothing
        if market.index[-1] < np.busday_offset(forecast.finished_day().date(), 0, roll="backward") and ask_again(forecast.MARKET):
            market = forecast.load(forecast.MARKET)
        if (forecast.finished_day() - market.index[-1]).days > 5:
            raise HTTPException(502, "Yahoo's daily prices are too old to trade on")

        def load(symbol):
            try:
                frame = forecast.load_stock(symbol)
                if frame.index[-1] < market.index[-1] and ask_again(symbol):
                    frame = forecast.load_stock(symbol)
                if frame.index[-1] < market.index[-1]:
                    return f"its newest daily price is from {frame.index[-1]:%Y-%m-%d}, which is too old to decide on"
                return frame
            except forecast.Problem as e:
                return str(e).rstrip(".")
        with ThreadPoolExecutor(4) as pool:
            found = dict(zip(symbols, pool.map(load, symbols)))
        return {s: f for s, f in found.items() if not isinstance(f, str)}, {s: f for s, f in found.items() if isinstance(f, str)}, market.index

    # ------------------------------------------------------------------ signals
    def signals(self, active, holders):
        """([(strategy, a signal to buy or sell), ...], a sentence if something is still being worked out). Writes every decision to the log."""
        if not active:
            return [], ""
        held_by = lambda strategy: {s for s, order in holders.items() if order["strategy"] == strategy["id"]}
        # A stock you took off the list stays in it until it is sold
        lists = {s["id"]: list(dict.fromkeys([*s["symbols"], *sorted(held_by(s))])) for s in active}
        frames, problems, days = self.daily(sorted({s for symbols in lists.values() for s in symbols}))
        day, wanted, busy = as_days(days[-1:])[0], [], False
        with closing(self.connect()) as con:
            for strategy in active:
                note = lambda kind, symbol, text, key: store.log(con, kind, text, strategy["id"], symbol, f"{kind}:{strategy['id']}:{symbol}:{key}")
                for symbol in lists[strategy["id"]]:
                    if symbol in problems:
                        note("data", symbol, f"No decision about {symbol}: {problems[symbol]}", day)
                mine = {s: frames[s] for s in lists[strategy["id"]] if s in frames}
                if not mine:
                    continue
                try:
                    ready = self.prepare(strategy, mine, days)
                except ValueError as e:
                    note("data", "", f"No decisions: {e}", day)
                    continue
                if ready is None:
                    busy = True
                    continue
                for signal in KINDS[strategy["kind"]].decide(ready, len(ready["days"]) - 1, held_by(strategy)):
                    if signal.action == "hold":
                        note("hold", signal.symbol, f"No trade in {signal.symbol}: {signal.why}", day)
                    else:
                        note("signal", signal.symbol, f"Signal to {signal.action} {signal.symbol}: {signal.why}", f"{signal.action}:{signal.event}")
                        wanted.append((strategy, signal))
        return wanted, " It is still working out this week's forecasts." if busy else ""

    def prepare(self, strategy, frames, days):
        """The strategy's indicators up to the last finished day, or None while its forecasts are being worked out."""
        kind, settings = KINDS[strategy["kind"]], strategy["settings"]
        basis = json.dumps([settings, sorted(frames), as_days(days[-1:])])
        if strategy["id"] in self.prepared and self.prepared[strategy["id"]][0] == basis:
            return self.prepared[strategy["id"]][1]
        closes = together(frames, days).iloc[-max(SHOWN_ROWS, kind.days_needed(settings) + 30):]
        more = {}
        if kind.key == "forecast":
            row = int(kind.rows(closes)[0][-1])
            day = closes.index[row]
            keys = {s: (settings["model"], settings["horizon"], s, as_days([day])[0]) for s in closes}
            for symbol, key in keys.items():
                if key not in self.forecasts and key not in self.asked:
                    self.asked.add(key)
                    self.forecaster.submit(self.work_out, key, frames[symbol], day)
            if not all(key in self.forecasts for key in keys.values()):
                return None
            more["forecasts"] = {(row, s): self.forecasts[key] for s, key in keys.items()}
        ready = kind.prepare(settings, closes, **more)
        self.prepared[strategy["id"]] = basis, ready
        return ready

    def work_out(self, key, frame, day):
        name, horizon, symbol, _ = key
        try:
            model, at = forecast.MODELS[name], frame.index.searchsorted(day, side="right") - 1
            if at < model.min_days:
                raise ValueError(f"it has too few past prices for {model.name}")
            extra = forecast.on_same_days({s: forecast.load(s) for s in model.extra}, frame.index)
            past = forecast.past_until(model, frame, extra, at)
            self.forecasts[key] = told_by(forecast.checked(model.forecast(model.fit(past, horizon), past, horizon), horizon))
        except (ValueError, forecast.Problem) as e:
            self.forecasts[key] = f"no forecast: {e}"
        except Exception:
            journal.exception("The AutoTrader's forecast for %s failed", symbol)
            self.forecasts[key] = "no forecast, because something went wrong in the model"
        finally:
            self.asked.discard(key)
            self.wake.set()

    # ------------------------------------------------------------------ the account
    @staticmethod
    def set_aside(order, limits):
        """The cash that a waiting order to buy will need, with all costs."""
        return order["qty"] * risk.buy_price(order["price"], limits) + limits.commission

    def withdraw(self, amount):
        """Takes cash out, as long as it isn't invested or set aside for a waiting order. Returns what was taken out."""
        account = store.read(self.connect)
        if not account:
            raise HTTPException(404, "Create the AutoTrader's account first")
        with portfolios.use(account.portfolio), closing(self.connect()) as con:
            trades, now = self.saved_trades(con), time.time()
            # Splits and dividends change the cash. They are downloaded before the transaction, which keeps everything else waiting
            data = self.market_data(sorted({t[1] for t in trades}), fetch_from(trades[0][0])) if trades else ({}, {}, {})
            con.execute("BEGIN IMMEDIATE")
            if len(self.saved_trades(con)) != len(trades):
                raise HTTPException(503, "An order filled just now. Try again")
            cash = self.whole_account(con, *data)["cash"]
            waiting = sum(self.set_aside(o, store.account(con).limits) for o in store.orders(con, "status = 'pending' AND side = 'buy'"))
            free = max(cash - waiting, 0)
            if amount > round(free, 2):
                raise HTTPException(400, f"You can withdraw up to ${free:,.2f}. The rest is invested" + (f", and ${waiting:,.2f} is set aside for orders that are waiting" if waiting else "") + ". Sell something first to take out more.")
            taken = min(amount, free)    # the page shows whole cents, so withdrawing all of it may round up
            store.change_cash(con, account.portfolio.id, -taken, now)
            store.log(con, "settings", f"You withdrew ${amount:,.2f} in cash.")
            con.execute("COMMIT")
        self.wake.set()
        return amount

    def snapshot(self, con, account, data, now, without=None):
        """(risk.Snapshot, {stock: (shares, average cost)}, trades in today's shares). without: an order that shouldn't count."""
        state = self.whole_account(con, *data[:3])
        positions = state["positions"]
        price = lambda s: data.closes[s][-1][1] if data.closes.get(s) else positions[s][1]
        values = {s: qty * price(s) for s, (qty, _) in positions.items()}
        equity = state["cash"] + sum(values.values())
        change = day_change(state["trades"], data.closes, state["dividends"], equity, [(counts_from(c["ts"]), c["amount"]) for c in state["changes"]])
        old = sorted(s for s in positions if s in data.old)
        unknown = f"there is no fresh price for {', '.join(old)}, which it owns" if old else "" if change or not positions else "today's gain or loss can't be worked out"
        lost = max(0, -(change["percent"] or 0) / 100) if change and change["date"] == ny_day(now) else 0
        cash, today = state["cash"], 0
        for o in store.orders(con, "status = 'pending' OR (status = 'filled' AND closed > ?)", now - 86400):
            if o["id"] == without:
                continue
            if o["status"] == "filled":
                today += ny_day(o["closed"]) == ny_day(now)
                continue
            today += 1
            if o["side"] == "buy":
                cost = self.set_aside(o, account.limits)
                values[o["symbol"]] = values.get(o["symbol"], 0) + cost
                cash -= cost
        return risk.Snapshot(equity, cash, values, today, lost, account.blocked_day == ny_day(now), unknown), positions, state["trades"]

    def lost_too_much(self, data, now):
        """Notices the daily loss limit. True if the AutoTrader paused because of it."""
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            account = store.account(con)
            today = ny_day(now)
            if not self.mine(account) or account.blocked_day == today:
                con.execute("ROLLBACK")
                return False
            snap, *_ = self.snapshot(con, account, data, now)
            if snap.loss_today * 100 < account.limits.daily_loss:
                con.execute("COMMIT")    # keeps new dividends
                return False
            con.execute("UPDATE main.autotrader SET blocked_day = ?", (today,))
            text = f"The account is down {snap.loss_today:.1%} today, past the daily loss limit of {account.limits.daily_loss:g}%"
            store.log(con, "risk", f"{text}. It buys nothing until the next trading day.")
            store.cancel_waiting(con, "the daily loss limit was reached")
            if account.limits.pause_on_loss:
                store.set_state(con, "paused", text)
                store.log(con, "state", f"Paused by itself. {text}. Nothing is sold, and stop-losses don't work until you press Resume.")
                self.say("off", "")
            con.execute("COMMIT")
        return account.limits.pause_on_loss

    def protect(self, strategies, bars, data, now):
        """Stop-loss and take-profit. A paused strategy's stocks are left alone, and those of a deleted one are still guarded."""
        with closing(self.connect()) as con:
            account, holders = store.account(con), store.holders(con)
            con.execute("BEGIN")
            _, positions, _ = self.snapshot(con, account, data, now)
            con.execute("COMMIT")
        for symbol, (_, average) in positions.items():
            buy, price = holders.get(symbol), self.latest(bars.get(symbol), now)
            strategy = buy and strategies.get(buy["strategy"])
            if not strategy or strategy["status"] == "paused" or not price or self.jumped(symbol, price, data, now):
                continue
            stop, profit = risk.exit_levels(average, account.limits, strategy["stop_loss"], strategy["take_profit"])
            if stop and price <= stop:
                code, why = "stop-loss", f"it fell to ${price:,.2f}, below its stop-loss at ${stop:,.2f}"
            elif profit and price >= profit:
                code, why = "take-profit", f"it rose to ${price:,.2f}, above its take-profit at ${profit:,.2f}"
            else:
                continue
            self.place(strategy, symbol, "sell", self.key(strategy, symbol, holders), code, why, bars, data, now)

    # ------------------------------------------------------------------ orders
    @staticmethod
    def key(strategy, symbol, holders, event=None):
        """What an order is for: a buy belongs to its event, and a sale to the buy that it ends."""
        return f"buy:{strategy['id']}:{symbol}:{event}" if event else f"exit:{holders[symbol]['id']}"

    def place(self, strategy, symbol, side, key, code, reason, bars, data, now):
        """Places one paper order if every check passes. Everything is checked and saved in one transaction."""
        price = self.latest(bars.get(symbol), now)
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            account = store.account(con)
            row = con.execute("SELECT status FROM main.autotrader_strategies WHERE id = ?", (strategy["id"],)).fetchone()
            guarding = code != "signal"
            if not self.mine(account) or row[0] not in (("active", "deleted") if guarding else ("active",)):
                return con.execute("ROLLBACK")
            if store.orders(con, "(key = ? AND status != 'cancelled') OR (symbol = ? AND status = 'pending')", key, symbol):
                return con.execute("ROLLBACK")

            def refuse(why, short):
                store.log(con, "reject", f"Did not {side} {symbol}: {why}. The signal: {reason}", strategy["id"], symbol, f"reject:{key}:{ny_day(now)}:{short}")
                con.execute("COMMIT")

            if not price:
                return refuse("there is no fresh price for it", "price")
            if self.jumped(symbol, price, data, now):
                return refuse("its price jumped by more than 20% since the last close, so it waits an hour in case the stock split", "jump")
            snap, positions, _ = self.snapshot(con, account, data, now)
            if side == "buy":
                if symbol not in snap.values:
                    cooling = self.cooling(con, symbol, account.limits, now)
                    if cooling:
                        return refuse(cooling, "cooldown")
                qty = risk.shares_for(snap.equity, strategy["size"], price, account.limits)
                if not qty:
                    return refuse(f"one share costs ${price:,.2f}, more than this strategy may put in one stock", "size")
                paid, _ = risk.fill("buy", price, qty, account.limits)
                problem = risk.check_buy(account.limits, snap, symbol, paid * qty, self.sectors.get)
                if problem:
                    return refuse(problem[1], problem[0])
            else:
                qty = positions.get(symbol, (0,))[0]
                if not qty:
                    return con.execute("ROLLBACK")
            con.execute("INSERT INTO main.autotrader_orders (strategy, symbol, side, qty, key, code, reason, created, price) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (strategy["id"], symbol, side, qty, key, code, reason, now, price))
            passed = " It passed all risk checks." if side == "buy" else ""
            store.log(con, "order", f"Order to {side} {qty} {symbol}, because {reason}.{passed}", strategy["id"], symbol)
            con.execute("COMMIT")

    def cooling(self, con, symbol, limits, now):
        last = store.orders(con, "symbol = ? AND status = 'filled' AND code = 'stop-loss' ORDER BY id DESC LIMIT 1", symbol)
        if last and np.busday_count(ny_day(last[0]["closed"]), ny_day(now)) <= limits.cooldown:
            return f"it hit its stop-loss on {ny_day(last[0]['closed'])}, and the waiting time after that is {limits.cooldown} trading days"

    def sell_by_hand(self, symbol):
        """Your own decision to close a position. It also works while the AutoTrader is paused or stopped."""
        account = store.read(self.connect)
        if not account:
            raise HTTPException(404, "There is no AutoTrader account yet")
        with portfolios.use(account.portfolio), closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            buy = store.holders(con).get(symbol)
            if not buy:
                raise HTTPException(400, f"The AutoTrader doesn't own {symbol}")
            for order in store.orders(con, "symbol = ? AND status = 'pending'", symbol):
                if order["by_hand"] or self.mine(store.account(con)):
                    raise HTTPException(400, f"An order for {symbol} is waiting already")
                store.cancel(con, order, "you closed the position yourself")    # its own order can't fill while it is off
            now = time.time()
            con.execute("INSERT INTO main.autotrader_orders (strategy, symbol, side, qty, key, code, reason, by_hand, created) VALUES (?, ?, 'sell', ?, ?, 'by hand', 'you closed the position', 1, ?)",
                        (buy["strategy"], symbol, buy["qty"], f"exit:{buy['id']}", now))
            store.log(con, "order", f"Order to sell all {symbol}, because you closed the position.", buy["strategy"], symbol)
            con.execute("COMMIT")
        self.wake.set()

    def try_fill(self, order, bars, data, now):
        """Fills an order at the opening price of the first full minute after it was placed, if that is known yet."""
        bar = next((b for b in bars or () if b[0] >= order["created"]), None)
        if not bar or self.jumped(order["symbol"], bar[1], data, now):
            return
        when, price, symbol, side = bar[0], bar[1], order["symbol"], order["side"]
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            account = store.account(con)
            still = con.execute("SELECT status FROM main.autotrader_orders WHERE id = ?", (order["id"],)).fetchone()[0]
            if still != "pending" or not (order["by_hand"] or self.mine(account)):
                return con.execute("ROLLBACK")
            snap, positions, _ = self.snapshot(con, account, data, now, without=order["id"])
            if side == "buy":
                qty = min(order["qty"], risk.shares_for(snap.equity, account.limits.position, price, account.limits))    # the price may have moved
                paid = risk.fill("buy", price, qty, account.limits)[0] if qty else 0
                problem = ("size", "one share became too expensive") if not qty else risk.check_buy(account.limits, snap, symbol, paid * qty, self.sectors.get)
                if problem:
                    store.cancel(con, order, problem[1])
                    return con.execute("COMMIT")
            else:
                qty = positions.get(symbol, (0,))[0]    # all of them, in today's shares
                if not qty:
                    store.cancel(con, order, "the shares are gone")
                    return con.execute("COMMIT")
            each, costs = risk.fill(side, price, qty, account.limits)
            ts = datetime.fromtimestamp(when, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            latest = con.execute("SELECT MAX(ts) FROM trades").fetchone()[0]    # trades are kept in order
            trade_id = con.execute("INSERT INTO main.trades (portfolio, ts, symbol, side, qty, price, currency, local_price) VALUES (this_portfolio(), ?, ?, ?, ?, ?, 'USD', ?)",
                                   (max(ts, latest or ts), symbol, side, qty, each, each)).lastrowid
            con.execute("UPDATE main.autotrader_orders SET status = 'filled', closed = ?, trade_id = ?, qty = ?, price = ?, fill = ?, costs = ? WHERE id = ?",
                        (when, trade_id, qty, price, each, costs, order["id"]))
            store.log(con, "fill", f"{'BUY' if side == 'buy' else 'SELL'} {qty} {symbol} at ${price:,.2f}: {order['reason']}."
                      + (" Position size and every other limit passed." if side == "buy" else ""), order["strategy"], symbol)
            con.execute("COMMIT")
