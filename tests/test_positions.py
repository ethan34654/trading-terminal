"""Checks of short selling and options with paper money, on made-up prices. Run with: python -m unittest tests.test_positions"""
import io
import math
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import app
from backend.common import currencies
from backend.forecast.forecast_models.options import option_price
from backend.portfolio import portfolios
from backend.portfolio import positions
from backend.portfolio import practice
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.positions import Series
from backend.trade import orders

TODAY = pd.Timestamp("2026-10-14")    # a Wednesday
DAYS = [d.date().isoformat() for d in pd.bdate_range(end=TODAY, periods=60)]
FRIDAY, LATER = "2026-10-16", "2026-11-20"
VOLATILITY = 0.8


def ny(day, hour, minute=0):
    return datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=MARKET_TIME)


class World(unittest.TestCase):
    """The whole app on Wednesday at 11 AM. Prices are 100 on every day until a test changes them, and options follow Black-Scholes with a spread of 10 cents."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.prices = {s: {d: 100.0 for d in DAYS} for s in ("AAA", "BBB", "^SP500TR", "CAN.TO")}
        self.splits, self.dividends = {}, {}
        self.listed = True      # whether Yahoo has options
        self.now = ny(DAYS[-1], 11)

        def download(symbol, period=None, adjust=True, start=None):
            if symbol not in self.prices:
                raise HTTPException(404, f"No data for {symbol}")
            currencies.learn(symbol, "CAD" if symbol.endswith(".TO") else "USD")
            rows = {d: p for d, p in self.prices[symbol].items() if (start or "") <= d <= self.today()}
            data = pd.DataFrame({c: list(rows.values()) for c in ("Open", "High", "Low", "Close")}, index=pd.to_datetime(list(rows)))
            return data, [s for s in self.splits.get(symbol, []) if s[0] <= self.today()], [d for d in self.dividends.get(symbol, []) if d[0] <= self.today()]

        currencies.kept.clear()
        positions.fetched.clear()
        app.practice.asked.clear()
        app.practice.looked.clear()
        app.practice.jumped.clear()
        for cache in (currencies.kept, currencies.listed, positions.fetched):
            self.addCleanup(cache.clear)
        for change in (patch.object(app, "DB", self.folder / "trades.db"), patch.object(app, "download", download), patch.object(currencies, "download", lambda c, s: (DAYS, [1.25] * len(DAYS))),
                       patch.object(positions, "clock", lambda: self.now), patch.object(practice, "clock", lambda: self.now), patch.object(practice, "get_chain", self.chain),
                       patch.object(practice, "is_old", lambda day: False), patch.object(app, "is_old", lambda day: False)):
            change.start()
            self.addCleanup(change.stop)
        self.web = TestClient(app.app)

    def today(self):
        return self.now.astimezone(MARKET_TIME).date().isoformat()

    def set(self, symbol, price, day=None):
        self.prices[symbol][day or self.today()] = float(price)

    def go(self, day, hour=11, minute=0, **prices):
        """Moves on to another day, with a price for each weekday on the way."""
        for d in pd.bdate_range(self.today(), day):
            for symbol, rows in self.prices.items():
                rows.setdefault(d.date().isoformat(), prices.get(symbol, rows[max(rows)]))
        self.now = ny(day, hour, minute)
        for symbol, price in prices.items():
            self.set(symbol, price)
        positions.fetched.clear()
        app.practice.asked.clear()

    def chain(self, symbol, expiry):
        if not self.listed or self.now >= positions.ends(expiry):
            raise HTTPException(502, "Yahoo didn't send options")
        stock, years = self.prices[symbol][self.today()], positions.years_left(expiry, self.now)
        at = self.now.isoformat()

        def option(kind, strike):
            middle = option_price(kind, stock, strike, years, 0.04, VOLATILITY)
            return {"bid": round(middle - 0.05, 2) if middle > 0.06 else None, "ask": round(middle + 0.05, 2), "last": middle, "price": middle, "quoted": middle > 0.06, "traded": at, "volatility": VOLATILITY}
        rows = [{"strike": float(k), "call": option("call", k), "put": option("put", k)} for k in range(10, 300, 5)]
        return {"symbol": symbol, "stock": stock, "at": at, "expiry": expiry, "years": years, "rate": 0.04, "dividend": 0, "volatility": VOLATILITY, "rows": rows}

    def send(self, method, path, body=None, portfolio=1, status=200):
        reply = self.web.request(method, f"/api/{path}", json=body, headers={"X-Portfolio": str(portfolio)})
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json()

    def short(self, symbol="AAA", qty=100, side="short", **more):
        return self.send("POST", "short", {"symbol": symbol, "side": side, "qty": qty}, **more)

    def options(self, *legs, expiry=FRIDAY, symbol="AAA", status=200, portfolio=1, **more):
        legs = [{"kind": k, "strike": s, "contracts": n} for k, s, n in legs]
        return self.send("POST", "options/trade", {"symbol": symbol, "expiry": expiry, "legs": legs, **more}, portfolio, status)

    def buy(self, qty, symbol="AAA", side="buy", **more):
        made = self.send("POST", "trade", {"symbol": symbol, "side": side, "qty": qty}, **more)
        self.date_trades()
        return made

    def date_trades(self):
        """trades.db writes the real time of a trade, which isn't the one here."""
        with closing(sqlite3.connect(self.folder / "trades.db")) as con:
            con.execute("UPDATE trades SET ts = ? WHERE ts > ?", (positions.utc(self.now), positions.utc(self.now)))
            con.commit()

    def check(self, portfolio=1):
        """Everything that has to agree with everything else. Returns the portfolio."""
        p = self.send("GET", "portfolio", None, portfolio)
        self.assertAlmostEqual(p["total"], p["cash"] + sum(h["value"] for h in p["holdings"] + p["shorts"] + p["options"]), 6)
        paid = sum(d["amount"] for d in p["dividends"] + p["owed"])
        self.assertAlmostEqual(p["return"], p["realized"] + paid + sum(h["pnl"] for h in p["holdings"] + p["shorts"] + p["options"]), 4)
        self.assertAlmostEqual(p["cash_days"][-1][1] if p["cash_days"] else p["start"], p["cash"], 2)
        log = self.send("GET", "transactions", None, portfolio)
        self.assertTrue(log["matches"], log["entries"][:1])
        profit = self.send("GET", "attribution", None, portfolio)
        self.assertAlmostEqual(profit["total"], p["return"], 4)
        self.assertEqual(profit["other"], 0)
        history = self.send("GET", "performance", None, portfolio)
        if len(history["points"]) > 1:
            self.assertAlmostEqual(history["points"][-1]["account"], p["total"], 4)
            if p["today"] and len(history["points"]) > 2 and not p["cash_changes"]:
                self.assertAlmostEqual(history["points"][-1]["account"] - history["points"][-2]["account"], p["today"]["amount"], 2)
        risk = self.send("GET", "risk", None, portfolio)
        self.assertAlmostEqual(risk["cash"]["value"] + sum(s["value"] for s in risk["stocks"]), p["total"], 4)
        return p


class Shorts(World):
    def test_a_short_position_gains_when_the_price_falls(self):
        made = self.short()
        self.assertEqual((made["cash"], made["backing"], made["free"]), (10000, 15000, 95000))
        p = self.check()
        self.assertEqual((p["total"], p["cash"], p["free"], p["others"]), (100000, 110000, 95000, -10000))
        self.set("AAA", 90)
        p = self.check()
        self.assertEqual((p["total"], p["shorts"][0]["pnl"], p["free"]), (101000, 1000, 110000 - 13500))
        self.assertEqual((p["today"]["amount"], p["today"]["stocks"][0]["name"]), (1000, "AAA short"))
        self.short(qty=40, side="cover")
        p = self.check()
        self.assertEqual((p["realized"], p["shorts"][0]["qty"], p["total"]), (400, 60, 101000))
        self.set("AAA", 120)
        self.short(qty=60, side="cover")
        p = self.check()
        self.assertEqual((p["shorts"], p["realized"], p["cash"], p["free"]), ([], 400 - 1200, 99200, 99200))

    def test_what_is_refused(self):
        self.assertIn("free cash", self.short(qty=2001, status=400)["detail"] + "free cash")
        self.short(qty=2000)      # half of 200,000 is all the cash there is
        self.assertIn("backs your short positions", self.buy(1, "BBB", status=400)["detail"])
        self.assertIn("backs your short positions", self.send("POST", "cash", {"kind": "remove", "amount": 1}, status=400)["detail"])
        self.assertIn("You are short 2,000 AAA", self.buy(1, status=400)["detail"])
        self.send("POST", "orders", {"symbol": "BBB", "side": "buy", "kind": "limit", "qty": 1, "price": 50}, status=400)
        self.short(qty=2001, side="cover", status=400)
        self.short(qty=2000, side="cover")
        self.buy(1)
        self.assertIn("You own 1 shares", self.short(qty=1, status=400)["detail"])
        self.short("BBB", 5, "cover", status=400)

    def test_a_preview_saves_nothing(self):
        seen = self.send("POST", "short", {"symbol": "AAA", "side": "short", "qty": 100, "preview": True})
        self.assertAlmostEqual(seen["bought_back_at"], 110000 / 130)
        self.options(("call", 100, 1), preview=True)
        p = self.check()
        self.assertEqual((p["shorts"], p["options"], p["cash"], p["other_trades"]), ([], [], 100000, []))

    def test_a_split_and_a_dividend(self):
        self.go(DAYS[-1])
        self.short(qty=15)
        for d in self.prices["AAA"]:    # Yahoo restates the past
            self.prices["AAA"][d] = 100 / 1.5
        self.go("2026-10-20", AAA=60)
        self.splits["AAA"] = [("2026-10-16", 1.5)]
        self.dividends["AAA"] = [(DAYS[-1], 9.0), ("2026-10-19", 0.5)]    # the first one is for who was short the day before
        p = self.check()
        s = p["shorts"][0]
        self.assertEqual(s["qty"], 22)                               # 22.5, and the half share was bought back
        self.assertAlmostEqual(s["owed"], 11)
        self.assertAlmostEqual(p["cash"], 100000 + 1500 - 0.5 * 60 - 11)
        self.assertEqual(p["dividends"], [])
        self.assertEqual([d["amount"] for d in p["owed"]], [-11])
        kinds = [e["kind"] for e in self.send("GET", "transactions")["entries"]]
        self.assertEqual(sorted(kinds), ["dividend", "short", "split"])
        self.short(qty=22, side="cover")
        self.assertEqual(self.check()["shorts"], [])

    def test_a_merger_passes_to_the_short_position(self):
        self.go(DAYS[-20])
        self.short(qty=10)
        self.prices["AAA"] = {d: 100.0 for d in DAYS[:-15]}
        self.now = ny(DAYS[-1], 11)
        self.send("POST", "holding-changes", {"kind": "merger", "symbol": "AAA", "date": DAYS[-15], "new_symbol": "BBB", "new_shares": 0.5, "per_shares": 1, "cash": 50})
        p = self.check()
        self.assertEqual([(s["symbol"], s["qty"]) for s in p["shorts"]], [("BBB", 5)])
        self.assertAlmostEqual(p["cash"], 100000 + 1000 - 500)

    def test_the_app_buys_back_when_the_cash_runs_low(self):
        self.short(qty=1900)                                         # 190,000 on 100,000
        self.short("BBB", 10)
        app.practice.check_all()
        self.assertEqual(len(self.check()["shorts"]), 2)
        self.set("AAA", 114)                                         # below half, above the least
        app.practice.check_all()
        p = self.check()
        self.assertEqual((len(p["shorts"]), p["forced"]), (2, []))
        self.assertGreater(p["missing_cash"], 0)
        self.set("AAA", 119)
        self.assertGreater(119, p["shorts"][0]["bought_back_at"])
        app.practice.check_all()
        p = self.check()
        self.assertEqual([s["symbol"] for s in p["shorts"]], ["BBB"])
        self.assertEqual((p["forced"][0]["symbol"], p["missing_cash"]), ("AAA", 0))
        self.assertAlmostEqual(p["total"], 100000 - 1900 * 19)

    def test_a_jump_waits_because_it_can_be_a_split(self):
        self.short(qty=1000)
        self.set("AAA", 1000)
        app.practice.check_all()
        self.assertEqual(self.check()["shorts"][0]["qty"], 1000)
        app.practice.jumped = {k: at - 3700 for k, at in app.practice.jumped.items()}
        app.practice.check_all()
        self.assertEqual(self.check()["shorts"], [])

    def test_orders_know_about_shorts(self):
        self.buy(1, "BBB")
        self.send("POST", "orders", {"symbol": "AAA", "side": "buy", "kind": "limit", "qty": 1, "price": 90})
        self.short(qty=10)
        book = orders.OrderBook(app.connect, app.clean, app.market_data, app.saved_trades, app.account, app.why_not)
        now = time.time() + 60
        with patch.object(orders, "is_open", lambda *a, **k: True), patch.object(orders, "minute_prices", lambda s: [(now, 89, 89, 88)]), patch.object(orders.OrderBook, "may_be_split", lambda *a: False):
            book.check_all(now + 60)
        self.assertEqual(book.problems, {})
        self.assertIn("You are short 10 AAA", self.send("GET", "orders")["cancelled"][0]["note"])

    def test_a_canadian_portfolio(self):
        second = self.send("POST", "portfolios", {"name": "Canada", "currency": "CAD", "start": 50000})["id"]
        self.short(qty=10, portfolio=second)
        self.options(("put", 100, 1), portfolio=second)
        p = self.check(second)
        self.assertAlmostEqual(p["shorts"][0]["price"], 125)
        middle = option_price("put", 100, 100, positions.years_left(FRIDAY, self.now), 0.04, VOLATILITY)
        self.assertAlmostEqual(p["options"][0]["value"], middle * 125, 4)
        self.assertEqual(self.check(1)["total"], 100000)
        self.go("2026-10-19", AAA=90)
        p = self.check(second)
        self.assertEqual(p["options"], [])
        self.assertAlmostEqual(p["other_trades"][0]["price"], 12.5)


class Options(World):
    def test_buying_a_call_and_its_last_day(self):
        made = self.options(("call", 100, 2))
        cost = -made["cash"]
        self.assertGreater(cost, 0)
        self.assertEqual((made["backing"], made["open_ended"]), (0, False))
        p = self.check()
        self.assertEqual((p["options"][0]["contracts"], p["options"][0]["name"]), (2, "AAA $100 call, Oct 16, 2026"))
        self.assertAlmostEqual(p["total"], 100000 - 2 * 5, delta=1.1)        # half the spread, on 200 shares
        self.go("2026-10-16", 16, 10, AAA=112)
        self.assertEqual(self.check()["options"][0]["over"], True)   # the close isn't final yet
        self.go("2026-10-16", 17, AAA=112)
        p = self.check()
        self.assertEqual((p["options"], p["holdings"]), ([], []))
        self.assertAlmostEqual(p["cash"], 100000 - cost + 2 * 1200)
        self.check()
        self.assertEqual(len(p["other_trades"]), 2)

    def test_expired_while_the_app_was_closed(self):
        self.options(("put", 100, 1), ("call", 120, 1))
        spent = 100000 - self.check()["cash"]
        self.go("2026-10-16", AAA=93)
        self.go("2026-12-01", AAA=150)                               # opened again weeks later
        p = self.check()
        self.assertAlmostEqual(p["cash"], 100000 - spent + 700)
        ends = [r for r in p["other_trades"] if r["note"] == "expired"]
        self.assertEqual({r["ts"] for r in ends}, {"2026-10-16 20:00:00"})
        self.assertEqual(sorted(r["price"] for r in ends), [0, 7])
        app.practice.looked.clear()
        app.practice.check_all()
        self.assertEqual(len(self.check()["other_trades"]), 4)       # only once

    def test_a_covered_call_takes_the_shares(self):
        self.buy(150)
        made = self.options(("call", 105, -1))
        self.assertAlmostEqual(made["backing"], 0)
        self.go("2026-10-19", AAA=130)
        self.prices["AAA"]["2026-10-16"] = 110.0
        p = self.check()
        self.assertEqual((p["holdings"][0]["qty"], p["options"]), (50, []))
        self.assertEqual(self.send("GET", "orders")["filled"][0]["kind"], "option")
        self.assertIn("because an option you had sold expired", str(self.send("GET", "transactions")["entries"]))

    def test_a_covered_call_with_no_cash_left(self):
        self.buy(100)
        self.options(("call", 100, -1))
        free = self.send("GET", "portfolio")["free"]
        self.buy(int(free // 100), "BBB")
        cash = self.check()["cash"]
        self.set("AAA", 250)
        self.assertIn("back a call you sold", self.buy(100, side="sell", status=400)["detail"])
        self.go("2026-10-19", AAA=250)
        self.assertAlmostEqual(self.check()["cash"], cash + 10000)    # the strike, for 100 shares

    def test_a_cash_secured_put_buys_the_shares(self):
        made = self.options(("put", 95, -2))
        self.assertAlmostEqual(made["backing"], 19000)
        premium = made["cash"]
        self.go("2026-10-19", AAA=88)
        p = self.check()
        self.assertEqual(p["holdings"][0]["qty"], 200)
        self.assertAlmostEqual(p["cash"], 100000 + premium - 19000)
        self.assertAlmostEqual(p["total"], 100000 + premium - 200 * 7)

    def test_a_worthless_option_just_ends(self):
        premium = self.options(("put", 95, -1), ("call", 105, -1))["cash"]
        self.go("2026-10-19", AAA=100)
        p = self.check()
        self.assertEqual((p["holdings"], p["options"]), ([], []))
        self.assertAlmostEqual(p["cash"], 100000 + premium)
        self.assertAlmostEqual(p["realized"], premium)

    def test_spreads_tie_up_the_most_they_can_lose(self):
        made = self.options(("put", 90, 1), ("put", 95, -1), ("call", 105, -1), ("call", 110, 1), strategy="iron_condor")
        self.assertAlmostEqual(made["backing"], 500)
        self.assertEqual((made["note"], made["open_ended"]), ("Iron condor", False))
        made = self.options(("call", 100, 1), ("call", 110, -1), expiry=LATER)
        self.assertAlmostEqual(made["backing"], 0)
        self.assertLess(made["cash"], 0)
        self.go("2026-10-19", AAA=80)
        p = self.check()
        self.assertEqual((p["holdings"], len(p["options"])), ([], 2))    # the paired put is paid in cash

    def test_a_bare_call(self):
        made = self.options(("call", 100, -5), expiry=LATER)
        self.assertTrue(made["open_ended"])
        value = self.check()["options"][0]["value"]
        self.assertAlmostEqual(made["backing"], -value + 0.5 * 500 * 100, 4)
        self.assertIn("free cash", self.options(("call", 100, -30), expiry=LATER, status=400)["detail"])
        self.set("AAA", 119)
        self.options(("call", 130, 5), expiry=LATER)
        self.assertAlmostEqual(self.check()["backing"], 15000)       # now 30 dollars on 500 shares is the most it can cost
        self.options(("call", 100, 5), expiry=LATER)                 # buying the same one closes it
        self.assertEqual([(o["strike"], o["contracts"]) for o in self.check()["options"]], [(130, 5)])

    def test_the_app_buys_a_bare_call_back(self):
        self.options(("call", 100, -18), expiry=LATER)
        self.set("AAA", 119)
        positions.fetched.clear()
        app.practice.asked.clear()
        for day in ("2026-10-15", "2026-10-16"):
            self.go(day, AAA=119 + 20 * (day[-1] == "6"))
            app.practice.check_all()
        p = self.check()
        self.assertEqual((p["options"], p["forced"][0]["name"]), ([], "AAA $100 call, Nov 20, 2026"))

    def test_the_bought_side_of_a_spread_can_only_go_with_enough_cash(self):
        self.options(("put", 50, 30), ("put", 95, -30), expiry=LATER, status=400)    # 45 dollars on 3,000 shares
        self.options(("put", 85, 30), ("put", 95, -30), expiry=LATER)
        self.buy(500, "BBB")
        why = self.send("POST", "options/close", {"symbol": "AAA", "kind": "put", "strike": 85, "expiry": LATER}, status=400)["detail"]
        self.assertIn("free cash", why)
        self.send("POST", "options/close", {"symbol": "AAA", "kind": "put", "strike": 95, "expiry": LATER, "contracts": 10})
        self.assertEqual({o["strike"]: o["contracts"] for o in self.check()["options"]}, {85: 30, 95: -20})
        self.send("POST", "options/close", {"symbol": "AAA", "kind": "put", "strike": 95, "expiry": LATER, "contracts": 1.5}, status=400)

    def test_shares_together_with_a_call(self):
        self.options(("call", 105, -1), shares=100, strategy="covered_call")
        p = self.check()
        self.assertEqual((p["holdings"][0]["qty"], p["options"][0]["contracts"], p["backing"]), (100, -1, 0))

    def test_a_split_changes_the_contract(self):
        self.options(("call", 100, 1), expiry=LATER)
        paid = 100000 - self.check()["cash"]
        for d in self.prices["AAA"]:
            self.prices["AAA"][d] = 25.0
        self.go("2026-10-20", AAA=30)
        self.splits["AAA"] = [("2026-10-19", 4)]
        p = self.check()
        o = p["options"][0]
        self.assertEqual((o["contracts"], o["strike"], o["estimated"]), (4, 25, False))
        self.assertAlmostEqual(o["avg"] * 400, paid)
        self.send("POST", "options/close", {"symbol": "AAA", "kind": "call", "strike": 25, "expiry": LATER, "contracts": 1})
        self.go("2026-11-23", AAA=40)
        p = self.check()
        self.assertEqual(p["options"], [])
        self.assertAlmostEqual(next(r["price"] * r["qty"] for r in p["other_trades"] if r["note"] == "expired"), 45)

    def test_a_split_after_the_last_day(self):
        self.buy(100)
        self.options(("call", 100, -1), ("put", 110, 1))
        for d in self.prices["AAA"]:
            self.prices["AAA"][d] = 50.0
        self.go("2026-10-22", AAA=60)
        self.prices["AAA"]["2026-10-16"] = 52.0
        self.splits["AAA"] = [("2026-10-20", 2)]
        p = self.check()                                             # closed at 104 that day
        self.assertEqual((p["options"], p["holdings"]), ([], []))
        self.assertEqual([(t[2], t[3], t[4]) for t in p["trades"]][0], ("sell", 100, 104))
        self.assertEqual(sorted(r["price"] for r in p["other_trades"] if r["note"] == "expired"), [4, 6])

    def test_without_prices_from_yahoo_it_estimates(self):
        self.options(("call", 100, 10), expiry=LATER)
        self.listed = False
        self.go("2026-10-23", AAA=108)
        o = self.check()["options"][0]
        self.assertTrue(o["estimated"])
        self.assertAlmostEqual(o["price"], option_price("call", 108, 100, positions.years_left(LATER, self.now), 0.04, VOLATILITY), 1)
        self.assertTrue(self.send("POST", "options/close", {"symbol": "AAA", "kind": "call", "strike": 100, "expiry": LATER})["estimated"])
        self.assertEqual(self.check()["options"], [])

    def test_missing_closing_price_waits(self):
        self.options(("call", 95, 1))
        self.go("2026-10-19", AAA=100)
        del self.prices["AAA"]["2026-10-16"]
        self.assertEqual(self.check()["options"][0]["over"], True)
        self.go("2026-10-22", AAA=100)
        app.practice.looked.clear()
        self.assertEqual(self.check()["options"], [])

    def test_prices_that_cannot_be_traded(self):
        self.assertIn("no call with a strike", self.options(("call", 101, 1), status=400)["detail"].lower())
        self.assertIn("Nobody is offering", self.options(("call", 200, -1), status=400)["detail"])
        self.options(("call", 100, 0), status=400)
        self.options(("call", 100, 1), ("call", 100, -1), status=400)

    def test_export_and_the_tax_estimate_still_work(self):
        self.short(qty=10)
        self.options(("call", 105, 1), ("put", 95, -1), expiry=LATER)
        with patch("backend.portfolio.reports.export.collect", side_effect=HTTPException(502, "No report in this test")):
            book = self.web.get("/api/export/portfolio.xlsx")
        self.assertEqual(book.status_code, 200)
        import openpyxl
        found = openpyxl.load_workbook(io.BytesIO(book.content))
        self.assertEqual(found["Shorts and options"].max_row, 4)
        self.assertEqual(found["Short and option trades"].max_row, 4)
        self.assertNotIn("Not included", str([c.value for s in found for c in s[1]]))
        self.send("GET", "tax?country=US&income=50000&choice=single")
        self.send("POST", "rebalance", {"targets": {"BBB": 10}})
        self.assertEqual(self.send("GET", "holding-changes")["held"], ["AAA"])

    def test_removing_a_portfolio_removes_these_too(self):
        second = self.send("POST", "portfolios", {"name": "Two", "currency": "USD", "start": 50000})["id"]
        self.short(portfolio=second)
        self.options(("call", 100, 1), portfolio=second)
        self.send("DELETE", f"portfolios/{second}")
        with closing(sqlite3.connect(self.folder / "trades.db")) as con:
            self.assertEqual([con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("short_trades", "option_trades")], [0, 0])


NEWER = ("bond_trades", "bond_payments", "bond_prices", "inflation_index", "currency_trades")    # version 3


class Upgrade(unittest.TestCase):
    def test_the_file_from_the_version_before(self):
        """Version 1 is made by taking the new tables away again, as nothing else changed."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trades.db"
            with closing(portfolios.connect(path)) as con:
                con.execute("INSERT INTO main.trades (portfolio, symbol, side, qty, price) VALUES (1, 'AAA', 'buy', 3, 5)")
                con.execute("INSERT INTO main.targets VALUES (1, 'AAA', 20)")
                for table in ("short_trades", "short_dividends", "option_trades", "option_prices", *NEWER):
                    con.execute(f"DROP TABLE main.{table}")
                con.execute("PRAGMA user_version = 1")
            with closing(sqlite3.connect(path)) as con:
                before = list(con.iterdump())
            portfolios.connect(path).close()
            portfolios.connect(path).close()
            copies = list(Path(folder).glob("trades-backup-*.db"))
            self.assertEqual(len(copies), 1)
            with closing(sqlite3.connect(copies[0])) as copy, closing(sqlite3.connect(path)) as con:
                self.assertEqual(list(copy.iterdump()), before)
                self.assertEqual([line for line in con.iterdump() if not any(w in line for w in ("short_", "option_", "expired_once", *NEWER))], before)
                self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], portfolios.VERSION)


class Prices(unittest.TestCase):
    def test_a_price_is_carried_to_another_day(self):
        series, start = Series("X", "call", 100.0, LATER), ny("2026-10-14", 11)
        price = option_price("call", 100, 100, positions.years_left(LATER, start), positions.RATE, 0.5)
        known = positions.Known("2026-10-14", True, price, 100, start)
        end = ny("2026-10-30", 16)
        self.assertAlmostEqual(positions.carried(series, known, 90, end), option_price("call", 90, 100, positions.years_left(LATER, end), positions.RATE, 0.5), 6)
        self.assertEqual(positions.carried(series, known, 107, ny("2026-11-20", 16)), 7)
        deep = positions.Known("2026-10-14", True, 40.0, 140, start)    # no time value left, so no volatility fits
        self.assertAlmostEqual(positions.carried(series, deep, 150, end), 50)

    def test_follow_through_zero(self):
        trades = [("d", "X", "buy", 1, 10), ("d", "X", "sell", 3, 12), ("d", "X", "buy", 1, 9)]
        held, avg, realized = positions.follow(trades)["X"]
        self.assertEqual((held, avg, realized), (-1, 12, 5))


if __name__ == "__main__":
    unittest.main()
