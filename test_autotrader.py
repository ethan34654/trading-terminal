"""Checks of the AutoTrader on made-up prices: its own account, orders, limits, doubles, restarts and the test on past prices.

Run with: python -m unittest test_autotrader
"""
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient

import alerts
import app
import benchmarks
import forecast
import portfolios
from autotrader import engine as engines
from autotrader import history, risk, store
from autotrader.strategies import KINDS, checked, rsi_table
from autotrader.web import day_line, market_line
from backtest import average
from performance import MARKET_TIME
from test_portfolios import old_file

LAST = pd.Timestamp("2026-03-10")                      # the last finished trading day, a Tuesday
DAYS = pd.bdate_range(end=LAST, periods=1600)
MODELS = [["arima", "ARIMA"], ["ets", "ETS"]]


def at(time, day="2026-03-11"):
    """Seconds of a New York time."""
    return datetime.fromisoformat(f"{day} {time}").replace(tzinfo=MARKET_TIME).timestamp()


def frame(closes, days=DAYS):
    closes = np.asarray(closes, float)
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": 1000.0}, index=days[-len(closes):])


def crossing(level=100.0):
    """Flat, a little below, and up on the last day, so that the 20-day average crosses above the 50-day one on that day."""
    closes = np.full(len(DAYS), level)
    closes[-30:-1] = level * 0.999
    closes[-1] = level * 1.05
    return closes


class Live(unittest.TestCase):
    """The whole app on a new file, with made-up prices and a clock that the tests set."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "trades.db"
        self.engine = app.autotrader.engine
        self.frames = {"SPY": frame(np.full(len(DAYS), 500.0)), **{s: frame(crossing()) for s in ("AAA", "BBB", "CCC")}}
        self.prices = {"SPY": 500.0, "AAA": 105.0, "BBB": 105.0, "CCC": 105.0}
        self.now, self.late = at("10:00"), 0
        self.sectors = {"AAA": "Technology", "BBB": "Energy", "CCC": "Technology"}

        def load(symbol):
            if symbol not in self.frames:
                raise forecast.Problem(f"No prices found for {symbol}.")
            return self.frames[symbol].copy()

        def minutes(symbol):
            if symbol not in self.prices:
                raise ValueError("no prices")
            start = at("09:30", engines.ny_day(self.now))
            return [(t, self.prices[symbol], self.prices[symbol], self.prices[symbol]) for t in np.arange(start, min(self.now - self.late, start + 389 * 60) + 1, 60)]

        def download(symbol, period=None, adjust=True, start=None):
            if symbol not in self.frames:
                raise HTTPException(404, f"No data for {symbol}")
            data = self.frames[symbol]
            today = pd.Timestamp(engines.ny_day(self.now))
            data = pd.concat([data[data.index < today], frame([self.prices.get(symbol, data.Close.iloc[-1])], pd.DatetimeIndex([today]))])
            return data, [], []

        fixes = [patch.object(app, "DB", self.path), patch.object(app, "download", download), patch.object(app, "is_old", lambda day: False), patch.object(forecast, "load", load), patch.object(forecast, "load_stock", load),
                 patch.object(forecast, "finished_day", lambda: LAST), patch.object(engines, "minute_prices", minutes), patch.object(engines, "sector_of", lambda s: self.sectors.get(s)),
                 patch.object(store.time, "time", lambda: self.now), patch.object(engines.time, "time", lambda: self.now)]
        for fix in fixes:
            fix.start()
            self.addCleanup(fix.stop)
        self.fresh_engine()
        self.web = TestClient(app.app)    # without its background checks

    def fresh_engine(self):
        """As after a restart of the app."""
        e = self.engine
        e.token, e.prepared, e.forecasts, e.daily_tried, e.kept, e.sectors, e.no_prices, e.looked_back = engines.uuid4().hex, {}, {}, {}, None, {}, False, True

    def send(self, method, path, body=None, status=200):
        reply = self.web.request(method, f"/api/{path}", json=body)
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json()

    def begin(self, start=25000, symbols=("AAA",), limits=None, **more):
        self.send("POST", "autotrader", {"start": start, "starters": False})
        number = self.add(symbols, **more)
        if limits:
            self.send("PUT", "autotrader/limits", limits)
        self.send("POST", "autotrader/state", {"state": "running"})
        return number

    def add(self, symbols, kind="average", **more):
        number = self.send("POST", "autotrader/strategies", {"name": "", "kind": kind, "symbols": list(symbols), **more})["id"]
        self.send("POST", f"autotrader/strategies/{number}/status", {"status": "active"})
        return number

    def check(self, minutes=1):
        """A minute passes, and the engine looks."""
        for _ in range(minutes):
            self.now += 60
            self.engine.check(self.now)

    def orders(self, where="1"):
        with closing(self.engine.connect()) as con:
            return store.orders(con, where)

    def log(self):
        return [r["text"] for r in self.send("GET", "autotrader/log?everything=true")["rows"]]

    def state(self):
        return self.send("GET", "autotrader")["state"]


class Trading(Live):
    def test_a_cross_becomes_one_trade_in_its_own_account(self):
        self.send("POST", "trade", {"symbol": "BBB", "side": "buy", "qty": 3})
        before = self.send("GET", "portfolio")
        self.begin()
        self.check(5)
        [order] = self.orders()
        self.assertEqual((order["status"], order["side"], order["symbol"]), ("filled", "buy", "AAA"))
        self.assertLessEqual(order["qty"] * order["fill"], 2500)
        self.assertEqual(order["qty"], 23)
        self.assertGreater(order["fill"], 105)                             # never the displayed price
        self.assertAlmostEqual(order["costs"], (order["fill"] - 105) * 23)

        auto = self.send("GET", "autotrader/account")
        self.assertAlmostEqual(auto["cash"], 25000 - 23 * order["fill"])
        self.assertAlmostEqual(auto["total"], 25000 - order["costs"])
        self.assertAlmostEqual(auto["strategies"][0]["profit"], -order["costs"])
        self.assertEqual([p["symbol"] for p in auto["positions"]], ["AAA"])

        after = self.send("GET", "portfolio")
        self.assertEqual({k: after[k] for k in ("cash", "total", "holdings", "trades")}, {k: before[k] for k in ("cash", "total", "holdings", "trades")})
        self.assertTrue(any("20-day average rose above its 50-day average on 2026-03-10" in t and t.startswith("BUY 23 AAA") for t in self.log()))

    def test_the_account_is_out_of_reach_of_the_manual_side(self):
        self.begin()
        with closing(self.engine.connect()) as con:
            number = store.account(con).portfolio.id
        self.assertEqual([p["id"] for p in self.send("GET", "portfolios")["portfolios"]], [1])
        self.assertEqual([p.id for p in portfolios.every(app.connect)], [1])
        self.assertEqual(self.web.post("/api/trade", json={"symbol": "AAA", "side": "buy", "qty": 1}, headers={"X-Portfolio": str(number)}).status_code, 410)
        self.send("DELETE", f"portfolios/{number}", status=404)
        self.send("PUT", f"portfolios/{number}", {"name": "Mine"}, status=404)

    def test_an_order_waits_for_a_minute_after_it(self):
        self.begin()
        self.now += 30
        self.engine.check(self.now)
        self.assertEqual([o["status"] for o in self.orders()], ["pending"])
        self.engine.check(self.now + 5)
        self.assertEqual([o["status"] for o in self.orders()], ["pending"])
        self.prices["AAA"] = 106.0
        self.check()
        [order] = self.orders()
        self.assertEqual((order["status"], order["price"]), ("filled", 106.0))

    def test_no_double_orders(self):
        self.begin()
        self.add(["AAA"])    # a second strategy with the same signal
        self.check(20)
        self.assertEqual(len(self.orders()), 1)
        with closing(self.engine.connect()) as con:
            with self.assertRaises(sqlite3.IntegrityError):    # also not if two engines were to try at once
                con.execute("INSERT INTO main.autotrader_orders (symbol, key, status) SELECT 'ZZZ', key, 'pending' FROM main.autotrader_orders")
        self.assertTrue(any("already owns it" in t for t in self.log()))

    def test_sold_when_the_averages_cross_back(self):
        self.begin()
        self.check(3)
        closes = crossing()
        closes[-1] = 90
        self.frames["AAA"] = frame(closes)
        self.engine.prepared = {}
        self.prices["AAA"] = 104.0
        self.check(3)
        self.assertEqual([(o["side"], o["status"]) for o in self.orders()], [("buy", "filled"), ("sell", "filled")])
        auto = self.send("GET", "autotrader/account")
        self.assertEqual(auto["positions"], [])
        self.assertAlmostEqual(auto["strategies"][0]["realized"], auto["profit"])
        self.assertAlmostEqual(self.send("GET", "autotrader/trades")["trades"][0]["profit"], auto["profit"])

    def test_closing_by_hand_works_while_paused(self):
        self.begin()
        self.check(3)
        self.send("POST", "autotrader/state", {"state": "paused"})
        self.send("POST", "autotrader/positions/AAA/sell")
        self.send("POST", "autotrader/positions/AAA/sell", status=400)
        self.check(2)
        self.assertEqual([o["side"] for o in self.orders("status = 'filled'")], ["buy", "sell"])
        self.assertEqual(self.state(), "paused")


class Controls(Live):
    def test_pause_holds_everything_and_sells_nothing(self):
        self.begin()
        self.check(3)
        self.send("POST", "autotrader/state", {"state": "paused"})
        self.prices["AAA"] = 60.0    # far below the stop-loss
        self.now = at("12:00")
        self.check(3)
        self.assertEqual(len(self.orders()), 1)
        self.send("POST", "autotrader/state", {"state": "running"})
        self.send("PUT", "autotrader/limits", {"daily_loss": 50})
        self.check(3)
        self.assertEqual([o["code"] for o in self.orders()], ["signal", "stop-loss"])

    def test_pause_between_an_order_and_its_fill(self):
        self.begin()
        self.now += 30
        self.engine.check(self.now)
        self.send("POST", "autotrader/state", {"state": "paused"})
        self.check(5)
        self.assertEqual([o["status"] for o in self.orders()], ["pending"])
        self.send("POST", "autotrader/state", {"state": "running"})
        self.check(3)
        self.assertEqual([o["status"] for o in self.orders()], ["cancelled", "filled"])    # it looked again

    def test_stop_cancels_waiting_orders(self):
        self.begin()
        self.now += 30
        self.engine.check(self.now)
        self.send("POST", "autotrader/state", {"state": "stopped"})
        self.check(5)
        self.assertEqual([o["status"] for o in self.orders()], ["cancelled"])
        self.assertEqual(self.state(), "stopped")

    def test_a_restart_never_trades_by_itself(self):
        self.begin()
        self.now += 30
        self.engine.check(self.now)
        self.fresh_engine()
        self.check(3)    # even before it has noticed the restart
        self.assertEqual([o["status"] for o in self.orders()], ["pending"])
        self.engine.after_restart()
        self.check(3)
        now = self.send("GET", "autotrader")
        self.assertEqual((now["state"], now["note"]), ("paused", engines.RESTARTED))
        self.assertEqual([o["status"] for o in self.orders()], ["cancelled"])
        self.send("POST", "autotrader/state", {"state": "running"})
        self.check(3)
        self.assertEqual([o["status"] for o in self.orders()], ["cancelled", "filled"])

    def test_a_paused_strategy_does_nothing(self):
        number = self.begin()
        self.add(["BBB"])
        self.send("POST", f"autotrader/strategies/{number}/status", {"status": "paused"})
        self.check(4)
        self.assertEqual([o["symbol"] for o in self.orders()], ["BBB"])

    def test_a_deleted_strategy_leaves_a_guarded_position(self):
        number = self.begin()
        self.check(3)
        self.send("DELETE", f"autotrader/strategies/{number}")
        self.assertEqual(self.send("GET", "autotrader/account")["positions"][0]["symbol"], "AAA")
        self.prices["AAA"] = 95.0
        self.check(3)
        self.assertEqual([o["code"] for o in self.orders()], ["signal", "stop-loss"])

    def test_starting_over_keeps_a_copy_and_the_manual_account(self):
        self.send("POST", "trade", {"symbol": "BBB", "side": "buy", "qty": 3})
        self.begin()
        self.check(3)
        self.send("POST", "autotrader/start-over", {"start": 5000}, status=400)    # still running
        self.send("POST", "autotrader/state", {"state": "stopped"})
        copy = self.send("POST", "autotrader/start-over", {"start": 5000})["copy"]
        with closing(sqlite3.connect(self.path.with_name(copy))) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 2)
        auto = self.send("GET", "autotrader/account")
        self.assertEqual((auto["total"], auto["positions"], auto["trades"]), (5000, [], 0))
        self.assertEqual(len(self.send("GET", "portfolio")["trades"]), 1)
        self.assertEqual(len(self.send("GET", "autotrader")["strategies"]), 1)


class Protection(Live):
    def test_no_trades_without_fresh_prices(self):
        self.begin()
        self.late = 25 * 60
        self.check(3)
        self.assertEqual(self.orders(), [])
        del self.prices["SPY"]
        self.check(3)
        self.assertEqual((self.orders(), self.engine.status["kind"]), ([], "problem"))
        self.assertEqual(sum("on hold" in t for t in self.log()), 1)
        self.prices["SPY"], self.late = 500.0, 0
        self.check(3)
        self.assertEqual([o["status"] for o in self.orders()], ["filled"])

    def test_one_stock_without_a_price(self):
        self.begin(symbols=("AAA", "BBB"))
        del self.prices["AAA"]
        self.check(4)
        self.assertEqual([o["symbol"] for o in self.orders()], ["BBB"])
        self.assertTrue(any("no fresh price" in t for t in self.log()))

    def test_old_daily_prices(self):
        self.begin(symbols=("AAA", "BBB"))
        self.frames["AAA"] = self.frames["AAA"].iloc[:-1]
        self.check(4)
        self.assertEqual([o["symbol"] for o in self.orders()], ["BBB"])

    def test_not_at_night_or_on_a_holiday(self):
        self.begin()
        self.now = at("08:00")
        self.check(3)
        self.now = at("20:00")
        self.check(3)
        self.now = at("11:00", "2026-03-14")    # a Saturday
        self.check(3)
        self.assertEqual((self.orders(), self.engine.status["kind"]), ([], "closed"))

    def test_the_minutes_after_the_close_are_not_a_problem(self):
        self.begin()
        self.now = at("16:25")
        self.check(2)
        self.assertEqual((self.orders(), any("on hold" in t for t in self.log())), ([], False))

    def test_an_order_dies_at_the_close(self):
        self.begin()
        self.now = at("10:00") + 30
        self.engine.check(self.now)
        self.now = at("17:00")
        self.check()
        self.assertEqual([o["status"] for o in self.orders()], ["cancelled"])

    def test_a_jump_waits_in_case_of_a_split(self):
        self.begin()
        self.now = at("09:35")
        self.prices["AAA"] = 50.0
        self.check(5)
        self.assertEqual(self.orders(), [])

    def test_a_stop_loss_waits_before_buying_again(self):
        self.begin()
        self.check(3)
        self.prices["AAA"] = 95.0
        self.check(3)
        self.assertEqual([o["code"] for o in self.orders()], ["signal", "stop-loss"])
        self.add(["AAA"])
        self.check(3)
        self.assertEqual(len(self.orders()), 2)
        self.assertTrue(any("hit its stop-loss" in t for t in self.log()))

    def test_take_profit(self):
        self.begin()
        self.check(3)
        self.now = at("12:00")
        self.prices["AAA"] = 130.0
        self.check(3)
        self.assertEqual([o["code"] for o in self.orders()], ["signal", "take-profit"])

    def test_the_daily_loss_limit_pauses_it_and_blocks_buying(self):
        self.begin(limits={"position": 50, "sector": 100, "stop_loss": 0}, size=50)
        self.check(3)
        self.add(["BBB"])
        self.prices["AAA"] = 95.0    # about 10% of half the account
        self.check(1)
        self.assertEqual(self.state(), "paused")
        self.send("POST", "autotrader/state", {"state": "running"})
        self.check(3)
        self.assertEqual((self.state(), len(self.orders())), ("running", 1))
        self.assertTrue(any("daily loss limit" in t and "BBB" in t for t in self.log()))

    def test_limits_across_strategies(self):
        self.begin(symbols=("AAA",), limits={"sector": 15})
        self.add(["CCC", "BBB"])
        self.check(4)
        self.assertEqual(sorted(o["symbol"] for o in self.orders()), ["AAA", "BBB"])    # CCC is in the same sector as AAA
        self.assertTrue(any("would be in Technology" in t for t in self.log()))

    def test_trades_a_day_and_positions(self):
        self.begin(symbols=("AAA", "BBB", "CCC"), limits={"trades": 1})
        self.check(4)
        self.assertEqual(len(self.orders()), 1)
        self.send("PUT", "autotrader/limits", {"positions": 2})
        self.check(4)
        self.assertEqual(len(self.orders()), 2)

    def test_the_limits_count_again_when_an_order_fills(self):
        self.begin()
        self.now += 30
        self.engine.check(self.now)
        self.send("PUT", "autotrader/limits", {"invested": 5})
        self.check()
        self.assertEqual([o["status"] for o in self.orders()], ["cancelled"])


class Reliability(Live):
    """Things that go wrong: failed downloads, crashes, a locked file and two copies of the app."""
    ROOMY = {"position": 50, "invested": 100, "sector": 100, "daily_loss": 50}

    def failing(self, target, name, error):
        """Makes one function fail until the end of the test."""
        fix = patch.object(target, name, side_effect=error)
        fix.start()
        self.addCleanup(fix.stop)

    def test_a_stop_loss_works_without_daily_prices(self):
        self.begin()
        self.check(3)
        self.failing(self.engine, "daily", HTTPException(502, "Yahoo's daily prices are too old to trade on"))
        self.prices["AAA"] = 95.0
        self.check(3)
        self.assertEqual([(o["side"], o["code"], o["status"]) for o in self.orders()], [("buy", "signal", "filled"), ("sell", "stop-loss", "filled")])
        self.assertEqual(self.engine.status["kind"], "problem")
        self.assertEqual(sum("No new decisions for now" in line for line in self.log()), 1)

    def test_a_stop_loss_works_with_the_last_download(self):
        self.begin()
        self.check(3)
        self.failing(self.engine, "market_data", HTTPException(502, "Price data unavailable"))
        self.engine.kept = (self.now - 3600, *self.engine.kept[1:])    # so that it wants to download again
        self.prices["AAA"] = 95.0
        self.check(3)
        self.assertEqual([o["code"] for o in self.orders("status = 'filled'")], ["signal", "stop-loss"])

    def test_no_buying_while_the_account_cannot_be_valued(self):
        self.begin(limits=self.ROOMY)
        self.check(3)
        del self.prices["AAA"]
        self.add(["BBB"])
        self.check(3)
        self.assertEqual([o["symbol"] for o in self.orders()], ["AAA"])
        self.assertTrue(any("no fresh price for AAA, which it owns" in line for line in self.log()))
        self.prices["AAA"] = 105.0
        self.check(3)
        self.assertEqual([(o["symbol"], o["status"]) for o in self.orders()], [("AAA", "filled"), ("BBB", "filled")])

    def test_a_price_of_zero_is_a_mistake(self):
        self.begin()
        self.check(3)
        self.prices["AAA"] = 0.0
        self.check(3)
        self.assertEqual(len(self.orders()), 1)    # no stop-loss
        self.assertEqual(self.engine.status["kind"], "watching")

    def test_a_crash_in_the_middle_of_a_fill_leaves_nothing_behind(self):
        self.begin()
        self.now += 30
        self.engine.check(self.now)
        real = store.log

        def crash(con, kind, *args, **more):
            if kind == "fill":
                raise RuntimeError("the power went out")
            real(con, kind, *args, **more)
        with patch.object(store, "log", crash):
            for _ in range(2):
                self.now += 60
                with self.assertRaises(RuntimeError):
                    self.engine.check(self.now)
        self.assertEqual([o["status"] for o in self.orders()], ["pending"])
        self.assertEqual(self.send("GET", "autotrader/account")["total"], 25000)    # the trade was undone too
        self.check()
        self.assertEqual([o["status"] for o in self.orders()], ["filled"])
        self.assertEqual(self.send("GET", "autotrader/account")["trades"], 1)

    def test_two_checks_at_the_same_moment_trade_once(self):
        self.begin(symbols=("AAA", "BBB"), limits=self.ROOMY)
        other = engines.Engine(app.connect, app.market_data, app.saved_trades, app.account)
        other.token = self.engine.token    # even if both believed that they are in charge
        self.addCleanup(other.stop)
        for _ in range(4):
            self.now += 60
            with ThreadPoolExecutor(6) as pool:
                for job in [pool.submit(e.check, self.now) for e in (self.engine, other) * 3]:
                    job.result()
        self.assertEqual(sorted((o["symbol"], o["status"]) for o in self.orders()), [("AAA", "filled"), ("BBB", "filled")])
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 2)

    def test_a_second_copy_of_the_app_does_not_trade(self):
        self.begin()
        other = engines.Engine(app.connect, app.market_data, app.saved_trades, app.account)
        self.addCleanup(other.stop)
        for _ in range(3):
            self.now += 60
            other.check(self.now)
        self.assertEqual(self.orders(), [])
        self.assertIn("Another open copy of the app", other.status["text"])

    def test_a_locked_file_at_the_start(self):
        self.begin()
        self.now += 30
        self.engine.check(self.now)
        self.fresh_engine()
        self.engine.looked_back = False
        with patch.object(self.engine, "after_restart", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertFalse(self.engine.look_back())
        self.assertEqual(self.engine.status["kind"], "problem")
        self.assertTrue(self.engine.look_back())    # the next try
        self.assertEqual(self.state(), "paused")
        self.assertEqual([o["status"] for o in self.orders()], ["cancelled"])

    def test_a_failed_check_is_written_down_once(self):
        self.begin()
        self.engine.trouble("Price data unavailable")
        self.engine.trouble("Price data unavailable")
        self.assertEqual(sum("on hold: Price data unavailable" in line for line in self.log()), 1)
        with patch.object(store, "read", side_effect=sqlite3.OperationalError("database is locked")):
            self.engine.trouble("Price data unavailable")    # doesn't end the background thread

    def test_closing_by_hand_replaces_its_own_order_while_paused(self):
        self.begin()
        self.check(3)
        self.prices["AAA"] = 95.0
        self.now += 30
        self.engine.check(self.now)
        self.send("POST", "autotrader/positions/AAA/sell", {}, status=400)    # its stop-loss is about to fill
        self.send("POST", "autotrader/state", {"state": "paused"})
        self.send("POST", "autotrader/positions/AAA/sell", {})
        self.check(3)
        self.assertEqual([(o["code"], o["status"]) for o in self.orders("side = 'sell'")], [("stop-loss", "cancelled"), ("by hand", "filled")])

    def test_every_order_is_in_the_log(self):
        self.begin()
        self.check(3)
        self.prices["AAA"] = 95.0
        self.check(3)
        text = "\n".join(self.log())
        for line in ("Order to buy", "BUY ", "Order to sell", "SELL "):
            self.assertEqual(text.count(line), 1, line)


class Page(Live):
    def test_bad_input(self):
        self.send("GET", "autotrader/account", status=404)
        self.send("POST", "autotrader/state", {"state": "running"}, status=404)
        self.send("POST", "autotrader", {"start": 1000, "starters": False})
        self.send("POST", "autotrader", {"start": 1000}, status=400)
        self.send("POST", "autotrader/state", {"state": "running"}, status=400)    # no strategy yet
        good = {"name": "x", "kind": "average", "symbols": ["AAA"]}
        for bad in ({"kind": "magic"}, {"symbols": ["NOPE"]}, {"symbols": ["<b>"]}, {"settings": {"fast": 50, "slow": 20}}, {"settings": {"fast": "x"}}, {"kind": "momentum"}):
            self.send("POST", "autotrader/strategies", {**good, **bad}, status=400)
        for bad in ({"size": 0}, {"symbols": []}, {"stop_loss": -1}):
            self.send("POST", "autotrader/strategies", {**good, **bad}, status=422)
        self.send("PUT", "autotrader/limits", {"position": 101}, status=422)

    def test_starters_and_the_warning(self):
        self.send("POST", "autotrader", {"start": 25000})
        now = self.send("GET", "autotrader")
        self.assertEqual([(s["kind"], s["status"]) for s in now["strategies"]], [("average", "active"), ("rsi", "active"), ("momentum", "active"), ("forecast", "paused")])
        self.assertEqual(now["state"], "stopped")
        self.assertIn("no price model clearly beat", next(k["warning"] for k in now["kinds"] if k["key"] == "forecast"))

    def test_performance(self):
        self.begin()
        self.assertEqual(self.send("GET", "autotrader/performance")["points"], [])

    def test_the_latest_day_minute_by_minute(self):
        self.now = at("08:00")
        self.begin()
        self.send("GET", "autotrader/today", status=502)    # no prices at all yet
        self.now = at("09:59")
        self.check(4)
        self.assertEqual([o["status"] for o in self.orders()], ["filled"])
        found, worth = self.send("GET", "autotrader/today"), self.send("GET", "autotrader/account")
        self.assertEqual(found["day"], "2026-03-11")
        self.assertEqual(found["points"][0]["time"], at("09:30"))
        self.assertAlmostEqual(found["points"][0]["account"], 25000)
        self.assertAlmostEqual(found["points"][-1]["account"], worth["total"])
        self.assertAlmostEqual(found["points"][-1]["account"], 25000 - worth["costs"])    # the prices didn't move
        self.assertAlmostEqual(found["points"][-1]["sp500"], 25000)
        del self.prices["AAA"]
        found = self.send("GET", "autotrader/today")
        self.assertEqual((found["points"], found["missing"]), ([], ["AAA"]))    # no made-up line

    def test_added_cash_is_no_gain(self):
        flat = frame(np.full(len(DAYS), 500.0))
        self.frames.update({"^SP500TR": flat, "QQQ": flat})
        self.prices.update({"^SP500TR": 500.0, "QQQ": 500.0})
        for fix in (patch.object(benchmarks, "load_all", lambda names, start: {n: flat.Close for n in names}), patch.object(benchmarks, "treasury_yield", lambda: (0.04, None))):
            fix.start()
            self.addCleanup(fix.stop)
        self.now = at("09:58")
        self.begin(limits={"position": 50, "invested": 100, "sector": 100, "daily_loss": 5}, size=50)
        manual = self.send("GET", "portfolio")
        self.send("POST", "autotrader/cash", {"amount": 5000})    # before the first trade, it is part of the starting money
        self.check(3)
        self.assertEqual([o["status"] for o in self.orders()], ["filled"])
        self.prices["AAA"] = 107.1
        self.check()
        before, line = self.send("GET", "autotrader/account"), self.send("GET", "autotrader/performance")
        self.assertGreater(before["profit"], 200)
        self.assertAlmostEqual(before["return"], before["profit"] / 30000)
        self.now += 86400    # the next day, so that yesterday's gain was made without the new cash
        self.frames = {s: frame([*f.Close, self.prices[s]], DAYS.append(pd.DatetimeIndex(["2026-03-11"]))) for s, f in self.frames.items()}
        self.engine.kept = None
        before = self.send("GET", "autotrader/account")
        self.assertEqual(self.send("POST", "autotrader/cash", {"amount": 30000.004}), {"amount": 30000})
        after, line = self.send("GET", "autotrader/account"), self.send("GET", "autotrader/performance")
        self.assertAlmostEqual(after["total"], before["total"] + 30000)
        self.assertAlmostEqual(after["cash"], before["cash"] + 30000)
        for same in ("profit", "return"):
            self.assertAlmostEqual(after[same], before[same])
        self.assertAlmostEqual(after["today"]["amount"], 0)
        self.assertEqual(after["use"]["daily_loss"], 0)
        self.assertEqual((after["start"], after["added"]), (25000, 35000))
        self.assertAlmostEqual(line["points"][-1]["sp500"], 60000)    # the made-up market stands still
        self.assertAlmostEqual(line["rows"]["account"]["return"], after["return"])
        self.assertAlmostEqual(line["points"][-1]["account"] - line["points"][-1]["put_in"], after["profit"])
        points = self.send("GET", "autotrader/today")["points"]
        self.assertEqual((points[0]["put_in"], points[-1]["put_in"]), (30000, 60000))    # so the gain in the chart doesn't jump
        self.assertAlmostEqual(points[-1]["account"] - points[0]["account"], 30000)
        self.assertAlmostEqual(points[-1]["sp500"] - points[0]["sp500"], 30000)
        self.assertIn("You added $30,000.00 in cash.", self.log())
        self.assertEqual(self.send("GET", "portfolio"), manual)

    def test_bad_amounts_of_cash(self):
        self.send("POST", "autotrader/cash", {"amount": 100}, status=404)    # no account yet
        self.send("POST", "autotrader", {"start": 1000, "starters": False})
        for bad in (0, -5, 0.001, 1e10, "x"):
            self.send("POST", "autotrader/cash", {"amount": bad}, status=422)
        self.assertEqual(self.send("GET", "autotrader/account")["total"], 1000)

    def test_added_cash_and_the_daily_loss_limit(self):
        self.begin(limits={"position": 50, "invested": 100, "sector": 100, "daily_loss": 2, "stop_loss": 0}, size=50)
        self.check(3)
        self.prices["AAA"] = 96.0    # 4% of the account
        self.send("POST", "autotrader/cash", {"amount": 100})
        self.check()
        self.assertEqual(self.state(), "paused")

    def test_withdrawn_cash_is_no_loss(self):
        self.begin(limits={"position": 50, "invested": 100, "sector": 100, "daily_loss": 3, "stop_loss": 0}, size=50)
        self.check()    # the order waits
        waiting, = self.orders()
        reply = self.send("POST", "autotrader/cash", {"kind": "remove", "amount": 25000}, status=400)["detail"]
        self.assertIn("set aside for orders", reply)
        self.check(2)
        self.prices["AAA"] = 102.0    # a loss of about 1.5% of the account
        self.check()
        before = self.send("GET", "autotrader/account")
        self.assertLess(before["return"], -0.01)
        self.send("POST", "autotrader/cash", {"kind": "remove", "amount": round(before["cash"] + 0.01, 2)}, status=400)
        self.assertEqual(self.send("POST", "autotrader/cash", {"kind": "remove", "amount": 12000}), {"amount": -12000})
        self.check()
        self.assertEqual(self.state(), "running")    # the same loss of a smaller account isn't past the limit
        after = self.send("GET", "autotrader/account")
        self.assertAlmostEqual(after["cash"], before["cash"] - 12000)
        self.assertAlmostEqual(after["profit"], before["profit"])
        self.assertAlmostEqual(after["today"]["percent"], before["today"]["percent"])
        self.assertAlmostEqual(after["use"]["daily_loss"], before["use"]["daily_loss"])
        self.assertAlmostEqual(after["strategies"][0]["return"], before["strategies"][0]["return"])
        self.assertEqual((after["added"], after["withdrawn"]), (0, 12000))
        points = self.send("GET", "autotrader/today")["points"]
        self.assertAlmostEqual(points[-1]["account"] - points[-1]["put_in"], after["profit"])
        self.assertAlmostEqual(points[-1]["sp500"] - points[-1]["put_in"], 0)
        self.assertIn("You withdrew $12,000.00 in cash.", self.log())

    def test_withdrawing_everything(self):
        self.send("POST", "autotrader/cash", {"kind": "remove", "amount": 1}, status=404)
        self.send("POST", "autotrader", {"start": 1000, "starters": False})
        self.send("POST", "autotrader/cash", {"kind": "remove", "amount": 1000})
        self.send("POST", "autotrader/cash", {"kind": "remove", "amount": 0.01}, status=400)
        now = self.send("GET", "autotrader/account")
        self.assertEqual((now["total"], now["return"]), (0, 0))

    def test_the_market_gets_the_same_cash(self):
        self.assertEqual(market_line([60, 120, 180], [10, 20, 40], 100, [(90, -50)]), [100, 150, 300])
        self.assertEqual(market_line([60, 120, 180], [10, 20, 40], 100, [(30, 7), (90, 40), (500, 8)]), [100, 240, 488])
        self.assertEqual(day_line([60, 120, 180], {}, {}, 148, [], [(30, 7), (90, 40), (500, 8)]), [100, 140, 140])

    def test_no_line_from_before_the_account(self):
        self.now = at("17:00")
        self.begin()
        self.assertEqual(self.send("GET", "autotrader/today"), {"day": "2026-03-11", "points": [], "missing": []})

    def test_the_line_undoes_each_trade(self):
        order = lambda t, side, qty, fill: {"closed": t, "side": side, "symbol": "AAA", "qty": qty, "fill": fill}
        bars = {"AAA": [(t, price) for t, price in ((60, 10), (120, 11), (180, 12), (300, 14))]}    # one minute without a trade
        filled = [order(120, "buy", 5, 11), order(240, "sell", 5, 12)]
        self.assertEqual(day_line([60, 120, 180, 240, 300], bars, {}, 105, filled), [100, 100, 105, 105, 105])
        self.assertEqual(day_line([0, 60, 300], bars, {"AAA": 2}, 1, []), [21, 21, 29])

    def test_an_older_file_keeps_everything(self):
        old_file(self.path)
        self.frames["CCC"] = self.frames["AAA"]
        before = self.send("GET", "portfolio")
        with closing(sqlite3.connect(self.path)) as con:
            tables = [t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            rows = {t: con.execute(f"SELECT * FROM {t}").fetchall() for t in tables if t not in ("portfolios", "automatic_accounts", "sqlite_sequence")}
        self.begin()
        self.check(4)
        self.send("POST", "autotrader/state", {"state": "stopped"})
        with closing(sqlite3.connect(self.path)) as con:
            for t, old in rows.items():
                where = " WHERE portfolio = 1" if "portfolio" in [c[1] for c in con.execute(f"PRAGMA table_info({t})")] else ""
                self.assertEqual(sorted(con.execute(f"SELECT * FROM {t}{where}").fetchall()), sorted(old), t)
        self.assertEqual(self.send("GET", "portfolio"), before)


class Rules(unittest.TestCase):
    def setUp(self):
        moves = np.random.default_rng(3).normal(0.0003, 0.02, (900, 4))
        self.closes = pd.DataFrame(100 * np.exp(np.cumsum(moves, axis=0)), index=DAYS[-900:], columns=list("ABCD"))

    def test_same_numbers_as_the_rest_of_the_app(self):
        a = self.closes.A.tolist()
        self.assertAlmostEqual(rsi_table(self.closes.to_numpy(), 14)[-1, 0], alerts.rsi(a))
        ready = KINDS["average"].prepare({"fast": 20, "slow": 50, "fresh": 3}, self.closes)
        self.assertAlmostEqual(ready["slow"][-1, 0], average(a, 50)[-1])

    def test_no_signal_sees_the_future(self):
        for key in ("average", "rsi", "momentum"):
            kind = KINDS[key]
            settings = checked(kind, {}, MODELS)
            whole = kind.prepare(settings, self.closes)
            for row in (400, 555, 700):
                part = kind.prepare(settings, self.closes.iloc[:row + 1])
                for held in (set(), {"A", "B"}):
                    self.assertEqual(kind.decide(whole, row, held), kind.decide(part, row, held))

    def test_risk_checks(self):
        limits, sector = risk.Limits(), {"A": "Tech", "B": "Tech", "C": "Tech", "D": None}.get
        now = lambda **more: risk.Snapshot(**{"equity": 10000, "cash": 5000, "values": {}, **more})
        code = lambda snap, symbol="A", cost=900: (risk.check_buy(limits, snap, symbol, cost, sector) or ("ok",))[0]
        self.assertEqual(code(now()), "ok")
        self.assertEqual(code(now(), cost=1001), "position")
        self.assertEqual(code(now(cash=800)), "cash")
        self.assertEqual(code(now(values={"A": 5})), "held")
        self.assertEqual(code(now(trades_today=5)), "trades")
        self.assertEqual(code(now(loss_today=0.02)), "daily loss")
        self.assertEqual(code(now(blocked=True)), "daily loss")
        self.assertEqual(code(now(values={"B": 1200, "C": 1000})), "sector")
        self.assertEqual(code(now(values={"X": 7200})), "invested")
        self.assertEqual(code(now(), "D"), "sector unknown")
        self.assertEqual(code(now(values={str(i): 1 for i in range(10)})), "positions")

    def test_costs_always_hurt(self):
        limits = risk.Limits()
        for side in ("buy", "sell"):
            each, costs = risk.fill(side, 100, 10, limits)
            self.assertAlmostEqual(costs, 1 + 0.75)
            self.assertEqual(each > 100, side == "buy")
        self.assertGreater(risk.fill("sell", 0.1, 1, limits)[0], 0)
        qty = risk.shares_for(25000, 50, 33.3, limits)    # the account's limit wins over the strategy's
        self.assertLessEqual(risk.fill("buy", 33.3, qty, limits)[0] * qty, 2500)

    def test_forecasts_need_a_rise_and_enough_certainty(self):
        kind = KINDS["forecast"]
        settings = checked(kind, {}, MODELS)
        first = int(kind.rows(self.closes)[0][-1])
        told = {(first, "A"): (0.02, 0.60), (first, "B"): (0.02, 0.51), (first, "C"): (0.001, 0.9), (first, "D"): (-0.01, 0.4)}
        ready = kind.prepare(settings, self.closes, told)
        found = {s.symbol: s.action for s in kind.decide(ready, len(self.closes) - 1, {"D"})}
        self.assertEqual(found, {"A": "buy", "B": "hold", "C": "hold", "D": "sell"})


class Past(unittest.TestCase):
    def run_test(self, frames, key="average", **settings):
        kind = KINDS[key]
        return history.test(key, checked(kind, settings, MODELS), list(frames), 10, risk.Limits(), 2, frames, frame(np.linspace(300, 500, len(DAYS))), lambda s: s, 0.04)

    def setUp(self):
        moves = np.random.default_rng(5).normal(0.0004, 0.015, (len(DAYS), 5))
        self.frames = {s: frame(100 * np.exp(np.cumsum(moves[:, i]))) for i, s in enumerate("ABCDE")}

    def test_all_figures_are_there(self):
        for key in ("average", "rsi", "momentum"):
            r = self.run_test(self.frames, key)
            self.assertEqual({len(v) for v in r["lines"].values()}, {len(r["times"])})
            self.assertEqual(r["periods"][0]["from"], r["times"][1])
            self.assertGreater(r["facts"]["yours"]["trades"], 0)
            growth = np.prod([1 + p["return"] for p in r["periods"]])
            self.assertAlmostEqual(r["rows"]["walk"]["return"], growth - 1)

    def test_the_end_does_not_change_what_came_before(self):
        whole = self.run_test(self.frames)
        kind, settings = KINDS["average"], whole["settings"]
        cut = {s: f.iloc[:-100] for s, f in self.frames.items()}
        market = frame(np.linspace(300, 500, len(DAYS)))
        values = []
        for frames, market in ((self.frames, market), (cut, market.iloc[:-100])):
            prices = history.Prices(frames, market)
            values.append(history.simulate(kind, kind.prepare(settings, prices.closes), settings, prices, 1000, 1400, risk.Limits(), 10, lambda s: s)[0])
        np.testing.assert_allclose(*values)

    def test_trades_at_the_next_open_with_costs(self):
        closes = crossing()
        closes = np.r_[closes[60:], [105.0] * 60]
        f = frame(closes)
        f.iloc[len(closes) - 60, f.columns.get_loc("Open")] = 107.0
        prices = history.Prices({"A": f}, frame(np.full(len(DAYS), 500.0)))
        kind, settings = KINDS["average"], checked(KINDS["average"], {}, MODELS)
        first = len(closes) - 62
        values, trades, still, _ = history.simulate(kind, kind.prepare(settings, prices.closes), settings, prices, first, len(closes) - 1, risk.Limits(), 10, lambda s: s)
        self.assertEqual([t["bought"] for t in trades + still], [DAYS[-60].strftime("%Y-%m-%d")])
        qty = risk.shares_for(25000, 10, 107.0, risk.Limits())
        self.assertAlmostEqual(values[3], 25000 - qty * (risk.fill("buy", 107.0, qty, risk.Limits())[0] - 105))

    def test_too_few_prices(self):
        with self.assertRaises(ValueError):
            self.run_test({s: f.iloc[-300:] for s, f in self.frames.items()})


if __name__ == "__main__":
    unittest.main()
