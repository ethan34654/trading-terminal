"""Checks of the figures of your own stocks next to the empty search boxes. Run with: python -m unittest tests.test_your_stocks"""
from datetime import date, timedelta
from unittest.mock import patch

import pandas as pd

from backend import app
from backend.news import upcoming
from backend.research import your_stocks
from backend.trade import stock
from tests.test_platform_tools import Whole

INFO = {"quoteType": "EQUITY", "sector": "Technology", "currency": "USD", "trailingEps": 5, "profitMargins": 0.2, "shortPercentOfFloat": 0.03, "shortRatio": 2.5}


class YourStocks(Whole):
    def setUp(self):
        super().setUp()
        self.info, prices = {}, app.download

        def download(*args, **options):    # with the shares traded, which stock.py shows
            data, *rest = prices(*args, **options)
            return data.assign(Volume=1000.0), *rest

        for change in (patch.object(app, "download", download), patch.dict(upcoming.cache, clear=True),
                       patch.dict(stock.cache, clear=True), patch.object(your_stocks, "fetch_calendar", self.calendar),
                       patch.object(stock, "company", self.info.get), patch.object(your_stocks, "company", self.info.get)):
            change.start()
            self.addCleanup(change.stop)

    def calendar(self, symbol):
        soon = date.today() + timedelta(days=20)
        return {"Earnings Date": [soon], "Is Earnings Date Estimate": False, "Earnings Average": 1.5}

    def add(self, symbol, price, **info):
        days = pd.bdate_range("2026-01-05", "2026-03-31")
        self.market[symbol] = [price * (1.01 if i % 2 else 1) for i in range(len(days))], [], []
        self.info[symbol] = {**INFO, **info}

    def watch(self, symbol):
        self.run_sql("INSERT INTO watchlist (symbol) VALUES (?)", symbol)

    def rows(self):
        return self.web.get("/api/your-stocks").json()

    def test_nothing_without_stocks(self):
        self.assertEqual(self.rows(), [])

    def test_largest_holding_first_and_then_the_watchlist(self):
        for symbol, price in (("AAA", 10), ("BBB", 100), ("CCC", 50)):
            self.add(symbol, price)
        self.trade("2026-01-12", "AAA", "buy", 1, 10)
        self.trade("2026-01-12", "BBB", "buy", 1, 100)
        self.watch("CCC")
        self.watch("AAA")
        self.assertEqual([(r["symbol"], r["held"]) for r in self.rows()], [("BBB", True), ("AAA", True), ("CCC", False)])

    def test_figures_match_the_stock_details(self):
        self.add("AAA", 100)
        self.watch("AAA")
        row, = self.rows()
        shown = {f["name"]: f["value"] for g in self.web.get("/api/stock/AAA").json()["groups"] for f in g["facts"]}
        self.assertEqual((row["pe"], row["margin"], row["year"]), (shown["P/E"], shown["Profit margin"], shown["Price change"]))
        self.assertEqual((row["short"], row["short_days"], row["yield"]), (0.03, 2.5, None))
        self.assertEqual((row["report"]["confirmed"], row["report"]["eps"]), (True, 1.5))
        self.assertAlmostEqual(row["swings"], 0.01 * 252 ** 0.5, delta=0.002)

    def test_a_fund_has_no_report(self):
        self.add("FND", 100, quoteType="ETF", netExpenseRatio=0.09)
        self.watch("FND")
        row, = self.rows()
        self.assertEqual((row["fund"], row["report"], row["pe"]), (True, None, None))
        self.assertAlmostEqual(row["fee"], 0.0009)

    def test_leaves_out_a_stock_without_an_answer(self):
        self.add("AAA", 10)
        self.watch("GONE")
        self.watch("AAA")
        self.assertEqual([r["symbol"] for r in self.rows()], ["AAA"])


del Whole    # or its own checks would run here again
