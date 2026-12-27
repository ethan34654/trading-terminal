"""Checks of the DCF, the valuation calculators and the football field's bars on made-up numbers. Run with: python -m unittest tests.test_valuation"""
import unittest
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException

from backend.research import dcf
from backend.research import football_field as field
from backend.research import valuation
from backend.trade.stock import company_groups

YEAR = {"period_end": "2025-12-31", "revenue": 1000.0, "operating_income": 200.0, "pretax_income": 200.0, "net_income": 160.0, "interest_expense": 5.0,
        "cash": 50.0, "cash_and_investments": 50.0, "total_debt": 100.0, "minority": None, "preferred": None, "shares": 100.0, "equity": 500.0, "receivables": 100.0, "later_receivables": None,
        "capex": -50.0, "da": 40.0}
INFO = {"quoteType": "EQUITY", "symbol": "MADE", "currency": "USD", "marketCap": 2000e6, "currentPrice": 20.0, "enterpriseValue": 2050e6, "beta": 1.0,
        "bookValue": 5.0, "trailingEps": 1.6, "forwardEps": 1.8, "netIncomeToCommon": 160e6, "totalRevenue": 1000e6, "ebitda": 240e6, "totalDebt": 100e6, "debtToEquity": 20.0}


def company(industry="Software", sector="Technology", shares=100.0, beta=1.0, **last):
    years = [{**YEAR, "revenue": r} for r in (850.0, 900.0, 950.0)] + [{**YEAR, **last}]
    return {"symbol": "MADE", "name": "Made Up", "sector": sector, "industry": industry, "price": 20.0, "beta": beta, "years": years, "sheet": dcf.latest_sheet(years[-1], pd.DataFrame()),
            "shares": shares, "lends": dcf.lends(sector, years[-1])}


def values(data):
    a = dcf.assumptions(data, 0.04)
    return a, [dcf.value(data, a, case)["value"] for case in ("bear", "base", "bull")]


class Shares(unittest.TestCase):
    def test_counts_the_kind_that_is_quoted(self):
        self.assertEqual(dcf.shares_today(2000e6, 20.0, 99.0), 99)                       # the same kind, a little older
        self.assertAlmostEqual(dcf.shares_today(1.27e12, 587.0, 1.438), 2163.5, 1)      # class A shares in the report, class B quoted
        self.assertAlmostEqual(dcf.shares_today(110e9, 43.0, 15376.0), 2558.1, 1)        # six London shares in one New York share
        self.assertEqual(dcf.shares_today(None, 20.0, 99.0), 99)
        self.assertAlmostEqual(dcf.shares_today(2000e6, 20.0, None), 100)

    def test_a_new_year_waits_for_its_balance_sheet(self):
        new, old = pd.Timestamp("2026-10-31"), pd.Timestamp("2025-10-31")
        income = pd.DataFrame({new: [2e6], old: [1e6]}, index=["Total Revenue"])
        balance = pd.DataFrame({old: [5e6]}, index=["Ordinary Shares Number"])
        self.assertEqual([y["period_end"] for y in dcf.read_years(income, balance, balance)], ["2025-10-31"])

    def test_book_value_and_profit_of_another_class(self):
        self.assertEqual(valuation.per_share(5.0, 500e6, INFO), 5)
        self.assertEqual(valuation.per_share(5.0, 400e6, INFO), 5)        # an older total isn't another class
        self.assertEqual(valuation.per_share(7500.0, 500e6, INFO), 5)
        self.assertEqual(valuation.per_share(None, 500e6, INFO), 5)
        self.assertEqual(valuation.per_share(-1.0, 500e6, INFO), -1)
        price_to_book = lambda info: next(f for g in company_groups(info, 20.0) for f in g["facts"] if f["name"] == "Price to book")
        self.assertEqual(price_to_book(INFO)["value"], 4)
        self.assertIsNone(price_to_book({**INFO, "bookValue": 7500.0})["value"])


class Suits(unittest.TestCase):
    def why(self, **changes):
        return dcf.unsuitable(company(**changes))

    def test_ordinary_companies(self):
        self.assertIsNone(self.why())
        self.assertIsNone(self.why(industry="Insurance Brokers", sector="Financial Services"))
        self.assertIsNone(self.why(industry="Credit Services", sector="Financial Services"))    # Visa reports operating income
        self.assertIsNone(self.why(sector="Industrials", total_debt=800.0))                      # debt, but no loans to customers
        self.assertIsNone(self.why(sector="Industrials", receivables=400.0))                     # unpaid bills, but little debt

    def test_the_others_are_told_why(self):
        self.assertIn("banks", self.why(industry="Banks - Regional"))
        self.assertIn("insurers", self.why(industry="Insurance - Diversified", operating_income=None))
        self.assertIn("real estate trusts", self.why(industry="REIT - Retail"))
        self.assertIn("loans to its customers", self.why(sector="Consumer Cyclical", total_debt=890.0, receivables=340.0, later_receivables=330.0))
        self.assertIn("operating income", self.why(operating_income=None))

    def test_load_refuses(self):
        with patch.object(dcf, "statements", return_value=company(industry="Insurance - Life")), self.assertRaises(HTTPException):
            dcf.load("MADE")


class Today(unittest.TestCase):
    """The value is as of today, from the newest balance sheet, and without what others own."""
    def quarters(self, **more):
        rows = {"Cash Cash Equivalents And Short Term Investments": 60e6, "Cash And Cash Equivalents": 60e6, "Total Debt": 90e6, **more}
        return pd.DataFrame({pd.Timestamp("2026-06-30"): rows, pd.Timestamp("2025-12-31"): {**rows, "Total Debt": 1e6}})

    def value(self, sheet, day):
        data = {**company(), "sheet": sheet}
        a = {**dcf.assumptions(data, 0.04), "discount": 0.09}
        with patch.object(dcf, "today", lambda: day):
            return dcf.value(data, a, "base")

    def test_newest_sheet(self):
        found = dcf.latest_sheet({**YEAR, "minority": 7.0}, self.quarters())
        self.assertEqual((found["day"], found["cash_and_investments"], found["total_debt"], found["minority"]), ("2026-06-30", 60, 90, 7))
        self.assertEqual(dcf.latest_sheet(YEAR, self.quarters(**{"Total Debt": float("nan")}))["day"], "2025-12-31")    # an incomplete quarter
        self.assertEqual(dcf.latest_sheet({**YEAR, "period_end": "2026-06-30"}, self.quarters())["total_debt"], 100)

    def test_waiting_makes_the_company_worth_more(self):
        sheet = dcf.latest_sheet(YEAR, pd.DataFrame())
        then, later = (self.value(sheet, day)["value"] * 100 + 50 for day in ("2025-12-31", "2026-12-31"))
        self.assertAlmostEqual(later / then, 1.09 ** (365 / 365.25), 6)

    def test_only_cash_made_after_the_sheet_counts(self):
        old, new = dcf.latest_sheet(YEAR, pd.DataFrame()), dcf.latest_sheet(YEAR, self.quarters())
        a, b = self.value(old, "2026-10-01"), self.value(new, "2026-10-01")
        missed = 1 - b["rows"][0]["part"]
        self.assertAlmostEqual(missed, 181 / 365.25)
        self.assertEqual([r["part"] for r in b["rows"][1:]], [1] * 4)
        first = a["rows"][0]["fcf"] / 1.09 ** a["rows"][0]["wait"]
        self.assertAlmostEqual((a["value"] - b["value"]) * 100, missed * first + (50 - 100) - (60 - 90))

    def test_other_owners(self):
        sheet = dcf.latest_sheet(YEAR, pd.DataFrame())
        mine, shared = (self.value({**sheet, **more}, "2026-10-01")["value"] for more in ({}, {"minority": 30.0, "preferred": 20.0}))
        self.assertAlmostEqual(mine - shared, 0.5)


class Rates(unittest.TestCase):
    def test_discount_rate_has_a_floor(self):
        a, _ = values(company(beta=0.1))
        self.assertEqual(a["discount"], dcf.LOWEST_DISCOUNT)
        self.assertLess(a["raised_from"], dcf.LOWEST_DISCOUNT)
        a = dcf.assumptions(company(beta=0.1), 0.04, discount=0.05)
        self.assertEqual((a["discount"], a["raised_from"]), (0.05, None))    # what the user types stands
        notes = []
        with patch.object(valuation, "treasury_yield", return_value=(0.04, "2026-01-02")):
            self.assertEqual(valuation.equity_cost({"beta": 0.1}, None, notes), dcf.LOWEST_DISCOUNT)
            self.assertAlmostEqual(valuation.equity_cost({"beta": 1.0}, None, notes), 0.09)
        self.assertEqual(len(notes), 1)

    def test_thin_margins_stay_in_proportion(self):
        a, found = values(company(operating_income=20.0))
        self.assertAlmostEqual(a["margin"]["bear"][-1], 0.015)
        self.assertAlmostEqual(a["margin"]["bull"][-1], 0.025)
        a, found = values(company())
        self.assertAlmostEqual(a["margin"]["bull"][-1], 0.225)
        self.assertEqual(found, sorted(found))


class Bars(unittest.TestCase):
    def test_no_bar_below_zero(self):
        bar = valuation.field_range
        self.assertEqual(bar({"value": 10, "low": 8, "high": 12}), {"low": 8, "high": 12, "why": None})
        self.assertEqual(bar({"value": 10, "grid": {"cells": [[9, None], [10, 14]]}})["high"], 14)
        self.assertEqual(bar({"value": 2, "low": -5, "high": 12})["low"], 0)
        self.assertIn("far apart", bar({"value": 5, "low": 1, "high": 12})["why"])
        self.assertIsNone(bar({"value": -3, "low": -5, "high": 1})["low"])
        self.assertEqual(bar({"value": None, "missing": "It pays no dividend."})["why"], "It pays no dividend.")

    def test_multiples_that_debt_spoils(self):
        peer = {"symbol": "P", "multiples": {"P/E": 15.0, "Forward P/E": 14.0, "EV/EBITDA": 6.0, "Price to sales": 2.0, "Price to book": 3.0}}
        data = {"symbol": "MADE", "info": {**INFO, "enterpriseValue": 5000e6}, "price": 20.0}

        def ev(lends):
            with patch.object(valuation, "peer_row", return_value=peer), patch.object(valuation.dcf, "statements", return_value={"lends": lends}):
                found = valuation.comparable(data, peers=["A", "B"])
            return next(m for m in found["methods"] if m["name"] == "EV/EBITDA"), found["low"]
        method, low = ev(False)
        self.assertIsNone(method["value"])
        self.assertIn("less than its debt", method["missing"])
        self.assertGreater(low, 0)
        self.assertEqual(ev(True)[0]["missing"], valuation.LENDS)

    def test_companies_with_little_in_common_give_no_value(self):
        def peer(symbol):
            return {"symbol": symbol, "multiples": dict.fromkeys(valuation.MULTIPLES, 180.0 if symbol == "FAST" else 6.0)}
        data = {"symbol": "MADE", "info": INFO, "price": 20.0}
        with patch.object(valuation, "peer_row", side_effect=peer), patch.object(valuation, "industry_peers", return_value=["FAST", "SLOW"]), \
                patch.object(valuation.dcf, "statements", return_value={"lends": False}):
            picked, typed = valuation.run(data, "comparable"), valuation.run(data, "comparable", peers=["FAST", "SLOW"])
        self.assertIsNone(picked["value"])
        self.assertIn("too different", valuation.field_range(picked)["why"])
        self.assertGreater(typed["value"], 0)    # your own choice counts

    def test_takeovers(self):
        info = {**INFO, "enterpriseValue": 5000e6}
        self.assertIsNone(field.deal_value(info, "EV/EBITDA", 6))
        self.assertIsNone(field.deal_value(info, "EV/EBITDA", 20, lends=True))
        self.assertAlmostEqual(field.deal_value(info, "EV/EBITDA", 20), 18)


if __name__ == "__main__":
    unittest.main()
