"""Checks of equity, asset and debt beta on made-up numbers. Run with: python -m unittest tests.test_stock_risk"""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient
from scipy.stats import linregress

from backend import app
from backend.research import dcf
from backend.trade import stock_risk as risk
from tests.test_valuation import company

DAYS = pd.bdate_range("2021-11-01", "2026-12-22")
RANDOM = np.random.default_rng(1)
MOVES = RANDOM.normal(0.0004, 0.01, len(DAYS))
MARKET = pd.Series(100 * np.cumprod(1 + MOVES), DAYS)
STOCK = pd.Series(50 * np.cumprod(1 + 1.5 * MOVES + RANDOM.normal(0, 0.008, len(DAYS))), DAYS)
INFO = {"quoteType": "EQUITY", "symbol": "MADE", "longName": "Made Up Inc", "currency": "USD", "beta": 1.2}


class Prices(unittest.TestCase):
    def test_months_agree_with_a_regression(self):
        found = risk.by_month(STOCK, MARKET)
        market, stock = ([p[k] for p in found["points"]] for k in ("market", "stock"))
        line = linregress(market, stock)
        self.assertAlmostEqual(found["beta"], line.slope)
        self.assertAlmostEqual(found["level"], line.intercept)
        self.assertAlmostEqual(found["explained"], line.rvalue ** 2)
        self.assertAlmostEqual(found["high"] - found["beta"], 2 * line.stderr)

    def test_a_month_that_isnt_over_is_left_out(self):
        points = risk.by_month(STOCK, MARKET)["points"]
        self.assertEqual((len(points), points[-1]["month"]), (60, "2026-11-30"))

    def test_a_week_counts_once_friday_is_done(self):
        for last, week in (("2026-12-17", "2026-12-11"), ("2026-12-18", "2026-12-18")):
            self.assertEqual(risk.by_week(STOCK[:last], MARKET[:last])["dates"][-1], week)

    def test_weeks_find_the_beta(self):
        self.assertAlmostEqual(risk.by_week(STOCK, MARKET)["beta"], 1.5, delta=0.25)

    def test_a_new_stock_has_no_beta(self):
        self.assertIsNone(risk.by_month(STOCK["2025-06-01":], MARKET))
        self.assertIsNone(risk.by_week(STOCK["2025-06-01":], MARKET))

    def test_the_biggest_fall(self):
        self.assertAlmostEqual(risk.swings(pd.Series([100, 120, 60, 90]))["fall"], 0.5)


class Debt(unittest.TestCase):
    def test_hamada_by_hand(self):
        self.assertAlmostEqual(risk.asset_beta(1.2, 500, 1000, 0.2), 1.2 / (1 + 0.8 * 0.5))
        self.assertAlmostEqual(risk.asset_beta(1.2, 500, 1000, 0.2, 0.3), (1.2 * 1000 + 0.3 * 400) / 1400)
        self.assertEqual(risk.asset_beta(1.2, 0, 1000, 0.2), 1.2)

    def estimate(self, equity=50_000, **last):
        return risk.debt_beta({"operating_income": 700, "interest_expense": 100, "total_debt": 1000, **last}, equity)

    def test_debt_beta_by_hand(self):
        found = self.estimate()
        self.assertEqual(found["rating"], "AA")
        self.assertAlmostEqual(found["value"], 0.0055 / 0.05)

    def test_debt_beta_is_left_out_with_a_reason(self):
        for changes in ({"operating_income": -5}, {"operating_income": 120}, {"interest_expense": None}, {"total_debt": 0}, {"equity": 900}):
            found = self.estimate(**changes)
            self.assertIsNone(found["value"])
            self.assertTrue(found["missing"])

    def capital(self, data, info=INFO, beta=1.2):
        with patch.object(dcf, "statements", return_value=data), patch.object(dcf, "latest_price", return_value=20.0):
            return risk.without_debt("MADE", info, beta)

    def test_debt_and_tax_are_the_dcfs(self):
        data = company()
        found = self.capital(data)
        self.assertEqual(found["tax"], dcf.assumptions(data, 0.04)["tax"])
        self.assertEqual(found["debt"], data["sheet"]["total_debt"] * dcf.MM)
        self.assertLess(found["asset"], 1.2)

    def test_debt_that_is_part_of_the_business_stays(self):
        for industry in ("Banks - Diversified", "Insurance - Life", "Capital Markets"):
            found = self.capital(company(industry=industry, sector="Financial Services"))
            self.assertIsNone(found["asset"], industry)
            self.assertIsNone(found["debt_beta"]["value"], industry)
            self.assertTrue(found["missing"])
        self.assertIsNotNone(self.capital(company(industry="REIT - Retail", sector="Real Estate"))["asset"])

    def test_funds_have_no_asset_beta(self):
        self.assertIn("fund", self.capital(None, {"quoteType": "ETF"})["missing"])


class Page(unittest.TestCase):
    def ask(self, info, closes=STOCK, statements=HTTPException(502, "Company data unavailable, try again shortly")):
        prices = {"MADE": closes, "SPY": MARKET}
        with patch.object(risk, "company", return_value=info), patch.object(risk, "finished_closes", side_effect=lambda s, start: prices[s]), \
                patch.object(dcf, "statements", side_effect=[statements] * 2), patch.object(dcf, "latest_price", return_value=20.0):
            return TestClient(app.app).get("/api/stock-risk/made")

    def test_yahoos_beta_comes_first(self):
        found = self.ask(INFO, statements=company()).json()
        self.assertEqual((found["equity_beta"], found["from_yahoo"]), (1.2, True))
        self.assertAlmostEqual(found["adjusted"], 1.2 * 2 / 3 + 1 / 3)

    def test_other_markets_and_missing_betas_are_measured(self):
        for info in ({**INFO, "currency": "CAD"}, {**INFO, "beta": None}, {**INFO, "quoteType": "ETF"}):
            found = self.ask(info).json()
            self.assertFalse(found["from_yahoo"])
            self.assertEqual(found["equity_beta"], found["prices"]["month"]["beta"])

    def test_without_prices_yahoos_beta_still_shows(self):
        found = self.ask(INFO, None)
        self.assertEqual((found.status_code, found.json()["equity_beta"]), (200, 1.2))
        self.assertEqual(self.ask(None, None).status_code, 502)

    def test_figures_that_didnt_arrive_are_asked_for_again(self):
        self.assertTrue(self.ask(None).json()["capital"]["again"])
        self.assertTrue(self.ask(INFO).json()["capital"]["again"])
        self.assertFalse(self.ask(INFO, statements=company()).json()["capital"]["again"])


if __name__ == "__main__":
    unittest.main()
