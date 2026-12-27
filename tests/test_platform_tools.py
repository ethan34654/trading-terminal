"""Checks of the newer alerts, the calendar, the transaction log, the export and global search on made-up numbers.
Run with: python -m unittest tests.test_platform_tools"""
import csv
import io
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import app
from backend.common.global_search import METRICS, find_metrics, find_sectors, snippet
from backend.ideas.screener import METRICS as FILTERS
from backend.news import financial_calendar
from backend.news import upcoming
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.reports import export
from backend.portfolio.reports.report_excel import CELL, in_parts
from backend.trade import alerts
from backend.trade import more_alerts
from backend.trade.more_alerts import Account, Unclear, judge_more, weekdays_until
from backend.trade.stock import company_groups, price_facts

DAYS = pd.bdate_range("2026-01-05", "2026-03-31")


class Whole(unittest.TestCase):
    """The whole app with made-up prices and an empty trades.db."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.market, self.down = {}, False    # symbol -> (price or prices, splits, dividends)

        def download(symbol, period=None, adjust=True, start=None):
            if self.down:
                raise HTTPException(502, "Price data unavailable, try again shortly")
            if symbol not in self.market:
                raise HTTPException(404, f"No data for {symbol}")
            price, splits, dividends = self.market[symbol]
            return pd.DataFrame({c: price for c in ("Open", "High", "Low", "Close")}, index=DAYS, dtype=float), splits, dividends

        for change in (patch.object(app, "DB", Path(folder.name) / "trades.db"), patch.object(app, "download", download)):
            change.start()
            self.addCleanup(change.stop)
        self.web = TestClient(app.app)

    def run_sql(self, sql, *values):
        with closing(app.connect()) as con:
            con.execute(sql, values)

    def trade(self, day, symbol, side, qty, price):
        self.run_sql("INSERT INTO main.trades (portfolio, ts, symbol, side, qty, price) VALUES (this_portfolio(), ?, ?, ?, ?, ?)", f"{day} 16:00:00", symbol, side, qty, price)


class Transactions(Whole):
    def test_adds_up_to_the_cash(self):
        self.market["AAA"] = 50, [("2026-02-02", 1.5)], [("2026-02-10", 0.5)]
        self.trade("2026-01-12", "AAA", "buy", 5, 75)      # 7.5 shares after the split, so half a share is paid out
        self.run_sql("INSERT INTO main.cash_changes (portfolio, ts, amount) VALUES (1, '2026-01-20 15:00:00', -1000)")
        self.trade("2026-03-02", "AAA", "sell", 2, 50)
        r = self.web.get("/api/transactions").json()
        self.assertTrue(r["matches"])
        self.assertEqual([e["kind"] for e in r["entries"]], ["sell", "dividend", "split", "cash", "buy"])
        self.assertEqual([e["balance"] for e in r["entries"]], [98753.5, 98653.5, 98650.0, 98625.0, 99625.0])
        p = self.web.get("/api/portfolio").json()
        self.assertEqual(p["cash_days"], [["2026-01-12", 99625], ["2026-01-20", 98625], ["2026-02-02", 98650], ["2026-02-10", 98653.5], ["2026-03-02", 98753.5]])
        self.assertAlmostEqual(p["cash_days"][-1][1], p["cash"])

    def test_rebalancing_says_what_you_own(self):
        self.market["AAA"] = 50, [], []
        self.trade("2026-01-12", "AAA", "buy", 100, 50)
        r = self.web.post("/api/rebalance", json={"targets": {"AAA": 10}, "ignore": 0}).json()
        self.assertEqual([(s["owned"], s["shares"]) for s in r["stocks"]], [(100, 100)])
        self.assertEqual((r["cash"]["owned"], r["cash"]["amount"]), (95000, 90000))

    def test_orders_are_listed_when_placed_and_when_cancelled(self):
        self.market["AAA"] = 50, [], []
        self.web.post("/api/orders", json={"symbol": "AAA", "side": "buy", "kind": "limit", "qty": 3, "price": 40})
        self.web.delete("/api/orders/1")
        r = self.web.get("/api/transactions").json()
        self.assertEqual([e["text"] for e in r["entries"]], ["Limit order to buy 3 shares at $40.00, cancelled", "Limit order to buy 3 shares at $40.00, placed"])
        self.assertEqual({e["balance"] for e in r["entries"]}, {100000})

    def test_merger(self):
        self.market.update(OLD=(50, [], []), NEW=(20, [], []))
        self.trade("2026-01-12", "OLD", "buy", 10, 50)
        self.run_sql("INSERT INTO main.holding_changes (portfolio, kind, symbol, date, new_symbol, new_shares, per_shares, cash, price, part) "
                     "VALUES (1, 'merger', 'OLD', '2026-02-02', 'NEW', 2, 1, 10, 20, 1)")
        r = self.web.get("/api/transactions").json()
        self.assertTrue(r["matches"])
        self.assertEqual((r["entries"][0]["kind"], r["entries"][0]["amount"]), ("change", 100))
        self.assertIn("received 20 shares of NEW", r["entries"][0]["text"])

    def test_without_prices(self):
        self.trade("2026-01-12", "AAA", "buy", 5, 75)
        self.down = True
        r = self.web.get("/api/transactions").json()
        self.assertEqual((len(r["entries"]), r["entries"][0]["balance"], r["matches"]), (1, None, False))
        self.assertIn("unavailable", r["problem"])


class Export(Whole):
    def book(self, name):
        import openpyxl
        with patch.object(export, "collect", side_effect=HTTPException(502, "No report in this test")):    # test_report.py checks it
            reply = self.web.get(f"/api/export/{name}.xlsx")
        self.assertEqual(reply.status_code, 200)
        return openpyxl.load_workbook(io.BytesIO(reply.content))

    def read_csv(self, name):
        return list(csv.reader(io.StringIO(self.web.get(f"/api/export/{name}.csv").content.decode("utf-8-sig"))))

    def test_every_list_can_be_exported_from_an_empty_account(self):
        for book in self.web.get("/api/export").json().values():
            for name in book:
                self.assertGreaterEqual(len(self.read_csv(name)), 1, name)
        self.assertEqual(self.web.get("/api/export/secrets.csv").status_code, 404)

    def test_portfolio_book(self):
        self.market["AAA"] = 60, [], []
        self.trade("2026-01-12", "AAA", "buy", 5, 50)
        self.web.put("/api/journal/1", json={"reason": "Looks cheap", "note": "=SUM(A1)"})
        book = self.book("portfolio")
        self.assertEqual(book.sheetnames, ["Summary", "Holdings", "Transaction log", "Trades", "Shorts and options", "Short and option trades", "Bonds and currencies", "Bond and currency trades", "Bond payments", "Orders", "Dividends", "Cash changes"])
        self.assertEqual([c.value for c in book["Holdings"][2]][:7], ["AAA", 5, 50, 60, 250, 300, 50])
        note = book["Trades"]["K2"]
        self.assertEqual((note.value, note.data_type), ("=SUM(A1)", "s"))    # text, and not a formula
        self.assertEqual(book["Trades"]["B2"].value, datetime(2026, 1, 12, 16))
        self.assertEqual(self.read_csv("trades")[1][-1], "'=SUM(A1)")

    def test_what_needs_prices_is_named_when_they_are_missing(self):
        self.trade("2026-01-12", "AAA", "buy", 5, 50)
        self.down = True
        book = self.book("portfolio")
        self.assertIn("Not included", book["Holdings"]["A1"].value)
        self.assertEqual(book["Trades"]["C2"].value, "AAA")

    def test_saved_book(self):
        self.run_sql("INSERT INTO watchlist (symbol) VALUES ('AAA')")
        book = self.book("saved")
        self.assertEqual(book.sheetnames, ["About", "Watchlist", "Saved articles"])
        self.assertEqual(book["Watchlist"]["A2"].value, "AAA")

    def test_a_text_too_long_for_a_cell_gets_more_rows(self):
        self.assertEqual([len(row[0]) for row in in_parts([], [["x" * (CELL + 5)]])], [CELL, 5])

    def test_short_rows_stay_whole(self):
        self.assertEqual(list(in_parts([], [["a", 1, None]])), [["a", 1, None]])


class Search(Whole):
    def test_metrics(self):
        self.assertEqual([m["name"] for m in find_metrics("pe")], ["P/E", "Forward P/E"])
        self.assertEqual(find_metrics("p/e ratio")[0]["name"], "P/E")
        self.assertEqual(find_metrics("ROE")[0]["name"], "Return on equity")
        self.assertEqual(find_metrics("..."), [])
        self.assertEqual([find_metrics(q)[0]["exact"] for q in ("pe", "ROE", "cash", "growth")], [True, True, False, False])

    def test_every_metric_leads_somewhere(self):
        facts = {f["name"] for group in company_groups({}, 10.0) for f in group["facts"]}
        facts |= {f["name"] for f in price_facts(pd.DataFrame({c: [1.0, 2.0] for c in ("High", "Low", "Close", "Volume")}, index=DAYS[:2]))}
        for name, _, _, fact, screen in METRICS:
            self.assertTrue(fact or screen, name)
            self.assertIn(fact, facts | {""}, name)
            self.assertIn(screen, FILTERS.keys() | {""}, name)

    def test_sectors(self):
        self.assertEqual(find_sectors("tech"), ["Technology"])
        self.assertEqual(find_sectors("services"), ["Communication Services", "Financial Services"])
        self.assertEqual(find_sectors("e"), [])

    def test_own_notes(self):
        self.assertEqual(self.web.get("/api/global-search?q=cloud").json()["own"], [])    # nothing was ever saved
        self.trade("2026-01-12", "AAA", "buy", 5, 50)
        self.web.put("/api/journal/1", json={"note": "Cloud is growing"})
        with closing(app.connect()) as con:    # saved by the research workspace, which is gone. It stays in the file but isn't found
            con.execute("CREATE TABLE research_memos (id INTEGER PRIMARY KEY, symbol TEXT, title TEXT, body TEXT, created REAL, updated REAL)")
            con.execute("INSERT INTO research_memos (symbol, title) VALUES ('AAA', 'The cloud')")
        found = self.web.get("/api/global-search?q=cloud").json()["own"]
        self.assertEqual([(f["kind"], f["opens"]) for f in found], [("Journal note", "journal")])
        self.assertIn("growing", found[0]["text"])
        with closing(app.connect()) as con:
            self.assertEqual(con.execute("SELECT title FROM research_memos").fetchall(), [("The cloud",)])

    def test_snippet(self):
        self.assertEqual(snippet("short text", ["text"]), "short text")
        self.assertTrue(snippet("a " * 100 + "end", ["end"]).startswith("…"))


class Calendar(Whole):
    def test_all_kinds_in_one_list(self):
        self.market["AAA"] = 50, [], []
        self.trade("2026-01-12", "AAA", "buy", 10, 50)
        self.run_sql("INSERT INTO watchlist (symbol) VALUES ('BBB')")
        today = datetime.now(MARKET_TIME).date()
        soon = today + timedelta(days=5)
        paid = [(today - timedelta(days=91 * n - 5), 0.5) for n in range(8, 0, -1)]
        dates = {"Earnings Date": [soon], "Is Earnings Date Estimate": False, "Earnings Average": 1.5, "Ex-Dividend Date": soon}
        with patch.object(upcoming, "cache", {}), patch.object(upcoming, "fetch_dividends", lambda s: {"fund": False, "paid": paid if s == "AAA" else []}), \
                patch.object(upcoming, "fetch_calendar", lambda s: dates), patch.object(financial_calendar, "fetch_calendar", lambda s: dates), \
                patch.object(app.economy, "refresh", lambda wanted, keep: ({}, ["calendar"])):
            r = self.web.get("/api/financial-calendar").json()
        self.assertEqual([(e["symbol"], e["sure"], e["eps"]) for e in r["events"] if e["kind"] == "earnings"], [("AAA", True, 1.5), ("BBB", True, 1.5)])
        dividends = {e["symbol"]: e for e in r["events"] if e["kind"] == "dividend" and e["date"] == soon.isoformat()}
        self.assertEqual((dividends["AAA"]["amount"], dividends["BBB"]["amount"]), (5.0, None))
        self.assertEqual(len([e for e in r["events"] if e["symbol"] == "AAA" and e["date"] == soon.isoformat()]), 2)    # the dividend isn't listed twice
        self.assertIn("Economic announcements are missing", r["problems"][0])


class Alerts(Whole):
    def account(self, total=1000.0, cash=100.0, points=(), stocks=(), sectors=(), drop=None):
        return Account(lambda: {"total": total, "cash": cash, "free": cash}, lambda: {"points": list(points)}, lambda: {"stocks": list(stocks), "sectors": list(sectors), "drop": drop})

    def judge(self, account, kind, target):
        return judge_more({"symbol": "", "kind": kind, "target": target, "met": False, "currency": "USD"}, account, {}, None, date.today())

    def test_account_kinds(self):
        today = datetime.now(MARKET_TIME).date().isoformat()
        points = [{"time": "2026-01-02", "growth": 1.0}, {"time": today, "growth": 0.96}]
        full = self.account(points=points, drop={"below_high": 0.12}, stocks=[{"name": "AAA", "weight": 0.3}, {"name": "BBB", "weight": 0.2}],
                            sectors=[{"name": "Funds", "weight": 0.9}, {"name": "Energy", "weight": 0.2}])
        for kind, true, false in (("total_above", 1000, 1001), ("total_below", 1000, 999), ("cash_below", 101, 100), ("account_day_drop", 3.9, 4.5),
                                  ("account_drawdown", 11, 13), ("stock_weight", 25, 30), ("sector_weight", 19, 20)):
            self.assertTrue(self.judge(full, kind, true)[0], kind)
            self.assertFalse(self.judge(full, kind, false)[0], kind)

    def test_yesterdays_drop_does_not_count_today(self):
        points = [{"time": "2026-01-02", "growth": 1.0}, {"time": "2026-01-05", "growth": 0.5}]
        self.assertFalse(self.judge(self.account(points=points), "account_day_drop", 3)[0])

    def test_a_new_account_is_unclear(self):
        for kind in ("account_day_drop", "account_drawdown"):
            with self.assertRaises(Unclear):
                self.judge(self.account(), kind, 3)

    def stock(self, closes):
        return alerts.Stock(pd.DataFrame({c: closes for c in ("High", "Low", "Close")}, index=pd.bdate_range("2025-01-01", periods=len(closes)), dtype=float), [])

    def judge_stock(self, closes, kind, target=None, held={}, start=None):
        stock = self.stock(closes)
        alert = {"symbol": "AAA", "kind": kind, "target": target, "met": False, "currency": "USD", "start": start or stock.start()}
        return judge_more(alert, stock, held, pd.Series(closes, dtype=float), date.today())[0]

    def test_stock_kinds(self):
        flat = [100 + n % 2 for n in range(300)]
        self.assertTrue(self.judge_stock([*flat, 110], "year_high"))
        self.assertFalse(self.judge_stock([150, *flat[:260], 140, 110], "year_high"))
        self.assertTrue(self.judge_stock([*flat, 90], "year_low"))
        self.assertTrue(self.judge_stock([*flat, 110], "band_above"))
        self.assertFalse(self.judge_stock([*flat, 110], "band_below"))
        self.assertTrue(self.judge_stock([*flat, 110], "macd_above"))
        self.assertTrue(self.judge_stock([*flat, 90], "macd_below"))
        self.assertTrue(self.judge_stock([100, 106], "day_rise", 5))
        self.assertTrue(self.judge_stock([100, 106], "gain", 5, {"AAA": (100, "")}))
        for kind in ("year_high", "macd_above", "band_above", "gain"):
            with self.assertRaises(Unclear):
                self.judge_stock([100, 106], kind, 5)

    def test_coming_dates(self):
        friday = date(2026, 3, 6)
        self.assertEqual([weekdays_until(date(2026, 3, d), friday) for d in (6, 7, 9, 13)], [0, 0, 1, 5])
        alert = {"symbol": "AAA", "kind": "earnings_soon", "target": 3, "met": False, "currency": "USD"}
        for day, due in (((2026, 3, 11), True), ((2026, 3, 12), False)):
            with patch.object(more_alerts, "remember", lambda key, fetch: ({"Earnings Date": [date(*day)]}, 0)):
                self.assertEqual(judge_more(alert, self.stock([1]), {}, None, friday)[0], due)
        with patch.object(more_alerts, "remember", lambda key, fetch: ({"Ex-Dividend Date": date(2026, 3, 1)}, 0)):
            self.assertEqual(judge_more({**alert, "kind": "ex_dividend_soon"}, self.stock([1]), {}, None, friday)[:2], (False, "No date yet"))

    def test_an_account_alert_goes_off_once(self):
        made = self.web.post("/api/alerts", json={"kind": "cash_below", "target": 99000}).json()
        self.assertEqual((made["symbol"], made["met"], made["reading"]), ("", False, "$100,000.00"))
        self.market["AAA"] = 50, [], []
        self.trade("2026-01-12", "AAA", "buy", 50, 50)
        book = alerts.AlertBook(app.connect, app.clean, app.download, app.portfolio, app.performance, app.risk)
        book.check(time.time())
        r = self.web.get("/api/alerts").json()
        self.assertEqual((len(r["on"]), r["done"][0]["message"]), (0, "Your cash fell below $99,000.00. It is $97,500.00."))

    def test_bad_input(self):
        self.assertEqual(self.web.post("/api/alerts", json={"kind": "stock_weight", "target": 0}).status_code, 400)
        self.assertEqual(self.web.post("/api/alerts", json={"kind": "day_rise", "target": 5}).status_code, 400)    # no stock


if __name__ == "__main__":
    unittest.main()
