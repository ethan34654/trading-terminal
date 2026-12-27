"""Checks of today's change of the account, the logos and the small price lines. Run with: python -m unittest tests.test_look"""
import unittest
import urllib.error
from unittest.mock import patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import app as whole_app
from backend.common import look

DAYS = [("2026-12-21", 100.0), ("2026-12-22", 110.0), ("2026-12-23", 121.0)]


class Today(unittest.TestCase):
    def change(self, trades, closes=None, dividends=(), total=10_000):
        return look.day_change(trades, closes or {"KO": DAYS}, dividends, total)

    def test_shares_you_already_had_count_from_the_previous_close(self):
        today = self.change([("2026-12-21", "KO", "buy", 10, 100)])
        self.assertEqual((today["date"], today["amount"]), ("2026-12-23", 110))
        self.assertAlmostEqual(today["percent"], 110 / 9_890 * 100)

    def test_shares_bought_today_count_from_what_you_paid(self):
        self.assertAlmostEqual(self.change([("2026-12-23", "KO", "buy", 10, 120)])["amount"], 10)

    def test_shares_sold_today_count_until_the_sale(self):
        trades = [("2026-12-21", "KO", "buy", 10, 100), ("2026-12-23", "KO", "sell", 10, 115)]
        self.assertAlmostEqual(self.change(trades)["amount"], 50)

    def test_dividends_of_the_day_count(self):
        paid = [{"symbol": "KO", "date": "2026-12-22", "amount": 7}, {"symbol": "KO", "date": "2026-12-23", "amount": 3}]
        self.assertAlmostEqual(self.change([("2026-12-21", "KO", "buy", 10, 100)], dividends=paid)["amount"], 113)

    def test_added_and_withdrawn_cash_is_no_gain_or_loss(self):
        trades = [("2026-12-21", "KO", "buy", 10, 100)]
        before = self.change(trades)
        after = look.day_change(trades, {"KO": DAYS}, (), 4_000, [("2026-12-22", -1), ("2026-12-23", -6_000)])    # 6,000 of it today
        self.assertEqual((after["amount"], after["percent"]), (before["amount"], before["percent"]))

    def test_a_market_that_was_closed_that_day_adds_nothing(self):
        closes = {"KO": DAYS, "XIU.TO": DAYS[:2]}
        trades = [("2026-12-21", "KO", "buy", 1, 100), ("2026-12-21", "XIU.TO", "buy", 50, 100)]
        self.assertAlmostEqual(self.change(trades, closes)["amount"], 11)

    def test_stocks_sold_earlier_dont_count(self):
        trades = [("2026-12-21", "KO", "buy", 10, 100), ("2026-12-22", "KO", "sell", 10, 110)]
        self.assertEqual(self.change(trades)["amount"], 0)

    def test_each_stock_has_its_part(self):
        closes = {"KO": DAYS, "XOM": [("2026-12-22", 50.0), ("2026-12-23", 48.0)], "NEW": [("2026-12-23", 21.0)]}
        trades = [("2026-12-21", "KO", "buy", 10, 100), ("2026-12-21", "XOM", "buy", 5, 50), ("2026-12-23", "XOM", "sell", 5, 49),
                  ("2026-12-23", "NEW", "buy", 10, 20), ("2026-12-23", "NEW", "sell", 10, 22)]
        today = self.change(trades, closes, [{"symbol": "KO", "date": "2026-12-23", "amount": 3}])
        self.assertEqual([(s["symbol"], round(s["amount"], 6), round(s["percent"], 6)) for s in today["stocks"]],
                         [("KO", 113, round(113 / 11, 6)), ("NEW", 20, 10), ("XOM", -5, -2)])
        self.assertAlmostEqual(today["amount"], 128)

    def test_unknown_without_prices(self):
        self.assertIsNone(self.change([]))
        self.assertIsNone(self.change([("2026-12-21", "KO", "buy", 1, 100), ("2026-12-21", "GONE", "buy", 1, 5)], {"KO": DAYS, "GONE": []}))
        self.assertIsNone(self.change([("2026-12-21", "KO", "buy", 1, 100)], {"KO": DAYS[2:]}))


class Pictures(unittest.TestCase):
    def setUp(self):
        look.no_logo.clear()
        app = FastAPI()
        self.asked = []

        def history(symbol, period, adjust):
            self.asked.append(symbol)
            if symbol == "BAD":
                raise ValueError("no prices")
            return pd.DataFrame({"Close": [1, 2, 3]})

        app.include_router(look.look_router(whole_app.clean, history))
        self.client = TestClient(app)
        cached = patch.dict("backend.news.upcoming.cache", clear=True)
        cached.start()
        self.addCleanup(cached.stop)

    def test_lines_leave_out_stocks_without_prices(self):
        self.assertEqual(self.client.get("/api/lines?symbols=ko,BAD,ko").json(), {"KO": [1, 2, 3]})
        self.client.get("/api/lines?symbols=KO")
        self.assertEqual(self.asked.count("KO"), 1)

    def test_lines_refuse_what_isnt_a_ticker(self):
        self.assertEqual(self.client.get("/api/lines?symbols=KO,../x").status_code, 400)

    def test_a_missing_logo_is_asked_for_once(self):
        gone = urllib.error.HTTPError("", 404, "", {}, None)
        with patch("urllib.request.urlopen", side_effect=gone) as asked:
            self.assertEqual([self.client.get("/api/logo/ABC").status_code for _ in range(2)], [204, 204])
        self.assertEqual(asked.call_count, 1)

    def test_other_exchanges_dont_get_an_american_logo(self):
        with patch("urllib.request.urlopen") as asked:
            self.assertEqual(self.client.get("/api/logo/T.TO").status_code, 204)
        asked.assert_not_called()

    def test_only_pictures_are_passed_on(self):
        for sent, status in ((b"\x89PNG rest", 200), (b"<html>", 204)):
            with patch("urllib.request.urlopen") as asked:
                asked.return_value.__enter__.return_value.read.return_value = sent
                self.assertEqual(self.client.get("/api/logo/KO").status_code, status)


if __name__ == "__main__":
    unittest.main()
