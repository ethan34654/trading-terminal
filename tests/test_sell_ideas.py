"""Checks of the stocks to consider selling, on made-up numbers. Run with: python -m unittest tests.test_sell_ideas"""
import unittest
from unittest.mock import patch

import pandas as pd

from backend import app
from backend.ideas import sell_ideas
from backend.ideas import suggest
from tests.test_platform_tools import Whole

DAYS = pd.bdate_range("2026-01-05", periods=250)
RISING = [100 + i * 0.2 for i in range(250)]
FALLING = RISING[::-1]
GOOD = {"quoteType": "EQUITY", "longName": "Good Company", "sector": "Technology", "currency": "USD", "financialCurrency": "USD", "trailingEps": 10,
        "marketCap": 1000e6, "netIncomeToCommon": 100e6, "freeCashflow": 80e6, "profitMargins": 0.3, "revenueGrowth": 0.2, "totalDebt": 10e6, "ebitda": 200e6}
BAD = {**GOOD, "longName": "Bad Company", "trailingEps": -1, "netIncomeToCommon": -10e6, "freeCashflow": -5e6, "profitMargins": -0.1, "revenueGrowth": -0.2, "totalDebt": 900e6}


class Rules(unittest.TestCase):
    def setUp(self):
        self.info, self.closes = {}, {}

        def closes(symbol, start):
            found = self.closes.get(symbol)
            return None if found is None else pd.Series(found[:-1], index=DAYS[-len(found):][:-1], dtype=float)

        for change in (patch.object(sell_ideas, "company", self.info.get), patch.object(sell_ideas, "finished_closes", closes)):
            change.start()
            self.addCleanup(change.stop)

    def ask(self, info, prices, qty=1, total=1e6, options=(), **more):
        """What to do with one stock of an account worth total."""
        self.info["AAA"], self.closes["AAA"] = info, prices
        price = prices[-1] if prices else 100.0
        holding = {"symbol": "AAA", "qty": qty, "avg": 120.0, "price": price, "local_price": price, "value": qty * price, "currency": "USD",
                   "price_date": f"{DAYS[-1]:%Y-%m-%d}", "old_price": False, **more}
        found = sell_ideas.sell_ideas({"holdings": [holding], "options": list(options), "total": total, "currency": "USD"})
        self.assertEqual(found["owned"], 1)
        return (found["ideas"] or found["keep"])[0]

    def test_sells_all_of_a_weak_and_falling_stock(self):
        row = self.ask(BAD, FALLING, qty=7)
        self.assertEqual((row["action"], row["kind"], row["shares"], row["score"]), ("sell", "all", 7, 0))
        self.assertAlmostEqual(row["proceeds"], 700)
        self.assertAlmostEqual(row["gain"], -140)
        self.assertEqual(row["weight_after"], 0)
        self.assertIn("below its 200-day average", row["why"][0])
        self.assertIn("It made a loss over the past year", row["why"])
        self.assertIn("Its loss is 10% of sales", row["why"])
        self.assertIn("It spent more cash than it brought in over the past year", row["why"])
        self.assertEqual((row["year"][-1], row["year_days"][-1], len(row["year"])), (100.0, f"{DAYS[-1]:%Y-%m-%d}", len(row["year_days"])))

    def test_one_reason_alone_is_not_enough(self):
        self.assertEqual(self.ask(BAD, RISING)["reason"], "Its price isn't below its 200-day average")
        good = self.ask(GOOD, FALLING)
        self.assertEqual((good["action"], good["score"]), ("keep", 70))    # everything but the price trend

    def test_sells_the_part_above_the_limit(self):
        price = RISING[-1]
        total = 20 * price / 0.2    # 20 shares are a fifth of the account
        row = self.ask(GOOD, RISING, qty=20, total=total)
        self.assertEqual((row["kind"], row["shares"]), ("part", 10))
        self.assertAlmostEqual(row["weight_after"], suggest.MAX_WEIGHT)
        self.assertEqual(self.ask(GOOD, RISING, qty=20, total=20 * price / 0.15 + 1)["action"], "keep")
        self.assertEqual(self.ask(GOOD, RISING, qty=1, total=price / 0.5)["action"], "keep")    # there is no part of one share
        self.assertEqual(self.ask(GOOD, RISING, qty=2, total=2 * price / 0.9)["shares"], 1)    # a part never becomes all

    def test_a_large_and_weak_stock_is_sold_whole(self):
        self.assertEqual(self.ask(BAD, FALLING, qty=50, total=10000)["kind"], "all")

    def test_never_judges_a_fund_or_an_old_price(self):
        self.assertIn("single company", self.ask({**BAD, "quoteType": "ETF"}, FALLING, qty=90, total=9000)["reason"])
        self.assertIn("too old", self.ask(BAD, FALLING, old_price=True)["reason"])

    def test_missing_data_is_no_reason_to_sell(self):
        self.assertTrue(self.ask(None, FALLING)["failed"])
        self.assertTrue(self.ask(BAD, None)["failed"])
        self.assertIn("need 200", self.ask(BAD, FALLING[-50:])["reason"])
        bare = self.ask({"quoteType": "EQUITY", "currency": "USD"}, FALLING)    # only the price trend is known
        self.assertEqual((bare["action"], bare["score"]), ("keep", None))
        known = {k: v for k, v in GOOD.items() if k != "freeCashflow"}
        self.assertEqual(self.ask(known, FALLING)["score"], round(100 * 50 / 80))    # out of the other checks

    def test_a_large_part_counts_without_a_score(self):
        for info in ({**GOOD, "sector": "Real Estate"}, {"quoteType": "EQUITY", "currency": "USD"}):
            row = self.ask(info, FALLING, qty=20, total=10000)
            self.assertEqual((row["kind"], row["shares"], row["score"]), ("part", 10, None))
        self.assertEqual(self.ask(GOOD, FALLING[-50:], qty=20, total=10000)["kind"], "part")

    def test_profit_in_another_currency_is_left_out(self):
        row = self.ask({**BAD, "financialCurrency": "CNY"}, FALLING)
        self.assertIsNone(row["ratios"]["pe"])
        self.assertNotIn("It made a loss over the past year", row["why"])

    def test_pence_are_not_pounds(self):
        info = {**GOOD, "currency": "GBp", "financialCurrency": "GBP", "currentPrice": 10000}    # 100 pounds
        self.assertAlmostEqual(self.ask(info, FALLING)["score"], 70)

    def test_says_when_shares_may_back_a_call(self):
        call = {"symbol": "AAA", "kind": "call", "contracts": -1}
        self.assertTrue(self.ask(BAD, FALLING, options=[call])["calls"])
        self.assertFalse(self.ask(BAD, FALLING, options=[{**call, "contracts": 1}])["calls"])

    def test_nothing_is_both_an_idea_to_buy_and_to_sell(self):
        self.assertGreater(suggest.MIN_SCORE, sell_ideas.MAX_SCORE)
        self.assertGreater(sell_ideas.TRIM_ABOVE, suggest.MAX_WEIGHT)


class Page(Whole):
    def test_the_answer_for_the_page(self):
        self.assertEqual(self.web.get("/api/sell-ideas").json()["owned"], 0)
        self.market["AAA"] = 50, [], []
        self.trade("2026-01-12", "AAA", "buy", 10, 60)
        with patch.object(sell_ideas, "company", lambda s: None), patch.object(app, "is_old", lambda day: False):
            found = self.web.get("/api/sell-ideas").json()
        self.assertEqual((found["ideas"], found["failed"]), ([], ["AAA"]))
        self.assertTrue(found["trail"])
        self.assertEqual(self.web.get("/ideas/sell_ideas.js").status_code, 200)


del Whole    # or its own checks would run here again

if __name__ == "__main__":
    unittest.main()
