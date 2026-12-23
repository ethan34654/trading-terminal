"""Checks of the Stock Intelligence scores on made-up numbers. Run with: python -m unittest test_intelligence"""
import unittest

import numpy as np
import pandas as pd

import intelligence as si
from stock import company_groups

DAYS = pd.bdate_range("2024-01-01", periods=515)
INFO = {"quoteType": "EQUITY", "sector": "Technology", "currentPrice": 100, "marketCap": 1000, "trailingEps": 5, "forwardEps": 8, "bookValue": 20,
        "totalRevenue": 200, "netIncomeToCommon": 50, "ebitda": 80, "enterpriseValue": 1100, "totalDebt": 160, "profitMargins": 0.15,
        "returnOnEquity": 0.25, "revenueGrowth": -0.05, "currentRatio": 2}
FIGURES = {"cash_margin": 15.0, "sales_years": [("2022", 100), ("2023", 100), ("2024", 100), ("2025", 100)],
           "profit_years": [("2022", 10), ("2023", 10), ("2024", 10), ("2025", -4)]}


def facts(info):
    return {f["name"]: f for g in company_groups(info, 100) for f in g["facts"]}


def by_name(lines):
    return {m["name"]: m for m in lines}


def prices(daily, wobble=0.0):
    moves = np.full(len(DAYS), daily) + wobble * np.where(np.arange(len(DAYS)) % 2, 1, -1)
    return pd.Series(100 * np.cumprod(1 + moves), index=DAYS)


class Scoring(unittest.TestCase):
    def test_straight_line_in_both_directions(self):
        up = lambda v: si.measure("", v, "", "", 1, 0, 0.2)["score"]
        down = lambda v: si.measure("", v, "", "", 1, 40, 20)["score"]
        self.assertEqual([up(-1), up(0.1), up(5)], [0, 50, 100])
        self.assertEqual([down(50), down(30), down(10)], [0, 50, 100])

    def test_missing_is_left_out_but_a_bad_result_is_zero(self):
        full, gone = si.measure("", 1, "", "", 60, 0, 1), si.measure("", None, "", "", 40, 0, 1)
        failed = si.measure("", None, "", "", 40, 0, 1, fails="A loss")
        self.assertEqual(si.total([full, gone]), (100, 0.6))
        self.assertEqual(si.total([full, failed]), (60, 1))
        self.assertEqual(failed["missing"], "A loss")

    def test_too_few_figures_give_no_score(self):
        self.assertIsNone(si.total([si.measure("", 1, "", "", 40, 0, 1), si.measure("", None, "", "", 60, 0, 1)])[0])


class Fundamental(unittest.TestCase):
    def test_measures(self):
        found = by_name(si.fundamental(INFO, facts(INFO), FIGURES))
        self.assertAlmostEqual(found["Profit margin"]["score"], 50)
        self.assertEqual(found["Sales growth"]["score"], 0)
        self.assertEqual(found["Sales growth a year"]["score"], 0)
        self.assertAlmostEqual(found["Free cash flow margin"]["score"], 50)
        self.assertAlmostEqual(found["Debt to EBITDA"]["score"], 200 / 3)
        self.assertEqual(found["Profit growth a year"]["score"], 0)       # ended in a loss
        self.assertIn("loss", found["Profit growth a year"]["missing"])

    def test_no_growth_rate_after_a_loss_is_left_out(self):
        figures = {**FIGURES, "profit_years": [("2022", -5), ("2023", 1), ("2024", 5), ("2025", 10)]}
        self.assertIsNone(by_name(si.fundamental(INFO, facts(INFO), figures))["Profit growth a year"]["score"])

    def test_works_without_statements_and_skips_debt_of_banks(self):
        self.assertIsNone(by_name(si.fundamental(INFO, facts(INFO), None))["Free cash flow margin"]["score"])
        bank = {**INFO, "sector": "Financial Services"}
        self.assertNotIn("Debt to EBITDA", by_name(si.fundamental(bank, facts(bank), FIGURES)))


class Valuation(unittest.TestCase):
    def peers(self, factor):
        own = si.multiples(INFO, 100)
        return [{"symbol": s, "multiples": {n: v and v * factor for n, (v, _) in own.items()}} for s in ("A", "B")]

    def test_cheaper_than_similar_companies(self):
        found = by_name(si.valuation(INFO, facts(INFO), 100, FIGURES, self.peers(2)))
        self.assertAlmostEqual(found["Against similar companies"]["value"], -0.5)
        self.assertEqual(found["Against similar companies"]["score"], 100)
        self.assertAlmostEqual(found["Free cash flow yield"]["value"], 0.03)    # 15% of 200 against 1000
        self.assertIsNone(by_name(si.valuation(INFO, facts(INFO), 100, FIGURES, self.peers(1)[:1]))["Against similar companies"]["score"])

    def test_a_loss_is_zero_and_another_currency_is_left_out(self):
        loss = {**INFO, "trailingEps": -1}
        self.assertEqual(by_name(si.valuation(loss, facts(loss), 100, FIGURES, []))["P/E"]["score"], 0)
        foreign = {**loss, "financialCurrency": "TWD"}
        lines = si.valuation(foreign, facts(foreign), 100, FIGURES, [])
        self.assertIsNone(si.total(lines)[0])
        self.assertTrue(all("TWD" in m["missing"] for m in lines[:4]))


class Prices(unittest.TestCase):
    def test_trend(self):
        good = si.total(si.technical(prices(0.002, 0.01), prices(0.0005)))[0]
        bad = si.total(si.technical(prices(-0.002, 0.01), prices(0.0005)))[0]
        self.assertGreater(good, 80)
        self.assertLess(bad, 40)

    def test_new_stock_has_no_trend_or_risk_score(self):
        new = prices(0.001, 0.01).tail(60)
        self.assertIsNone(si.total(si.technical(new, prices(0.0005)))[0])
        self.assertIsNone(si.total(si.risk(new, prices(0.0005, 0.005)))[0])

    def test_calm_scores_above_wild(self):
        market = prices(0.0005, 0.005)
        calm, wild = si.risk(prices(0.0005, 0.005), market), si.risk(prices(0.0005, 0.05), market)
        self.assertGreater(si.total(calm)[0], 90)
        self.assertLess(si.total(wild)[0], 50)
        self.assertAlmostEqual(by_name(calm)["Beta"]["value"], 1)

    def test_correlation_with_holdings(self):
        dice = np.random.default_rng(1)
        a, b = dice.normal(size=300), dice.normal(size=300)
        returns = pd.DataFrame({"this stock": a, "SAME": a, "OTHER": b})
        together, each = si.fits(returns, pd.Series({"SAME": 3.0, "OTHER": 1.0}))
        self.assertAlmostEqual(each["SAME"], 1)
        self.assertLess(abs(each["OTHER"]), 0.2)
        self.assertGreater(together, 0.9)


if __name__ == "__main__":
    unittest.main()
