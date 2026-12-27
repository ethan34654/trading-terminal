"""Checks of separate portfolios, the change of an older trades.db, and currencies, on made-up numbers.

Run with: python -m unittest tests.test_portfolios
"""
import io
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import app
from backend.common import currencies
from backend.portfolio import benchmarks
from backend.portfolio import portfolios
from backend.trade import alerts
from backend.trade import orders

DAYS = [d.date().isoformat() for d in pd.bdate_range(end=pd.Timestamp.now().normalize() - pd.offsets.BDay(1), periods=40)]
OLD_FILE = portfolios.FIRST_TABLES + ";CREATE TABLE watchlist (id INTEGER PRIMARY KEY, symbol TEXT UNIQUE)"


def old_file(path, tables=OLD_FILE):
    """A trades.db from before there were portfolios."""
    with closing(sqlite3.connect(path)) as con:
        con.executescript(tables + """;
            INSERT INTO trades VALUES (1, '2026-01-05 15:00:00', 'AAA', 'buy', 10, 100.25), (2, '2026-01-06 15:00:00', 'AAA', 'sell', 4, 110), (5, '2026-01-07 15:00:00', 'BBB', 'buy', 3, 50);
            INSERT INTO cash_changes VALUES (1, '2026-01-08 15:00:00', 250.5);
            INSERT INTO dividends VALUES ('BBB', '2026-02-02', 3, 0.5, 1.5), ('AAA', '2026-02-01', 6, 0.1, 0.6);
            INSERT INTO targets VALUES ('BBB', 40), ('AAA', 20);
            INSERT INTO reinvest_periods VALUES (1, '2026-01-01', NULL);
            INSERT INTO journal VALUES (1, 'Looks cheap', 'My note', 1);
            INSERT INTO watchlist VALUES (1, 'CCC')""")
        con.commit()


class File(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "trades.db"

    def copies(self):
        return sorted(self.path.parent.glob("trades-backup-*.db"))

    def test_an_older_account_becomes_the_first_portfolio(self):
        old_file(self.path)
        before = self.path.read_bytes()
        with closing(portfolios.connect(self.path)) as con:
            self.assertEqual(portfolios.saved(con), [portfolios.FIRST])
            self.assertEqual(con.execute("SELECT * FROM trades ORDER BY id").fetchall(),
                             [(1, "2026-01-05 15:00:00", "AAA", "buy", 10, 100.25, "USD", 100.25), (2, "2026-01-06 15:00:00", "AAA", "sell", 4, 110, "USD", 110),
                              (5, "2026-01-07 15:00:00", "BBB", "buy", 3, 50, "USD", 50)])
            self.assertEqual(con.execute("SELECT * FROM cash_changes").fetchall(), [(1, "2026-01-08 15:00:00", 250.5)])
            self.assertEqual(con.execute("SELECT * FROM dividends ORDER BY symbol").fetchall(), [("AAA", "2026-02-01", 6, 0.1, 0.6), ("BBB", "2026-02-02", 3, 0.5, 1.5)])
            self.assertEqual(con.execute("SELECT symbol, percent FROM targets ORDER BY place").fetchall(), [("BBB", 40), ("AAA", 20)])
            self.assertEqual(con.execute("SELECT note FROM trades JOIN journal ON trade_id = id").fetchall(), [("My note",)])
            self.assertEqual(con.execute("SELECT symbol FROM watchlist").fetchall(), [("CCC",)])
        self.assertEqual(len(self.copies()), 1)
        self.path.with_name("original.db").write_bytes(before)    # the copy still is the old file
        with closing(sqlite3.connect(self.copies()[0])) as copy, closing(sqlite3.connect(self.path.with_name("original.db"))) as original:
            self.assertEqual(list(copy.iterdump()), list(original.iterdump()))
        portfolios.connect(self.path).close()
        self.assertEqual(len(self.copies()), 1)    # only once

    def test_the_oldest_files_without_the_newer_tables_and_columns(self):
        with closing(sqlite3.connect(self.path)) as con:
            con.executescript("""
                CREATE TABLE trades (id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, symbol TEXT, side TEXT, qty INTEGER, price REAL);
                CREATE TABLE orders (id INTEGER PRIMARY KEY, placed REAL, symbol TEXT, side TEXT, kind TEXT, qty INTEGER, price REAL,
                    status TEXT DEFAULT 'waiting', since REAL, basis REAL, closed REAL, fill REAL, note TEXT DEFAULT '');
                INSERT INTO trades VALUES (1, '2026-01-05 15:00:00', 'AAA', 'buy', 1, 9), (2, '2026-01-06 15:00:00', 'AAA', 'buy', 1, 9);
                INSERT INTO orders (id, symbol, side, kind, qty, price, status, closed, fill) VALUES (1, 'AAA', 'buy', 'limit', 1, 10, 'filled', strftime('%s', '2026-01-06 15:00:00'), 9)""")
        with closing(portfolios.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT trade_id, limit_price, currency FROM orders").fetchall(), [(2, None, "USD")])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 2)

    def test_nothing_changes_if_the_copy_or_the_change_fails(self):
        old_file(self.path)
        before = self.path.read_bytes()
        with patch.object(Path, "replace", side_effect=OSError("disk full")), self.assertLogs("uvicorn.error"), self.assertRaises(HTTPException):
            portfolios.connect(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        with patch.dict(portfolios.REMADE, {"targets": "(portfolio INTEGER, wrong TEXT)"}), self.assertRaises(sqlite3.Error):
            portfolios.connect(self.path)
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 3)
            self.assertNotIn("portfolios", portfolios.table_names(con))
        with closing(portfolios.connect(self.path)) as con:    # and it works once the trouble is over
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 3)

    def test_many_requests_at_once_change_it_once(self):
        old_file(self.path)
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _: portfolios.connect(self.path).close(), range(24)))
        self.assertEqual(len(self.copies()), 1)
        with closing(portfolios.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 3)

    def test_a_new_file_needs_no_copy(self):
        with closing(portfolios.connect(self.path)) as con:
            self.assertFalse([t for t in portfolios.table_names(con) if "auto" in t])    # nothing of the former AutoTrader
        self.assertEqual(self.copies(), [])

    def test_the_former_autotraders_account_stays_in_the_file_unused(self):
        old_file(self.path)
        with closing(portfolios.connect(self.path)) as con:
            con.executescript("""
                INSERT INTO main.portfolios (id, name, currency, start) VALUES (2, 'AutoTrader account', 'USD', 25000), (3, 'Mine', 'CAD', 500);
                INSERT INTO main.trades (portfolio, symbol, side, qty, price) VALUES (2, 'EEE', 'buy', 7, 10);
                CREATE TABLE main.automatic_accounts (portfolio INTEGER PRIMARY KEY);
                INSERT INTO main.automatic_accounts VALUES (2);
                CREATE TABLE main.autotrader (id INTEGER PRIMARY KEY, portfolio INTEGER, state TEXT);
                INSERT INTO main.autotrader VALUES (1, 2, 'running')""")
            before = list(con.iterdump())
        with closing(portfolios.connect(self.path)) as con:
            self.assertEqual([p.id for p in portfolios.saved(con)], [1, 3])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 3)
            self.assertEqual(list(con.iterdump()), before)

    def test_writing_without_naming_a_portfolio_is_an_error(self):
        with closing(portfolios.connect(self.path)) as con:
            for table in portfolios.PERSONAL:
                with self.assertRaises(sqlite3.OperationalError):
                    con.execute(f"DELETE FROM {table}")


class Accounts(unittest.TestCase):
    """The whole app with made-up prices and exchange rates. A US dollar costs 1.25 Canadian dollars, and 1.50 from day 20 on."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.market = {"USA": (10.0, "USD"), "CAN.TO": (20.0, "CAD"), "LON.L": (500.0, "GBp"), "^SP500TR": (100.0, "USD")}
        self.dividends = {}

        def download(symbol, period=None, adjust=True, start=None):
            if symbol not in self.market:
                raise HTTPException(404, f"No data for {symbol}")
            price, unit = self.market[symbol]
            _, units = currencies.learn(symbol, unit)
            data = pd.DataFrame({c: price / units for c in ("Open", "High", "Low", "Close")}, index=pd.to_datetime(DAYS))
            return data, [], self.dividends.get(symbol, [])

        def rates(currency, start):
            per_dollar = {"CAD": (1.25, 1.5), "GBP": (0.5, 0.5), "EUR": (0.8, 0.8)}[currency]
            return DAYS, [per_dollar[i >= 20] for i in range(len(DAYS))]

        currencies.kept.clear()
        self.addCleanup(currencies.kept.clear)
        self.addCleanup(currencies.listed.clear)
        for change in (patch.object(app, "DB", self.folder / "trades.db"), patch.object(app, "download", download), patch.object(currencies, "download", rates)):
            change.start()
            self.addCleanup(change.stop)
        self.web = TestClient(app.app)

    def send(self, method, path, body=None, portfolio=None, status=200):
        reply = self.web.request(method, f"/api/{path}", json=body, headers={"X-Portfolio": str(portfolio)} if portfolio else {})
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json()

    def add(self, name="Canada", currency="CAD", start=10000):
        return self.send("POST", "portfolios", {"name": name, "currency": currency, "start": start})["id"]

    def earlier(self, day, symbol, qty, price, local, currency, portfolio):
        """A trade from the past."""
        with portfolios.use(portfolios.Portfolio(portfolio, "", "CAD", 0)), closing(app.connect()) as con:
            con.execute("INSERT INTO main.trades (portfolio, ts, symbol, side, qty, price, currency, local_price) VALUES (this_portfolio(), ?, ?, 'buy', ?, ?, ?, ?)",
                        (f"{day} 16:00:00", symbol, qty, price, currency, local))

    def test_portfolios_do_not_mix(self):
        second = self.add(currency="USD", start=500)
        self.send("POST", "trade", {"symbol": "USA", "side": "buy", "qty": 7})
        self.send("POST", "trade", {"symbol": "USA", "side": "buy", "qty": 2}, second)
        self.send("POST", "cash", {"kind": "add", "amount": 80}, second)
        self.send("POST", "rebalance", {"targets": {"USA": 10}}, second)
        self.send("PUT", "reinvest", {"on": True}, second)
        self.send("PUT", "journal/2", {"reason": "Other", "note": "Mine"}, second)
        self.send("PUT", "journal/2", {"reason": "Other", "note": "Mine"}, 1, status=404)
        order = self.send("POST", "orders", {"symbol": "USA", "side": "buy", "kind": "limit", "qty": 1, "price": 5}, second)
        self.send("DELETE", f"orders/{order['id']}", None, 1, status=409)

        one, two = self.send("GET", "portfolio", None, 1), self.send("GET", "portfolio", None, second)
        self.assertEqual(([h["qty"] for h in one["holdings"]], one["cash"], one["total"]), ([7], 99930, 100000))
        self.assertEqual(([h["qty"] for h in two["holdings"]], two["cash"], two["total"], two["return"]), ([2], 560, 580, 0))
        self.assertEqual((len(one["cash_changes"]), len(two["cash_changes"])), (0, 1))
        self.assertEqual((self.send("GET", "targets", None, 1), self.send("GET", "targets", None, second)), ({}, {"USA": 10}))
        self.assertEqual([self.send("GET", "reinvest", None, p)["on"] for p in (1, second)], [False, True])
        self.assertEqual([len(self.send("GET", "journal", None, p)["trades"]) for p in (1, second)], [1, 1])
        self.assertEqual([self.send("GET", "orders", None, p)["counts"]["waiting"] for p in (1, second)], [0, 1])
        self.send("POST", "trade", {"symbol": "USA", "side": "sell", "qty": 3}, second, status=400)    # has 2, the other one 7

        both = self.send("GET", "portfolios/values")
        self.assertEqual([p["total"] for p in both["portfolios"]], [100000, 580])
        self.assertAlmostEqual(both["together"], 100580)

    def test_the_cookie_chooses_too_and_the_header_wins(self):
        second = self.add()
        self.web.cookies.set(portfolios.CHOICE, str(second))
        self.assertEqual(self.send("GET", "portfolio")["currency"], "CAD")
        self.assertEqual(self.send("GET", "portfolio", None, 1)["currency"], "USD")
        page = self.web.get("/").text
        self.assertIn(f'const shownPortfolio = {{"id": {second}, "name": "Canada", "currency": "CAD", "start": 10000.0}}', page)
        self.web.cookies.set(portfolios.CHOICE, "77")
        self.assertEqual(self.send("GET", "portfolio")["currency"], "USD")
        self.send("GET", "portfolio", None, 77, status=410)

    def test_names(self):
        self.add("Canada")
        self.send("POST", "portfolios", {"name": " canada ", "currency": "USD", "start": 5}, status=400)
        self.send("POST", "portfolios", {"name": "Other", "currency": "XXX", "start": 5}, status=400)
        self.send("PUT", "portfolios/1", {"name": "Canada"}, status=400)
        self.assertEqual(self.send("PUT", "portfolios/1", {"name": "  My   own "})["name"], "My own")
        text = "</script><b>"
        self.send("PUT", "portfolios/1", {"name": text})
        self.assertNotIn(text, self.web.get("/").text)

    def test_removing_one_keeps_a_copy_and_the_others(self):
        second = self.add()
        self.send("POST", "trade", {"symbol": "USA", "side": "buy", "qty": 7}, 1)
        self.send("POST", "trade", {"symbol": "USA", "side": "buy", "qty": 2}, second)
        for trade in (1, 2):
            self.send("PUT", f"journal/{trade}", {"note": "Why"}, trade if trade == 1 else second)
        self.send("DELETE", "portfolios/1", status=400)
        gone = self.send("DELETE", f"portfolios/{second}")
        with closing(sqlite3.connect(self.folder / gone["copy"])) as copy:
            self.assertEqual(copy.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 2)
        with closing(app.connect()) as con:
            self.assertEqual(con.execute("SELECT portfolio, qty FROM main.trades").fetchall(), [(1, 7)])
            self.assertEqual(con.execute("SELECT trade_id FROM journal").fetchall(), [(1,)])
        self.send("GET", "portfolio", None, second, status=410)
        self.assertGreater(self.add("Again"), second)    # an old page can't reach a newer one by its number

    def test_a_canadian_portfolio_with_an_american_stock(self):
        second = self.add()
        self.earlier(DAYS[5], "USA", 10, 8 * 1.25, 8, "USD", second)
        p = self.send("GET", "portfolio", None, second)
        held = p["holdings"][0]
        self.assertEqual((held["price"], held["local_price"], held["value"]), (15, 10, 150))    # 10 US dollars at 1.5
        self.assertAlmostEqual(held["pnl"], 50)            # paid 10 Canadian dollars a share, now 15
        self.assertAlmostEqual(held["rate_pnl"], 20)       # the 80 US dollars it cost are worth 120 now instead of 100
        self.assertAlmostEqual(held["local_avg"], 8)
        self.assertAlmostEqual(p["cash"], 10000 - 100)
        self.assertAlmostEqual(p["total"], 10050)
        points = {x["time"]: x for x in self.send("GET", "performance", None, second)["points"]}
        self.assertAlmostEqual(points[DAYS[19]]["account"], 10000 - 100 + 125)
        self.assertAlmostEqual(points[DAYS[20]]["account"], 10050)
        self.assertAlmostEqual(points[DAYS[19]]["sp500"], 10000)
        self.assertAlmostEqual(points[DAYS[20]]["sp500"], 12000)    # the index stood still, but the dollar rose
        gained = self.send("GET", "attribution", None, second)
        self.assertAlmostEqual(gained["total"], 50)
        self.assertEqual(gained["other"], 0)

    def test_buying_abroad_pays_in_the_portfolios_currency(self):
        trade = self.send("POST", "trade", {"symbol": "CAN.TO", "side": "buy", "qty": 3})
        self.assertAlmostEqual(trade["price"], 20 / 1.5)
        self.assertEqual((trade["local_price"], trade["currency"]), (20, "CAD"))
        self.assertAlmostEqual(self.send("GET", "portfolio")["cash"], 100000 - 40)
        trade = self.send("POST", "trade", {"symbol": "LON.L", "side": "buy", "qty": 1})    # 500 pence are 5 pounds or 10 dollars
        self.assertAlmostEqual(trade["price"], 10)
        self.assertAlmostEqual(trade["local_price"], 5)
        second = self.add(start=100)
        self.send("POST", "trade", {"symbol": "USA", "side": "buy", "qty": 7}, second, status=400)    # 70 US dollars are 105 Canadian
        self.send("POST", "trade", {"symbol": "USA", "side": "buy", "qty": 6}, second)

    def test_dividends_use_the_rate_from_before_their_day(self):
        second = self.add()
        self.earlier(DAYS[5], "USA", 10, 12.5, 10, "USD", second)
        self.dividends["USA"] = [(DAYS[20], 1.0)]    # the first day at 1.5
        paid = self.send("GET", "portfolio", None, second)["dividends"]
        self.assertEqual([d["amount"] for d in paid], [12.5])

    def test_orders_wait_in_the_stocks_currency_and_fill_in_the_right_portfolio(self):
        second = self.add()
        self.send("POST", "orders", {"symbol": "LON.L", "side": "buy", "kind": "limit", "qty": 1, "price": 5}, second, status=400)
        self.send("POST", "orders", {"symbol": "USA", "side": "buy", "kind": "stop", "qty": 5, "price": 9}, second, status=400)    # below 10 dollars, not below 15
        self.send("POST", "orders", {"symbol": "USA", "side": "buy", "kind": "limit", "qty": 1000, "price": 9}, second, status=400)    # 13,500
        self.send("POST", "orders", {"symbol": "USA", "side": "buy", "kind": "limit", "qty": 5, "price": 9}, second)
        book = orders.OrderBook(app.connect, app.clean, app.market_data, app.saved_trades, app.account, app.why_not)
        now = time.time() + 60
        with patch.object(orders, "is_open", lambda *a, **k: True), patch.object(orders, "minute_prices", lambda s: [(now, 9.5, 9.6, 8.9)]):
            book.check_all(now + 60)
        self.assertEqual(book.problems, {})
        self.assertEqual(self.send("GET", "portfolio", None, 1)["trades"], [])
        ts, symbol, side, qty, price, _, currency, local = self.send("GET", "portfolio", None, second)["trades"][0]
        self.assertEqual((symbol, side, qty, currency, local), ("USA", "buy", 5, "USD", 9))
        self.assertAlmostEqual(price, 13.5)
        filled = self.send("GET", "orders", None, second)["filled"]
        self.assertEqual([(o["fill"], o["currency"], o["kind"]) for o in filled], [(9, "USD", "limit")])

    def test_an_alert_is_checked_and_shown_in_every_portfolio(self):
        second = self.add()
        self.earlier(DAYS[25], "USA", 1, 30, 20, "USD", second)
        book = alerts.AlertBook(app.connect, app.clean, app.download, app.portfolio, app.performance, app.risk)
        with portfolios.use(portfolios.Portfolio(second, "Canada", "CAD", 10000)):    # the app's own one would ask Yahoo
            book.create(alerts.NewAlert(symbol="USA", kind="price_above", target=11))
            loss = book.create(alerts.NewAlert(symbol="USA", kind="loss", target=55))
        self.assertEqual(loss["reading"], "-50.0% from your cost")
        self.market["USA"] = (12.0, "USD")
        book.check(time.time())
        self.assertEqual(self.send("GET", "alerts", None, second)["unseen"], 1)
        first = self.send("GET", "alerts", None, 1)
        self.assertEqual((first["unseen"], first["done"], [a["name"] for a in first["elsewhere"]]), (0, [], ["Canada"]))
        self.send("POST", "alerts/seen", {"up_to": time.time() + 9}, 1)
        self.assertEqual(self.send("GET", "alerts", None, second)["unseen"], 1)

    def test_an_account_alert_watches_its_own_account(self):
        second = self.add()
        book = alerts.AlertBook(app.connect, app.clean, app.download, app.portfolio, app.performance, app.risk)
        for number, currency, start in ((1, "USD", 100000), (second, "CAD", 10000)):
            with portfolios.use(portfolios.Portfolio(number, "", currency, start)):
                made = book.create(alerts.NewAlert(kind="cash_below", target=9990))
                book.create(alerts.NewAlert(kind="stock_weight", target=1))
                self.assertEqual((made["currency"], made["reading"]), (currency, currencies.money(start, currency)))
        self.earlier(DAYS[25], "USA", 10, 15, 10, "USD", second)
        book.check(time.time())
        self.assertEqual({a["message"] for a in self.send("GET", "alerts", None, second)["done"]},
                         {"Your cash fell below CA$9,990.00. It is CA$9,850.00.", "USA is 1.5% of your account. You asked to be told above 1% in one stock."})
        first = self.send("GET", "alerts", None, 1)
        self.assertEqual((len(first["on"]), first["done"], len(first["elsewhere"])), (2, [], 2))

    def test_the_log_and_the_export_are_about_one_portfolio_in_its_currency(self):
        second = self.add()
        self.dividends["USA"] = [(DAYS[30], 2.0)]
        self.earlier(DAYS[25], "USA", 10, 15, 10, "USD", second)
        self.send("POST", "trade", {"symbol": "USA", "side": "buy", "qty": 7}, 1)
        self.send("POST", "orders", {"symbol": "USA", "side": "buy", "kind": "limit", "qty": 1, "price": 5}, second)
        log = self.send("GET", "transactions", None, second)
        self.assertEqual((log["matches"], log["start"], log["cash"]), (True, 10000, 10000 - 150 + 30))
        self.assertEqual([(e["kind"], e["amount"], e["local"]) for e in log["entries"]][-2:], [("dividend", 30, None), ("buy", -150, [10, "USD"])])
        self.assertIn("at $5.00", log["entries"][0]["text"])
        first = self.send("GET", "transactions", None, 1)
        self.assertEqual((first["matches"], [e["amount"] for e in first["entries"]]), (True, [-70]))

        def saved(name, number):    # as a plain link, which only has the cookie
            return self.web.get(f"/api/export/{name}", headers={"Cookie": f"trading_portfolio={number}"})
        rows = saved("trades.csv", second).text.splitlines()
        self.assertEqual(len(rows), 2)
        self.assertIn("USA,buy,10,15.0,150.0,USD,10.0", rows[1])
        self.assertIn('trading-terminal-canada-trades-', saved("trades.csv", second).headers["Content-Disposition"])
        self.assertIn('trading-terminal-trades-', saved("trades.csv", 1).headers["Content-Disposition"])
        self.assertIn('trading-terminal-watchlist-', saved("watchlist.csv", second).headers["Content-Disposition"])    # shared by all

        import openpyxl
        with patch("backend.portfolio.reports.export.collect", side_effect=HTTPException(502, "No report in this test")):
            book = openpyxl.load_workbook(io.BytesIO(saved("portfolio.xlsx", second).content))
        about = {row[0].value: row[1].value for row in book["Summary"]}
        self.assertEqual((about["Portfolio"], about["Currency"]), ("Canada", "Canadian dollar"))
        self.assertEqual({row[0].value: row[5].value for row in book["Holdings"]}["Cash"], 9880)

    def test_dividends_are_reinvested_in_their_own_portfolio(self):
        second = self.add()
        self.earlier(DAYS[5], "USA", 10, 12.5, 10, "USD", second)
        self.earlier(DAYS[5], "USA", 10, 10, 10, "USD", 1)
        with closing(app.connect()) as con:
            con.execute("INSERT INTO main.reinvest_periods (portfolio, first) VALUES (?, ?)", (second, DAYS[0]))
        self.dividends["USA"] = [(DAYS[30], 2.0)]
        app.Reinvest(app.journal.connect, app.load_traded, app.account).check_all()
        self.assertEqual(len(self.send("GET", "portfolio", None, 1)["trades"]), 1)
        p = self.send("GET", "portfolio", None, second)
        self.assertEqual([(t[3], t[4], t[7]) for t in p["trades"]][0], (2, 15, 10))    # 30 Canadian dollars buy 2 shares
        self.assertAlmostEqual(p["cash"], 10000 - 125)

    def test_a_merger_only_counts_where_it_was_recorded(self):
        second = self.add()
        for portfolio in (1, second):
            self.earlier(DAYS[5], "USA", 10, 10, 10, "USD", portfolio)
        self.market["USA"] = (10.0, "USD")
        self.market["NEW"] = (20.0, "USD")
        with patch.object(app, "market_data", self.without_old(app.market_data)):
            made = self.send("POST", "holding-changes", {"kind": "merger", "symbol": "USA", "date": DAYS[25], "new_symbol": "NEW", "new_shares": 0.25, "per_shares": 1, "cash": 5}, second)
        self.assertAlmostEqual(made["cash"], 7.5)    # typed as 5 US dollars
        self.assertEqual(len(self.send("GET", "holding-changes", None, 1)["changes"]), 0)

    @staticmethod
    def without_old(load):
        """USA stops trading on day 25."""
        def loaded(symbols, start):
            closes, splits, dividends = load(symbols, start)
            return {**closes, "USA": [c for c in closes["USA"] if c[0] < DAYS[25]]}, splits, dividends
        return loaded

    def test_the_tax_estimate_starts_from_the_portfolios_currency(self):
        second = self.add()
        self.earlier(DAYS[5], "USA", 10, 12.5, 10, "USD", second)
        self.send("POST", "trade", {"symbol": "USA", "side": "sell", "qty": 10}, second)
        year = self.send("GET", "tax?country=CA&income=50000&choice=ON", None, second)
        self.assertAlmostEqual(sum(y["gains"] for y in year["years"]), 25)     # 150 - 125, and not turned into Canadian dollars again
        self.assertEqual(year["rate"], 1)
        us = self.send("GET", "tax?country=US&income=50000&choice=single", None, second)
        self.assertAlmostEqual(sum(y["gains"] + y["losses"] for y in us["years"]), 0)    # it cost and brought 100 US dollars

    def test_benchmarks_belong_to_a_portfolio(self):
        second = self.add()
        with patch.object(benchmarks, "load", lambda symbol, *a, **k: None if symbol == "NOPE" else pd.Series([1.0])):
            self.send("PUT", "benchmarks", {"names": ["vt", "MSFT"]}, second)
            self.send("PUT", "benchmarks", {"names": ["NOPE"]}, second, status=404)
            self.send("PUT", "benchmarks", {"names": ["a,b"]}, second, status=400)
        self.assertEqual(self.send("GET", "benchmarks", None, second)["picked"], ["VT", "MSFT"])
        self.assertEqual(self.send("GET", "benchmarks", None, 1)["picked"], ["SPY", "QQQ", "XIU"])


class Rates(unittest.TestCase):
    def test_days_without_a_rate_use_the_one_before(self):
        rows = ["2026-01-02", "2026-01-05"], [1.2, 1.3]
        self.assertEqual([currencies.on_day(rows, d) for d in ("2026-01-01", "2026-01-02", "2026-01-04", "2026-01-05", "2026-02-01")], [1.2, 1.2, 1.2, 1.3, 1.3])

    def test_amounts_are_written_with_their_currency(self):
        self.assertEqual([currencies.money(1234.5, c) for c in ("USD", "CAD", "JPY", "CHF")], ["$1,234.50", "CA$1,234.50", "¥1,234", "CHF 1,234.50"])

    def test_the_library_ends_on_the_same_day_for_all(self):
        days = pd.bdate_range("2026-01-05", "2026-01-30")
        whole = pd.Series(range(1, 21), index=days, dtype=float)
        found, end = benchmarks.to_the_same_day({"INDEX": whole, "FUND": whole[:-1], "GONE": whole[:5]})
        self.assertEqual((list(found), end), (["INDEX", "FUND"], days[-2]))
        self.assertEqual(found["INDEX"].iloc[-1], found["FUND"].iloc[-1])

    def test_the_library_measures_periods(self):
        days = pd.bdate_range("2016-01-04", "2026-01-02")
        closes = pd.Series([1.1 ** ((d - days[0]).days / 365.25) for d in days], index=days)
        found = benchmarks.past_returns(closes, pd.Timestamp("2026-01-02").date())
        self.assertAlmostEqual(found["five"], 0.1, 3)
        self.assertAlmostEqual(found["year"], 0.1, 2)
        self.assertIsNotNone(found["ten"])
        self.assertEqual(found["worst_drop"], 0)
        self.assertIsNone(benchmarks.past_returns(closes.tail(300), days[-1].date())["five"])


if __name__ == "__main__":
    unittest.main()
